#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd -- "$SCRIPT_DIR/../.." && pwd)"
KUBE_CONTEXT="${KUBE_CONTEXT:-orbstack}"
NAMESPACE="llmops"

if ! command -v kubectl >/dev/null 2>&1; then
  printf 'Required command not found: kubectl\n' >&2
  exit 1
fi

kubectl --context "$KUBE_CONTEXT" --namespace "$NAMESPACE" \
  get secret llmops-runtime-secrets >/dev/null

kubectl --context "$KUBE_CONTEXT" --namespace "$NAMESPACE" \
  delete job \
  llmops-seed-minio \
  llmops-seed-qdrant \
  llmops-seed-mlflow \
  llmops-seed-control-plane \
  --ignore-not-found \
  --wait

kubectl --context "$KUBE_CONTEXT" --namespace "$NAMESPACE" create configmap \
  llmops-seed-assets \
  --from-file=assistant-system.md="$ROOT_DIR/prompts/assistant/system.md" \
  --from-file=golden.yaml="$ROOT_DIR/evals/suites/golden.yaml" \
  --from-file=baseline.json="$ROOT_DIR/data/evaluations/baseline.json" \
  --dry-run=client \
  --output=yaml |
  kubectl --context "$KUBE_CONTEXT" --namespace "$NAMESPACE" apply -f -

kubectl --context "$KUBE_CONTEXT" apply -f - <<'YAML'
apiVersion: batch/v1
kind: Job
metadata:
  name: llmops-seed-minio
  namespace: llmops
  labels:
    app.kubernetes.io/part-of: llmops-platform
    app.kubernetes.io/component: bootstrap
spec:
  backoffLimit: 3
  ttlSecondsAfterFinished: 600
  template:
    metadata:
      labels:
        app.kubernetes.io/name: llmops-seed-minio
    spec:
      restartPolicy: OnFailure
      automountServiceAccountToken: false
      securityContext:
        runAsNonRoot: true
        seccompProfile:
          type: RuntimeDefault
      containers:
        - name: seed
          image: quay.io/minio/mc:RELEASE.2025-02-08T19-14-21Z
          imagePullPolicy: IfNotPresent
          command: ["/bin/sh", "-ec"]
          args:
            - |
              until mc alias set local http://minio:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD"; do
                sleep 3
              done
              mc mb --ignore-existing local/mlflow
              mc mb --ignore-existing local/langfuse
              mc mb --ignore-existing local/argo-artifacts
              mc mb --ignore-existing local/llmops-datasets
              mc cp /seed/golden.yaml local/llmops-datasets/evals/golden.yaml
              mc cp /seed/baseline.json local/llmops-datasets/evals/baseline.json
          env:
            - name: MC_CONFIG_DIR
              value: /tmp/.mc
            - name: MINIO_ROOT_USER
              valueFrom:
                secretKeyRef:
                  name: llmops-runtime-secrets
                  key: object-store-access-key
            - name: MINIO_ROOT_PASSWORD
              valueFrom:
                secretKeyRef:
                  name: llmops-runtime-secrets
                  key: object-store-secret-key
          resources:
            requests:
              cpu: 25m
              memory: 32Mi
            limits:
              cpu: 250m
              memory: 128Mi
          securityContext:
            runAsNonRoot: true
            runAsUser: 1000
            runAsGroup: 1000
            allowPrivilegeEscalation: false
            capabilities:
              drop: ["ALL"]
          volumeMounts:
            - name: seed-assets
              mountPath: /seed
              readOnly: true
            - name: tmp
              mountPath: /tmp
      volumes:
        - name: seed-assets
          configMap:
            name: llmops-seed-assets
        - name: tmp
          emptyDir: {}
---
apiVersion: batch/v1
kind: Job
metadata:
  name: llmops-seed-qdrant
  namespace: llmops
  labels:
    app.kubernetes.io/part-of: llmops-platform
    app.kubernetes.io/component: bootstrap
spec:
  backoffLimit: 3
  ttlSecondsAfterFinished: 600
  template:
    metadata:
      labels:
        app.kubernetes.io/name: llmops-seed-qdrant
    spec:
      restartPolicy: Never
      automountServiceAccountToken: false
      securityContext:
        runAsNonRoot: true
        seccompProfile:
          type: RuntimeDefault
      containers:
        - name: seed
          image: llmops-assistant:0.1.0
          imagePullPolicy: IfNotPresent
          command: ["python", "-c"]
          args:
            - |
              import json
              import os
              import time

              import httpx
              from llama_index.core import Document, StorageContext, VectorStoreIndex
              from llama_index.embeddings.openai import OpenAIEmbedding
              from llama_index.vector_stores.qdrant import QdrantVectorStore
              from qdrant_client import QdrantClient

              qdrant = "http://qdrant:6333"
              qdrant_headers = {"api-key": os.environ["QDRANT_API_KEY"]}
              gateway = "http://litellm:4000/v1"
              with httpx.Client(timeout=30) as client:
                  for attempt in range(40):
                      try:
                          response = client.get(f"{qdrant}/healthz", headers=qdrant_headers)
                          response.raise_for_status()
                          break
                      except Exception:
                          if attempt == 39:
                              raise
                          time.sleep(3)
                  response = client.put(
                      f"{qdrant}/collections/assistant-knowledge",
                      headers=qdrant_headers,
                      json={"vectors": {"size": 16, "distance": "Cosine"}},
                  )
                  if response.status_code not in {200, 201, 409}:
                      response.raise_for_status()

              corpus = json.load(open("/seed/knowledge-corpus.json", encoding="utf-8"))
              documents = [
                  Document(
                      id_=document["document_id"],
                      text=document["text"],
                      metadata={
                          key: value
                          for key, value in document.items()
                          if key != "text"
                      },
                  )
                  for document in corpus["documents"]
              ]
              qdrant_client = QdrantClient(
                  url=qdrant,
                  api_key=os.environ["QDRANT_API_KEY"],
              )
              vector_store = QdrantVectorStore(
                  client=qdrant_client,
                  collection_name="assistant-knowledge",
              )
              storage_context = StorageContext.from_defaults(vector_store=vector_store)
              embedding = OpenAIEmbedding(
                  model="text-embedding-3-small",
                  api_base=gateway,
                  api_key=os.environ["LITELLM_MASTER_KEY"],
              )
              VectorStoreIndex.from_documents(
                  documents,
                  storage_context=storage_context,
                  embed_model=embedding,
                  show_progress=False,
              )
              print(json.dumps({"indexed_documents": len(documents)}))
          env:
            - name: QDRANT_API_KEY
              valueFrom:
                secretKeyRef:
                  name: llmops-runtime-secrets
                  key: qdrant-api-key
            - name: LITELLM_MASTER_KEY
              valueFrom:
                secretKeyRef:
                  name: llmops-runtime-secrets
                  key: litellm-master-key
          resources:
            requests:
              cpu: 100m
              memory: 256Mi
            limits:
              cpu: "1"
              memory: 1Gi
          securityContext:
            allowPrivilegeEscalation: false
            readOnlyRootFilesystem: true
            capabilities:
              drop: ["ALL"]
          volumeMounts:
            - name: tmp
              mountPath: /tmp
            - name: corpus
              mountPath: /seed/knowledge-corpus.json
              subPath: knowledge-corpus.json
              readOnly: true
      volumes:
        - name: tmp
          emptyDir: {}
        - name: corpus
          configMap:
            name: mcp-knowledge-corpus
---
apiVersion: batch/v1
kind: Job
metadata:
  name: llmops-seed-mlflow
  namespace: llmops
  labels:
    app.kubernetes.io/part-of: llmops-platform
    app.kubernetes.io/component: bootstrap
spec:
  backoffLimit: 3
  ttlSecondsAfterFinished: 600
  template:
    metadata:
      labels:
        app.kubernetes.io/name: llmops-seed-mlflow
    spec:
      restartPolicy: OnFailure
      automountServiceAccountToken: false
      securityContext:
        runAsNonRoot: true
        runAsUser: 100
        runAsGroup: 101
        fsGroup: 101
        seccompProfile:
          type: RuntimeDefault
      containers:
        - name: seed
          image: curlimages/curl:8.12.1
          imagePullPolicy: IfNotPresent
          command: ["/bin/sh", "-ec"]
          args:
            - |
              until curl --silent --fail http://mlflow:5000/health >/dev/null; do
                sleep 5
              done
              status="$(curl --silent --show-error \
                --output /tmp/mlflow-response.json \
                --write-out '%{http_code}' \
                --request POST \
                --header 'content-type: application/json' \
                --data '{"name":"assistant-training","artifact_location":"s3://mlflow/assistant-training"}' \
                http://mlflow:5000/api/2.0/mlflow/experiments/create)"
              case "$status" in
                200|201|400|409) ;;
                *)
                  cat /tmp/mlflow-response.json
                  exit 1
                  ;;
              esac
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
---
apiVersion: batch/v1
kind: Job
metadata:
  name: llmops-seed-control-plane
  namespace: llmops
  labels:
    app.kubernetes.io/part-of: llmops-platform
    app.kubernetes.io/component: bootstrap
spec:
  backoffLimit: 5
  ttlSecondsAfterFinished: 600
  template:
    metadata:
      labels:
        app.kubernetes.io/name: llmops-seed-control-plane
    spec:
      restartPolicy: OnFailure
      automountServiceAccountToken: false
      securityContext:
        runAsNonRoot: true
        runAsUser: 10001
        runAsGroup: 10001
        seccompProfile:
          type: RuntimeDefault
      containers:
        - name: seed
          image: llmops-control-plane:0.1.0
          imagePullPolicy: IfNotPresent
          command: ["python", "-c"]
          args:
            - |
              import hashlib
              import json
              import os
              import time

              import httpx

              base_url = "http://control-plane"
              headers = {"authorization": f"Bearer {os.environ['CONTROL_PLANE_API_KEY']}"}
              with httpx.Client(timeout=30, headers=headers) as client:
                  for attempt in range(60):
                      try:
                          response = client.get(f"{base_url}/readyz")
                          response.raise_for_status()
                          break
                      except Exception:
                          if attempt == 59:
                              raise
                          time.sleep(5)

                  key_records = client.get(f"{base_url}/v1/keys")
                  key_records.raise_for_status()
                  if not any(
                      record.get("name") == "local-evaluator"
                      for record in key_records.json()
                  ):
                      created = client.post(
                          f"{base_url}/v1/keys",
                          json={
                              "name": "local-evaluator",
                              "scopes": [
                                  "models:read",
                                  "evaluations:read",
                                  "evaluations:run",
                                  "feedback:write",
                              ],
                              "model_allowlist": [
                                  "assistant-default",
                                  "evaluation-judge",
                              ],
                              "max_budget_usd": 5,
                              "rpm_limit": 60,
                          },
                      )
                      created.raise_for_status()
                      print(json.dumps({"created_key": created.json()["id"]}))

                  prompt = open("/seed/assistant-system.md", encoding="utf-8").read()
                  prompt_version = hashlib.sha256(prompt.encode()).hexdigest()[:12]
                  synced = client.post(
                      f"{base_url}/v1/prompts/sync",
                      json={
                          "name": "assistant-system",
                          "version": prompt_version,
                          "type": "text",
                          "labels": ["development"],
                          "template": prompt,
                          "variables": [],
                          "model_alias": "assistant-default",
                          "model_parameters": {"response_format": "json_object"},
                          "fallback": prompt,
                      },
                  )
                  synced.raise_for_status()
                  print(json.dumps({"prompt_version": prompt_version}))
          env:
            - name: CONTROL_PLANE_API_KEY
              valueFrom:
                secretKeyRef:
                  name: llmops-runtime-secrets
                  key: bootstrap-admin-key
          resources:
            requests:
              cpu: 50m
              memory: 96Mi
            limits:
              cpu: 500m
              memory: 384Mi
          securityContext:
            allowPrivilegeEscalation: false
            readOnlyRootFilesystem: true
            capabilities:
              drop: ["ALL"]
          volumeMounts:
            - name: seed-assets
              mountPath: /seed
              readOnly: true
            - name: tmp
              mountPath: /tmp
      volumes:
        - name: seed-assets
          configMap:
            name: llmops-seed-assets
        - name: tmp
          emptyDir: {}
YAML

for job in \
  llmops-seed-minio \
  llmops-seed-qdrant \
  llmops-seed-mlflow \
  llmops-seed-control-plane; do
  if ! kubectl --context "$KUBE_CONTEXT" --namespace "$NAMESPACE" wait \
    --for=condition=Complete \
    "job/$job" \
    --timeout=5m; then
    kubectl --context "$KUBE_CONTEXT" --namespace "$NAMESPACE" \
      logs "job/$job" --all-containers=true || true
    exit 1
  fi
done

printf 'Local stores, corpus, prompt, key, evaluation fixtures, and MLflow are seeded.\n'
