# Local development with OrbStack

This profile is for macOS development only. It is not an availability, security, or backup model
for production.

## Prerequisites

- Current OrbStack with Kubernetes enabled in OrbStack Settings.
- `docker`, `docker buildx`, and `kubectl` from OrbStack or another current installation.
- Kustomize 5.8.x and kubeconform 0.8.x for parity with CI.
- Python 3.12 and uv for service development.
- Node.js 22.22 or newer only when running Promptfoo locally.

Allocate at least 8 GiB to `local-core`; `local-full` is more comfortable with 12–16 GiB because
it also includes observability and in-cluster orchestration. OrbStack allocates memory on demand,
but its global memory limit can still cause pod eviction.

## Start and verify the engines

```sh
orb start
orb start k8s
docker context use orbstack
docker info
kubectl config get-contexts
kubectl cluster-info
```

Confirm that `kubectl` is using OrbStack before continuing. If the context has a different name on
your installation, set it explicitly and retain it in every command:

```sh
export KUBE_CONTEXT=orbstack
kubectl --context "$KUBE_CONTEXT" get nodes
```

Never continue if this command identifies a shared or production cluster.

## Select a profile

- `deploy/k8s/overlays/local-core` is the normal development profile with local state, Langfuse,
  and MLflow.
- `deploy/k8s/overlays/local-full` adds the observability and Argo Workflows components.

Render before applying:

```sh
export LLMOPS_OVERLAY=deploy/k8s/overlays/local-core
umask 077
kustomize build --load-restrictor LoadRestrictionsRootOnly "$LLMOPS_OVERLAY" \
  > "${TMPDIR:-/tmp}/llmops-local.yaml"
kubeconform -strict -summary -ignore-missing-schemas -kubernetes-version 1.32.0 \
  "${TMPDIR:-/tmp}/llmops-local.yaml"
```

The local overlays deliberately generate obvious development-only credentials and provider
placeholders. Their base64 encodings appear in the rendered file, so keep the render mode `0600`
and delete it after use. Never replace those literals with a real key in Git.

## Build local images

OrbStack Kubernetes shares OrbStack's container engine. Images built with the `orbstack` Docker
context are immediately available to pods; no local registry is required. Use a non-`latest` tag
and `IfNotPresent`.

Build all runtime targets with the repository target:

```sh
make images
```

The local overlays expect `llmops-<target>:0.1.0`; the build includes `mock-provider`. Build the
optional CPU trainer image only for configuration validation or small local experiments:

```sh
make images-training
```

Use the image names and tags rendered by the selected overlay; do not edit the base solely for a
local tag.

## Supply local secrets

The local overlay creates `llmops-runtime-secrets` with disposable values. They are intentionally
insecure and must never be shared with staging or production. If a hosted-provider call is needed,
use a low-quota development key and patch the local Secret from an environment variable after
apply; do not edit the Kustomization:

```sh
read -rsp "Development OpenAI key: " OPENAI_API_KEY; echo
export OPENAI_API_KEY
python3 - <<'PY' | kubectl --context "$KUBE_CONTEXT" -n llmops \
  patch secret llmops-runtime-secrets --type merge --patch-file=/dev/stdin
import json
import os

print(json.dumps({"stringData": {"openai-api-key": os.environ["OPENAI_API_KEY"]}}))
PY
unset OPENAI_API_KEY
```

Reapplying the overlay restores the placeholder. A developer-only secret-manager integration is
preferred for repeated use. Never copy production credentials into OrbStack.

Check the contract without displaying values:

```sh
kubectl --context "$KUBE_CONTEXT" -n llmops \
  get secret llmops-runtime-secrets \
  -o go-template='{{range $key, $_ := .data}}{{println $key}}{{end}}'
```

## Apply and observe

```sh
kubectl --context "$KUBE_CONTEXT" apply -k "$LLMOPS_OVERLAY"
kubectl --context "$KUBE_CONTEXT" -n llmops get pods --watch
kubectl --context "$KUBE_CONTEXT" -n llmops get deploy,statefulset,service
```

Wait for stateful dependencies before diagnosing application startup. Then use port-forwarding,
which keeps services bound to localhost:

```sh
kubectl --context "$KUBE_CONTEXT" -n llmops port-forward service/assistant 8080:80
```

In another terminal, call the service's health endpoint. Do not enable OrbStack's “Expose services
to local network devices” setting unless the test explicitly requires LAN access.

OrbStack also makes `LoadBalancer` and Ingress endpoints available beneath
`*.k8s.orb.local`; no Ingress controller is installed by default.

## Run checks outside Kubernetes

```sh
uv sync --all-packages --dev
make check
```

For a bounded Promptfoo run, use the same limits as CI. The assistant key authenticates the HTTP
provider; the assistant itself uses a budget-limited LiteLLM key:

```sh
PROMPTFOO_DISABLE_TELEMETRY=1 \
PROMPTFOO_DISABLE_REMOTE_GENERATION=true \
PROMPTFOO_MAX_EVAL_TIME_MS=600000 \
ASSISTANT_URL=http://localhost:8080 \
LLMOPS_ASSISTANT_API_KEY=llmops-local-assistant-api-key \
promptfoo eval \
  --config evals/promptfoo/promptfooconfig.yaml \
  --filter-first-n 25 \
  --max-concurrency 2 \
  --no-share
```

## Troubleshooting

- `Cannot connect to the Docker daemon`: start OrbStack and select the `orbstack` Docker context.
- `ImagePullBackOff` for a local image: confirm the exact tag exists in `docker images`, is not
  `latest`, and the workload uses `IfNotPresent`.
- Pending PVCs: inspect the OrbStack storage class and pod events; do not delete a PVC until its
  data is known to be disposable.
- Evicted or OOMKilled pods: stop unused workloads or increase OrbStack's global memory limit.
- Slow bind mounts: keep database and object-store data in Kubernetes volumes, not macOS bind
  mounts.

## Stop or remove

```sh
kubectl --context "$KUBE_CONTEXT" delete -k "$LLMOPS_OVERLAY"
rm -f "${TMPDIR:-/tmp}/llmops-local.yaml"
orb stop k8s
```

`orb delete k8s` permanently deletes the local cluster and its persistent volumes. Use it only
after exporting any test evidence you intend to keep.
