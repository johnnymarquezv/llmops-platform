#!/usr/bin/env bash
set -Eeuo pipefail

KUBE_CONTEXT="${KUBE_CONTEXT:-orbstack}"
NAMESPACE="llmops"
PROFILE="${1:-${PROFILE:-local-core}}"

case "$PROFILE" in
  local-core|local-full) ;;
  *)
    printf 'Profile must be local-core or local-full, got: %s\n' "$PROFILE" >&2
    exit 2
    ;;
esac

kubectl --context "$KUBE_CONTEXT" --namespace "$NAMESPACE" \
  delete job llmops-smoke-core llmops-smoke-full \
  --ignore-not-found \
  --wait

kubectl --context "$KUBE_CONTEXT" apply -f - <<'YAML'
apiVersion: batch/v1
kind: Job
metadata:
  name: llmops-smoke-core
  namespace: llmops
  labels:
    app.kubernetes.io/part-of: llmops-platform
    app.kubernetes.io/component: smoke-test
spec:
  backoffLimit: 0
  ttlSecondsAfterFinished: 600
  template:
    metadata:
      labels:
        app.kubernetes.io/name: llmops-smoke-core
    spec:
      restartPolicy: Never
      automountServiceAccountToken: false
      securityContext:
        runAsNonRoot: true
        runAsUser: 100
        runAsGroup: 101
        fsGroup: 101
        seccompProfile:
          type: RuntimeDefault
      containers:
        - name: smoke
          image: llmops-control-plane:0.1.0
          imagePullPolicy: IfNotPresent
          command: ["python", "-c"]
          args:
            - |
              import json
              import os
              import time

              import httpx

              assistant_headers = {
                  "authorization": f"Bearer {os.environ['ASSISTANT_API_KEY']}"
              }
              control_headers = {
                  "authorization": f"Bearer {os.environ['CONTROL_PLANE_API_KEY']}"
              }

              def probe(client: httpx.Client, name: str, url: str) -> None:
                  for attempt in range(20):
                      try:
                          response = client.get(url)
                          response.raise_for_status()
                          print(f"{name}: ok")
                          return
                      except Exception:
                          if attempt == 19:
                              raise
                          time.sleep(3)

              with httpx.Client(timeout=20) as client:
                  probe(client, "control-plane", "http://control-plane/readyz")
                  probe(client, "assistant", "http://assistant/healthz")
                  probe(client, "mock-provider", "http://mock-provider:8080/healthz")
                  probe(client, "litellm", "http://litellm:4000/health/liveliness")
                  probe(client, "langfuse", "http://langfuse:3000/api/public/health")
                  probe(client, "mlflow", "http://mlflow:5000/health")
                  probe(client, "qdrant", "http://qdrant:6333/healthz")
                  probe(client, "minio", "http://minio:9000/minio/health/ready")
                  for name, url in {
                      "mcp-knowledge": "http://mcp-knowledge:8080/mcp",
                      "mcp-tickets": "http://mcp-tickets:8080/mcp",
                  }.items():
                      response = client.get(url)
                      if response.status_code >= 500:
                          response.raise_for_status()
                      print(f"{name}: reachable ({response.status_code})")

                  assistant = client.post(
                      "http://assistant/v1/responses",
                      headers=assistant_headers,
                      json={
                          "query": "Which evaluation checks gate a release?",
                          "use_retrieval": True,
                          "allowed_tools": [],
                      },
                  )
                  assistant.raise_for_status()
                  answer = assistant.json()
                  assert "evaluation" in answer["answer"].lower()
                  assert answer["citations"], "seeded retrieval returned no citations"
                  print("assistant authenticated response: ok")

                  queued = client.post(
                      "http://control-plane/v1/evaluations/runs",
                      headers=control_headers,
                      json={
                          "suite": {
                              "name": "local-smoke",
                              "version": "1",
                              "cases": [
                                  {
                                      "case_id": "release-gates",
                                      "input_payload": {
                                          "query": "Which evaluation checks gate a release?",
                                          "use_retrieval": False,
                                          "allowed_tools": [],
                                      },
                                      "assertions": [
                                          {
                                              "type": "contains",
                                              "value": "evaluation",
                                              "case_sensitive": False,
                                          }
                                      ],
                                  }
                              ],
                          },
                          "target": {
                              "endpoint": "http://assistant/v1/responses",
                              "headers": assistant_headers,
                          },
                          "candidate_release_id": "local-smoke",
                          "model_alias": "assistant-default",
                          "publish_to_langfuse": False,
                      },
                  )
                  queued.raise_for_status()
                  run_id = queued.json()["run_id"]
                  deadline = time.monotonic() + 180
                  while time.monotonic() < deadline:
                      result = client.get(
                          f"http://control-plane/v1/evaluations/runs/{run_id}",
                          headers=control_headers,
                      )
                      result.raise_for_status()
                      payload = result.json()
                      if payload["status"] in {
                          "passed",
                          "failed",
                          "error",
                          "cancelled",
                      }:
                          break
                      time.sleep(3)
                  else:
                      raise TimeoutError(f"evaluation {run_id} did not complete")
                  assert payload["status"] == "passed", json.dumps(payload, sort_keys=True)
                  print("Celery evaluation flow: ok")
          env:
            - name: ASSISTANT_API_KEY
              valueFrom:
                secretKeyRef:
                  name: llmops-runtime-secrets
                  key: assistant-api-key
            - name: CONTROL_PLANE_API_KEY
              valueFrom:
                secretKeyRef:
                  name: llmops-runtime-secrets
                  key: bootstrap-admin-key
          resources:
            requests:
              cpu: 25m
              memory: 32Mi
            limits:
              cpu: 250m
              memory: 128Mi
          securityContext:
            allowPrivilegeEscalation: false
            readOnlyRootFilesystem: true
            capabilities:
              drop: ["ALL"]
YAML

kubectl --context "$KUBE_CONTEXT" --namespace "$NAMESPACE" wait \
  --for=condition=Complete \
  job/llmops-smoke-core \
  --timeout=5m
kubectl --context "$KUBE_CONTEXT" --namespace "$NAMESPACE" \
  logs job/llmops-smoke-core

if [[ "$PROFILE" == "local-full" ]]; then
  kubectl --context "$KUBE_CONTEXT" apply -f - <<'YAML'
apiVersion: batch/v1
kind: Job
metadata:
  name: llmops-smoke-full
  namespace: llmops
  labels:
    app.kubernetes.io/part-of: llmops-platform
    app.kubernetes.io/component: smoke-test
spec:
  backoffLimit: 0
  ttlSecondsAfterFinished: 600
  template:
    metadata:
      labels:
        app.kubernetes.io/name: llmops-smoke-full
    spec:
      restartPolicy: Never
      automountServiceAccountToken: false
      securityContext:
        runAsNonRoot: true
        runAsUser: 100
        runAsGroup: 101
        fsGroup: 101
        seccompProfile:
          type: RuntimeDefault
      containers:
        - name: smoke
          image: curlimages/curl:8.12.1
          imagePullPolicy: IfNotPresent
          command: ["/bin/sh", "-ec"]
          args:
            - |
              probe() {
                curl --silent --show-error --fail \
                  --retry 20 --retry-delay 3 --retry-all-errors \
                  --max-time 10 "$2" >/dev/null
                printf '%s: ok\n' "$1"
              }
              probe otel-collector http://otel-collector:13133/
              probe prometheus http://prometheus:9090/-/ready
              probe alertmanager http://alertmanager:9093/-/ready
              probe grafana http://grafana:3000/api/health
              probe tempo http://tempo:3200/ready
              probe loki http://loki:3100/ready
              probe argo-server http://argo-server:2746/
          env:
            - name: HOME
              value: /tmp
          resources:
            requests:
              cpu: 25m
              memory: 32Mi
            limits:
              cpu: 250m
              memory: 128Mi
          securityContext:
            allowPrivilegeEscalation: false
            readOnlyRootFilesystem: true
            capabilities:
              drop: ["ALL"]
          volumeMounts:
            - name: tmp
              mountPath: /tmp
      volumes:
        - name: tmp
          emptyDir: {}
YAML

  kubectl --context "$KUBE_CONTEXT" --namespace "$NAMESPACE" wait \
    --for=condition=Complete \
    job/llmops-smoke-full \
    --timeout=5m
  kubectl --context "$KUBE_CONTEXT" --namespace "$NAMESPACE" \
    logs job/llmops-smoke-full
fi

kubectl --context "$KUBE_CONTEXT" --namespace "$NAMESPACE" get pods
printf 'Smoke checks passed for %s.\n' "$PROFILE"
