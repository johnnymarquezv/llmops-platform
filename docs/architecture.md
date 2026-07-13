# Architecture

## Purpose

This repository is a cloud-neutral reference platform for operating a compound LLM application.
It separates application runtime, model access, tools, evaluation evidence, and promotion so each
can be governed and replaced independently. Kubernetes and OCI are the portability boundary;
external model providers, object storage, and identity services remain explicit dependencies.

## Logical view

```mermaid
flowchart LR
    User[Client] --> Assistant[Reference assistant]
    Assistant --> Control[Control-plane API]
    Assistant --> Gateway[LiteLLM gateway]
    Gateway --> Providers[Model providers]
    Assistant --> Knowledge[Read-only knowledge MCP]
    Assistant --> Tickets[Approval-gated ticket MCP]
    Knowledge --> Qdrant[(Qdrant)]
    Control --> Postgres[(PostgreSQL)]
    Control --> Valkey[(Valkey)]

    Assistant -. telemetry .-> OTel[OpenTelemetry collector]
    Control -. telemetry .-> OTel
    Gateway -. model traces .-> Langfuse[Langfuse]
    OTel --> Observability[Prometheus / Tempo / Loki / Grafana]
    Langfuse --> ClickHouse[(ClickHouse)]

    Promptfoo[Promptfoo CI] --> Assistant
    Evaluator[Async evaluator] --> Assistant
    Evaluator --> MLflow[MLflow]
    MLflow --> Objects[(Object storage)]
    Evidence[Signed compound release] --> Promotion[Protected promotion intent]
```

Optional components are selected by Kustomize overlays. `local-core` includes local state and
evidence services for day-to-day development; `local-full` adds observability and in-cluster
orchestration. Staging and production overlays must use managed stateful services or explicitly
documented backup, availability, and encryption controls.

## Planes

### Runtime plane

- The assistant owns request orchestration, retrieval, and tool selection.
- LiteLLM is the only normal egress path to hosted models. It provides stable model aliases,
  retries, provider routing, usage accounting, and provider isolation.
- `mcp-knowledge` is read-only and returns bounded retrieval results from Qdrant.
- `mcp-tickets` represents a side-effecting integration. Its proposal, approval, idempotency key,
  and result must be audited; model text alone is never authorization.
- Qdrant is a derived serving index. A versioned corpus, parser, chunker, embedding revision, and
  collection snapshot identify the retrieval state.

### Control plane

- The control-plane API manages release metadata, policy references, approvals, and operational
  state.
- PostgreSQL is durable operational state. Valkey is a queue, lock, and cache and must not become
  the only copy of a business decision.
- Authentication is performed at the platform edge and authorization is repeated at every
  sensitive service boundary. Kubernetes service identity is not end-user identity.

### Evaluation and release plane

- Promptfoo runs small, time- and request-bounded suites against the assistant; the assistant uses
  a budget-limited LiteLLM key.
- The evaluator runs asynchronous or larger suites and writes evidence to MLflow and object
  storage.
- A compound release manifest resolves the application image, model revision, prompt, corpus,
  tools, policies, telemetry policy, retention policy, and evaluation artifacts to immutable
  digests.
- GitHub Actions signs the canonical manifest with keyless Cosign and publishes it as a GitHub
  Release. Promotion verifies that signature, passes protected GitHub Environment approval, and
  records a signed deployment intent.
- CI has no cluster credentials. An in-cluster pull-based reconciler, or a reviewed GitOps change,
  consumes approved intent. A GitHub deployment record is not proof that rollout completed.

### Observability plane

- Applications emit OTLP traces, metrics, and logs to the OpenTelemetry collector.
- Prometheus, Tempo, Loki, and Grafana provide operational signals.
- Langfuse provides model-centric traces and evaluation context; ClickHouse and object storage
  back its event data.
- Telemetry is evidence, not configuration authority. Collection must apply the redaction and
  retention rules in [data privacy and retention](data-privacy-retention.md).

## Important flows

### Online request

1. The edge authenticates the caller and assigns request, tenant, and policy context.
2. The assistant retrieves only within the caller's authorized corpus scope.
3. The assistant calls a stable LiteLLM alias, not a provider-specific mutable model name.
4. Tool calls are checked against an allowlist. Side effects require an explicit approval token.
5. The response and bounded telemetry are returned. Raw content is recorded only when policy
   permits it.

### Candidate to production

1. CI lints and tests Python, renders Kubernetes manifests, scans images, and emits SBOMs.
2. Images are pushed by digest and signed with GitHub OIDC; mutable tags are convenience only.
3. Evaluation produces versioned evidence. Failed or missing required suites block release.
4. A reviewed compound manifest is validated, canonicalized, signed, and published.
5. The promotion workflow verifies the release, applies GitHub Environment approval, and records
   signed intent without connecting to a cluster.
6. The reconciler deploys the digest, reports rollout health, and marks the deployment status.

## Deployment and failure boundaries

- Stateless services can scale independently and should tolerate gateway, telemetry, and queue
  interruptions with bounded retries.
- Provider failures are isolated at LiteLLM. Fallbacks must satisfy the same data-region, safety,
  and quality policy; they are not enabled solely for availability.
- Telemetry failure must not block user traffic, but loss and queue saturation must alert.
- Side-effecting MCP failure is fail-closed. Read-only retrieval may degrade to a no-context answer.
- PostgreSQL, object storage, and the signed release record determine recovery. Qdrant, caches, and
  dashboards are rebuildable.

See [systems of record](system-of-record.md) for authority and [security and threat
model](security-threat-model.md) for trust-boundary controls.
