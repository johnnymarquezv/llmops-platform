# LLMOps Platform

A cloud-neutral reference implementation for building, evaluating, registering, progressively
deploying, and operating compound-AI releases. It runs on Kubernetes with Kustomize and includes
an OrbStack development profile that does not require paid model credentials.

## What is included

- FastAPI control plane with scoped, Argon2id-hashed API keys and an append-only audit trail.
- Reference FastAPI/LangGraph assistant with Langfuse prompts, Qdrant retrieval, and bounded MCP
  tools.
- LiteLLM model gateway for provider routing, fallback, virtual keys, budgets, and rate limits.
- Deterministic, prompt, RAG, safety, latency, token, and cost evaluation gates.
- DVC/MinIO data snapshots, MLflow evidence and model registry, and signed compound release
  manifests.
- Argo Workflows for durable build, fine-tune, evaluate, register, and promotion jobs.
- Optional Hugging Face TRL/PEFT fine-tuning plus extension points for operator-managed
  self-hosted serving.
- OpenTelemetry, Langfuse, Prometheus, Grafana, Tempo, Loki, and Alertmanager observability.
- Reusable Kustomize profiles for local, staging, and production environments.

## Systems of record

- Git and OCI hold source, reviewed policy, schemas, images, signed releases, and desired
  deployment state.
- DVC with S3-compatible storage identifies evaluation, corpus, and training snapshots.
- Git owns reviewed prompt definitions; Langfuse mirrors runtime prompt versions and records LLM
  traces, online feedback, and trace-linked scores.
- MLflow owns experiment evidence, trained model versions, and candidate lifecycle metadata.
- Reviewed Git desired state owns requested deployment state; Kubernetes and telemetry report the
  observed state. Operators can connect their preferred pull-based GitOps reconciler.

See [the architecture guide](docs/architecture.md) for component and data flows.

## Prerequisites

- macOS with OrbStack Kubernetes enabled
- `docker`, `kubectl`, `uv`, `make`, and Node.js 22.22 or newer
- At least one model provider credential for real inference; the default smoke path uses the
  deterministic mock endpoint

## Local quick start

```sh
cp .env.example .env
make sync
make bootstrap
make deploy-core
```

`local-core` runs the serving and evaluation path. `local-full` adds Argo Workflows, fine-tuning
workflow definitions, and the complete Grafana observability stack:

```sh
make deploy-full
```

The local ingress endpoints use OrbStack's `*.k8s.orb.local` wildcard domain. The exact endpoint
list and resource guidance are in [docs/local-orbstack.md](docs/local-orbstack.md).

## Developer workflow

```sh
make sync
make check
```

Useful focused commands:

```sh
uv run llmops --help
uv run llmops release validate --offline release/examples/reference-assistant.yaml
uv run --all-packages pytest -q
kubectl kustomize deploy/k8s/overlays/local-core
```

Large pipeline dependencies and model-training dependencies are intentionally separate:

```sh
make sync-pipeline
make sync-training
```

## Release flow

1. A code, prompt, corpus, tool, policy, provider, or training-data change opens a pull request.
2. GitHub Actions runs fast contracts, bounded evaluations, security checks, and manifest renders.
3. Argo Workflows can build, fine-tune, and evaluate candidates and publish durable evidence.
4. The control plane validates and registers an immutable compound release; CI publishes and
   signs the canonical release evidence.
5. Protected approval records promotion intent. An operator-provided pull-based reconciler or
   reviewed GitOps change updates the environment by digest.
6. Kubernetes rollout health and online evaluations determine completion or rollback.
7. Production traces and qualified feedback become versioned regression cases for the next
   candidate.

The platform never promotes a floating model, prompt, index, tool, policy, or image alias without
resolving it into the signed release manifest.

## Security defaults

- No plaintext production credentials or mutable production image tags belong in Git.
- Local secrets are generated from ignored env files; higher environments consume externally
  provisioned Kubernetes Secrets.
- MCP tools run as separate services with allowlists, network policy, least-privilege identities,
  idempotency keys, approval gates for side effects, and independent kill switches.
- Prompt and document content is not logged by default. Telemetry uses explicit redaction,
  sampling, access, and retention policy.

Report vulnerabilities privately according to [SECURITY.md](SECURITY.md).
