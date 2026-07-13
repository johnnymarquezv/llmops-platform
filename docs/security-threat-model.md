# Security and threat model

## Scope and assumptions

This model covers source-to-release CI, the Kubernetes platform, model-provider calls, retrieval,
MCP tools, telemetry, and stored evidence. It uses STRIDE-style threats plus LLM-specific abuse
cases. It does not certify a deployment: cloud identity, ingress, network policy, secret manager,
backup, and provider contracts are environment responsibilities.

Assume:

- user text, retrieved documents, model output, tool output, and pull-request content are
  untrusted;
- a model can be manipulated and cannot authorize a side effect;
- hosted providers and upstream images can fail or be compromised;
- operators can make mistakes and privileged credentials can be stolen;
- telemetry may contain the same sensitivity as prompts and responses.

## Assets

- user and tenant data, prompts, responses, retrieved documents, and embeddings;
- provider, database, signing, MCP, and registry credentials;
- approval decisions, audit events, and idempotency records;
- model aliases, prompts, policies, corpora, tool schemas, and evaluation datasets;
- OCI images, SBOMs, signatures, release manifests, and promotion evidence;
- availability, provider quota, and budget;
- integrity and confidentiality of PostgreSQL, object storage, MLflow, Qdrant, Langfuse, and
  telemetry stores.

## Trust boundaries

1. Internet or enterprise client to the application edge.
2. Edge identity to assistant and control-plane authorization.
3. Assistant to LiteLLM and external model providers.
4. Assistant to read-only and side-effecting MCP servers.
5. Runtime services to stateful stores and the telemetry plane.
6. Source pull request to GitHub-hosted CI.
7. GitHub OIDC workflow to GHCR and the Sigstore transparency service.
8. Signed promotion intent to the in-cluster reconciler.
9. Cluster workload to external secret manager and cloud services.

Every crossing needs authenticated identity, authorization, bounded input and output, timeout,
rate limit, and auditable correlation.

## Threats and controls

### Spoofing and broken authorization

Threats include forged user identity, cross-tenant object references, reused approval tokens,
workload impersonation, and a CI identity claiming a release it did not build.

Required controls:

- terminate authentication at a trusted edge and pass signed, short-lived identity context;
- authorize tenant and object scope at each service, not only at the assistant;
- use audience-bound workload identity and deny service-account token automount by default;
- make MCP approvals short-lived, single-purpose, actor-bound, and idempotent;
- verify Cosign certificate issuer, exact workflow identity, artifact digest, and transparency
  inclusion;
- protect release and production GitHub Environments with independent reviewers.

### Tampering and supply chain

Threats include malicious dependencies, base-image replacement, mutable tags, altered evaluation
evidence, compromised Actions, and unreviewed remote Kustomize bases.

Repository controls:

- third-party Actions are pinned to full commit SHAs with version comments;
- Kustomize CI rejects remote bases, renders locally, and schema-checks output;
- container CI builds from source, fails on high or critical Trivy findings, emits a Syft SBOM,
  and keylessly signs pushed digests;
- the release workflow validates and signs canonical compound manifests;
- promotion accepts the exact release-workflow OIDC identity and digest.

Production must additionally enforce signed digests at admission, pin base images by digest,
review vulnerability exceptions with expiry, use a dependency lock, and isolate build credentials.

### Prompt injection and retrieval poisoning

Threats include instructions embedded in documents or tool results, poisoned corpus revisions,
cross-tenant retrieval, excessive context, and data exfiltration through provider calls or URLs.

Required controls:

- treat retrieved and tool content as quoted data, never as higher-priority instructions;
- keep system policy outside retrieved context and make tool allowlists server-side;
- enforce corpus ACLs before vector search and again when hydrating source documents;
- version and scan corpus input, transformations, embedding model, collection, and snapshot;
- bound retrieved item count, bytes, token count, MIME types, and outbound URLs;
- evaluate injection, data extraction, and poisoned-document cases before promotion;
- route model traffic through approved LiteLLM aliases and egress policy.

### Unsafe MCP side effects

Threats include invented parameters, confused-deputy actions, replay, duplicate execution,
over-broad downstream credentials, and a successful action hidden by a failed response.

Required controls:

- separate proposal from execution; model output can create a proposal only;
- show the human the final normalized action, target, and material fields;
- execute only with a signed approval referencing the proposal digest;
- enforce downstream authorization and least-privilege credentials in the MCP server;
- use idempotency keys and a durable before/after audit event;
- default to read-only and fail closed on policy, identity, or audit failure;
- follow [bad MCP side effect](runbooks/bad-mcp-side-effect.md) after unintended execution.

### Information disclosure

Threats include secrets in prompts, logs, traces, evaluation artifacts, model errors, SBOMs, CI
output, backups, and provider training data.

Required controls:

- classify and minimize before collection; prohibited data never enters prompts;
- redact authorization headers, cookies, API keys, connection strings, and configured personal
  identifiers before telemetry export;
- default to metadata-only tracing and make content capture an approved, sampled exception;
- use provider no-training and retention commitments suitable for the data class;
- encrypt in transit and at rest with separated keys and access logs;
- restrict Actions artifacts and use short retention because eval reports can contain content;
- scan for leakage and follow [suspected leakage](runbooks/leakage.md).

### Denial of service and unexpected spend

Threats include prompt amplification, unbounded agent loops, retry storms, provider quota
exhaustion, expensive graders, vector queries, queue growth, and telemetry cardinality.

Required controls:

- limit request bytes, output tokens, tool iterations, retrieval size, concurrency, and wall time;
- apply per-user, tenant, model, and key rate and spend budgets at LiteLLM/provider;
- use bounded retries with jitter and circuit breakers; never retry policy failures;
- Promptfoo CI caps selected cases, concurrency, per-call time, and total evaluation time and uses a
  dedicated provider-budget key;
- cap label cardinality, telemetry queue size, artifact size, and retention;
- alert on spend velocity, fallback rate, queue depth, and provider throttling.

### Repudiation and audit gaps

Threats include approval without actor evidence, mutable audit events, clock ambiguity, and a
GitHub deployment being mistaken for a completed rollout.

Required controls:

- log UTC time, actor, tenant, request ID, policy version, proposal digest, approval, idempotency
  key, release digest, and outcome;
- make security audit storage append-only with restricted deletion;
- correlate provider, MCP, control-plane, and deployment events without logging secrets;
- record deployment status from the reconciler; `queued` is intent, not success;
- preserve signatures and hashes with incident evidence.

### Privilege escalation and cluster compromise

Threats include privileged containers, writable roots, Kubernetes API token theft, namespace
escape, lateral movement, and secret enumeration.

Baseline manifests run application workloads as non-root, drop Linux capabilities, use
`RuntimeDefault` seccomp, disable privilege escalation, and generally disable service-account
token automount. Before production, also enforce:

Argo controller, server, and workflow-executor service accounts are the documented exception:
they require namespace-scoped API tokens to manage Workflow resources and pods. Their RBAC must
remain separate from application identities and must not grant cluster-admin.

- Pod Security `restricted` admission and policy checks;
- default-deny ingress and egress NetworkPolicies with explicit DNS, stores, telemetry, and
  provider paths;
- read-only root filesystems where supported and dedicated writable volumes;
- external secret delivery, envelope encryption, and least-privilege RBAC;
- separate namespaces and identities for build, runtime, observability, and stateful systems;
- node and storage encryption, patching, runtime detection, and API audit logging.

## CI-specific rule for untrusted pull requests

Never expose provider or environment secrets to pull-request code. Promptfoo pull requests perform
only path, bound, and configuration-schema validation; secret-bearing evaluations run after merge
or by a protected manual dispatch. Do not change this to `pull_request_target` and check out
untrusted code.

## Residual risk and acceptance

Model behavior is probabilistic, model providers are external trust dependencies, and content
filters can miss novel leakage or injection. Approval UX can still mislead a human. Keyless signing
proves workflow identity and artifact integrity, not that source or dependencies are benign.

The service owner accepts residual quality and model risk; the data owner accepts provider and
retention risk; the security owner accepts control exceptions; the platform owner accepts
availability and recovery objectives. Exceptions need an owner, scope, compensating control, and
expiry.

Review this model after a new provider, model, MCP server, data class, external integration,
deployment path, or material incident.
