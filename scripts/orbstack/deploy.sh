#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd -- "$SCRIPT_DIR/../.." && pwd)"
KUBE_CONTEXT="${KUBE_CONTEXT:-orbstack}"
PROFILE="${PROFILE:-local-core}"
SKIP_BUILD="${SKIP_BUILD:-0}"
SKIP_WAIT="${SKIP_WAIT:-0}"

usage() {
  cat <<'USAGE'
Usage: deploy.sh [local-core|local-full] [--skip-build] [--skip-wait]

Environment:
  KUBE_CONTEXT  kubectl context (default: orbstack)
  SKIP_BUILD    set to 1 to reuse local images
  SKIP_WAIT     set to 1 to skip rollout waits and smoke checks
USAGE
}

while (($#)); do
  case "$1" in
    local-core|local-full)
      PROFILE="$1"
      ;;
    --skip-build)
      SKIP_BUILD=1
      ;;
    --skip-wait)
      SKIP_WAIT=1
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      printf 'Unknown argument: %s\n' "$1" >&2
      usage >&2
      exit 2
      ;;
  esac
  shift
done

OVERLAY="$ROOT_DIR/deploy/k8s/overlays/$PROFILE"
if [[ ! -f "$OVERLAY/kustomization.yaml" ]]; then
  printf 'Overlay does not exist: %s\n' "$OVERLAY" >&2
  exit 1
fi

for command_name in kubectl docker; do
  if ! command -v "$command_name" >/dev/null 2>&1; then
    printf 'Required command not found: %s\n' "$command_name" >&2
    exit 1
  fi
done

kubectl --context "$KUBE_CONTEXT" cluster-info >/dev/null
printf 'Rendering %s...\n' "$PROFILE"
kubectl kustomize "$OVERLAY" >/dev/null

if [[ "$SKIP_BUILD" != "1" ]]; then
  if [[ ! -f "$ROOT_DIR/uv.lock" ]]; then
    printf 'uv.lock is required by the root Dockerfile; run the project lock step first.\n' >&2
    exit 1
  fi

  targets=(
    control-plane
    assistant
    evaluator
    mock-provider
    mcp-knowledge
    mcp-tickets
    mlflow
  )
  for target in "${targets[@]}"; do
    printf 'Building llmops-%s:0.1.0...\n' "$target"
    docker build \
      --target "$target" \
      --tag "llmops-$target:0.1.0" \
      "$ROOT_DIR"
  done
fi

if [[ "$PROFILE" == "local-full" ]]; then
  printf 'Establishing Argo Workflows CRDs...\n'
  kubectl --context "$KUBE_CONTEXT" apply \
    -f "$ROOT_DIR/deploy/k8s/components/orchestration/crds.yaml"
  kubectl --context "$KUBE_CONTEXT" wait \
    --for=condition=Established \
    customresourcedefinition/workflows.argoproj.io \
    customresourcedefinition/workflowtemplates.argoproj.io \
    customresourcedefinition/cronworkflows.argoproj.io \
    --timeout=120s
fi

printf 'Applying %s...\n' "$PROFILE"
kubectl --context "$KUBE_CONTEXT" apply -k "$OVERLAY"

if [[ "$SKIP_WAIT" == "1" ]]; then
  printf 'Applied without waiting.\n'
  exit 0
fi

for statefulset in postgres valkey minio clickhouse qdrant; do
  kubectl --context "$KUBE_CONTEXT" \
    --namespace llmops \
    rollout status "statefulset/$statefulset" \
    --timeout=5m
done

bash "$SCRIPT_DIR/seed.sh"

kubectl --context "$KUBE_CONTEXT" \
  --namespace llmops \
  wait \
  --for=condition=Available \
  deployment \
  --all \
  --timeout=10m

bash "$SCRIPT_DIR/smoke.sh" "$PROFILE"

printf '\nLLMOps %s is ready:\n' "$PROFILE"
printf '  Assistant: http://assistant.llmops.k8s.orb.local\n'
printf '  API:       http://api.llmops.k8s.orb.local\n'
printf '  LiteLLM:   http://litellm.llmops.k8s.orb.local\n'
printf '  Langfuse:  http://langfuse.llmops.k8s.orb.local\n'
printf '  MLflow:    http://mlflow.llmops.k8s.orb.local\n'
if [[ "$PROFILE" == "local-full" ]]; then
  printf '  Grafana:   http://grafana.llmops.k8s.orb.local\n'
  printf '  Argo:      http://argo.llmops.k8s.orb.local\n'
fi
