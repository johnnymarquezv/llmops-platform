# Upgrades

Use for application dependencies, base images, Kubernetes, PostgreSQL, Valkey, Qdrant, ClickHouse,
MinIO/object storage, LiteLLM, Langfuse, MLflow, observability components, and provider models.

## Prepare

1. Name an owner, maintenance window, compatibility range, rollback boundary, and success metrics.
2. Read upstream release and security notes, including every skipped version.
3. Inventory APIs, CRDs, schemas, storage formats, clients, dashboards, and provider features that
   depend on the component.
4. Capture a fresh verified backup and complete an isolated restore when storage format or schema
   changes.
5. Pin the new image or dependency exactly; refresh vulnerability scan, SBOM, and signature
   evidence.
6. Render all Kustomize overlays and run unit, integration, golden, adversarial, latency, cost, and
   restore checks as applicable.

## Execute

1. Upgrade development, then staging with production-like data volume but de-identified content.
2. Run backward-compatible database expansion before application cutover. Contract old columns in
   a later release.
3. Upgrade stateful replicas according to upstream quorum and version-skew rules. Never improvise a
   rolling strategy for a single-node local manifest.
4. Canary stateless services and model routes. Keep the last good digest and compatible data path
   available.
5. Observe errors, latency, saturation, queue depth, data integrity, quality, cost, telemetry loss,
   and reconciliation drift through a normal workload window.

## Special cases

- Kubernetes: check removed APIs, admission behavior, CSI/CNI compatibility, Pod Security, and
  controller skew before nodes.
- PostgreSQL/ClickHouse/Qdrant/object storage: prove backup restore and downgrade limitations before
  format changes.
- Model or provider API: treat as a behavioral release; pin revision and run full required
  evaluations.
- LiteLLM or MCP schema: test retries, budgets, tool authorization, and idempotency.
- Langfuse/telemetry: test migrations and redaction; telemetry loss must not block requests.
- Vulnerability scanner exception: fail closed by default. A time-bounded exception must name the
  CVE, affected digest, exploitability analysis, compensating control, owner, and expiry. Store the
  approval with release evidence; never weaken the workflow threshold globally.

## Complete

Publish and promote a new signed compound release where behavior or artifacts changed. Remove the
rollback path only after the observation window and a new backup. Record versions, migration
results, evidence, actual downtime, and follow-up work.

If acceptance fails, stop and follow [rollback](rollback.md); do not stack unreviewed fixes on an
uncertain migration.
