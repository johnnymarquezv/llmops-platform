# Systems of record

A system of record is the authority used to resolve conflicts and rebuild another system. Being
durable does not automatically make a store authoritative.

## Authority by concern

### Git

Git is authoritative for reviewed source, prompts, policies, evaluation suite definitions,
Kustomize desired state, migrations, and architecture decisions. Production changes use pull
requests and immutable commit IDs. Generated files and runtime edits in a cluster are not fed back
into Git automatically.

### Signed compound release

The canonical `release-manifest.json` attached to a GitHub Release, its Sigstore bundle, and its
digest are authoritative for what constitutes a releasable compound application. It binds:

- application and MCP server image digests;
- model provider, model, revision, and inference parameters;
- prompt and output-schema digests;
- corpus, parser, chunker, embedding, collection, and snapshot identifiers;
- policy, telemetry, and retention-policy digests;
- required evaluation artifacts and their pass result.

A tag or MLflow label that disagrees with the verified manifest loses. Releases are never replaced
in place; issue a new version.

### PostgreSQL

PostgreSQL is authoritative for control-plane operational metadata: identities or identity
references, authorization state, release registrations, approval decisions, idempotency records,
and audit events. Database migrations are authoritative in Git; migrated data is authoritative in
PostgreSQL. Use point-in-time recovery in production.

Do not store provider keys or long-lived secret plaintext in application tables. Store a secret
manager reference and limited metadata.

### Object storage and MLflow

Object storage is authoritative for immutable artifact bytes: evaluation outputs, approved
datasets, model or adapter artifacts, corpus snapshots, and backup objects. Object versioning and
retention controls must be enabled in production.

MLflow is the searchable index for experiments, runs, metrics, artifact locations, and lineage.
The signed manifest carries the exact run and artifact digest used for release. If MLflow metadata
and object bytes disagree, quarantine the run and verify the object digest before recovery.

### Source corpus

The approved, versioned corpus snapshot in object storage or its governed upstream repository is
authoritative for retrieval content. Qdrant is a derived projection identified by corpus,
transformation, embedding revision, and collection snapshot. Rebuild Qdrant instead of treating it
as the only copy.

### Secret manager

The organization-approved external secret manager is authoritative for secret values and
versions. A Kubernetes Secret is a delivery cache. GitHub Environment secrets are limited to CI
provider access and must never contain kubeconfig, cluster tokens, or production application
secrets.

### Promotion and observed deployment

The signed promotion intent plus GitHub Environment approval is authoritative for permission to
promote. The Git desired-state commit consumed by the pull-based reconciler is authoritative for
the requested cluster state. Kubernetes rollout status and workload telemetry are authoritative
for observed state.

A queued GitHub deployment created by `.github/workflows/promote.yml` records intent only. The
reconciler must update it to `in_progress`, then `success` or `failure`.

## Explicitly non-authoritative stores

- Valkey is transient queue, lock, rate-limit, and cache state.
- Langfuse and ClickHouse are model-observability evidence, not release configuration.
- Prometheus, Tempo, Loki, and Grafana are operational evidence, not business records.
- GitHub Actions caches and artifacts are convenience copies with finite retention.
- Mutable OCI tags are discovery aliases; only image digests are deployable identity.
- A developer's local OrbStack volumes are disposable.

## Conflict handling

1. Stop writes to the disputed resource.
2. Preserve database WAL, object versions, audit events, signatures, and relevant telemetry.
3. Verify signatures and hashes before comparing content.
4. Select the authority above; do not merge derived state back into it without review.
5. Rebuild dependent indexes and caches from the authority.
6. Record the decision, lost interval, and validation evidence in the incident or change record.

## Recovery order

1. Restore identity, encryption keys, and secret-manager references without reusing compromised
   credentials.
2. Restore PostgreSQL to the selected recovery point and run integrity checks.
3. Restore object metadata and immutable artifact versions.
4. Restore MLflow and verify referenced object digests.
5. Rebuild Qdrant collections from the released corpus and transformation versions.
6. Recreate Valkey queues only from durable job state; otherwise start them empty.
7. Reconcile the signed release through GitOps and verify runtime health.
8. Re-enable telemetry ingestion and compare the observed state with the promotion record.

The detailed procedure is in [backup and restore](runbooks/backup-restore.md).
