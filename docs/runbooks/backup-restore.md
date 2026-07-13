# Backup and restore

## Backup contract

Each environment defines approved RPO and RTO. At minimum, back up:

- PostgreSQL base backups plus continuous WAL needed for point-in-time recovery;
- versioned object buckets for MLflow, corpora, evaluation evidence, Langfuse events, and release
  support artifacts;
- Qdrant snapshots tied to collection and corpus versions;
- ClickHouse backups when Langfuse trace recovery is required;
- encrypted secret-manager metadata and key-recovery procedure, not plaintext in the backup job;
- Git commit, signed compound release, Sigstore bundle, desired-state revision, and migrations.

Valkey is not a system of record. Preserve it only when queue recovery has a tested
duplicate-safe procedure.

Backup jobs use a separate identity that can create immutable backup objects but cannot alter
production data. Encrypt with a key separated from workload credentials, replicate across the
required failure boundary, and alert on age, size anomaly, failure, and expiry.

## Restore drill

Run at least monthly in an isolated account, project, or namespace with blocked external side
effects.

1. Open a change record with restore point, expected RPO/RTO, owners, and isolation.
2. Verify backup manifest, object versions, checksums, encryption-key access, and signed release
   before changing any workload.
3. Restore PostgreSQL to a new instance at the chosen UTC point. Run engine integrity checks,
   migration-version checks, row-count/relationship checks, and sampled application queries.
4. Restore object metadata and versions, then verify artifact digests referenced by MLflow and the
   release.
5. Restore MLflow metadata and confirm run-to-object links.
6. Restore or rebuild Qdrant from the released corpus, parser/chunker, embedding revision, and
   collection snapshot. Verify known retrieval fixtures and tenant filters.
7. Restore ClickHouse only if required; verify Langfuse can read a bounded sample without exposing
   content.
8. Start Valkey empty. Recreate pending work from durable PostgreSQL job state with idempotency
   checks.
9. Deploy the exact signed release into the isolated target. Disable provider calls and
   side-effecting MCP, or use mocks.
10. Run health, schema, authorization, retrieval, evaluation, and audit-continuity checks.
11. Record actual RPO/RTO, missing data, checksum results, and cleanup evidence.

## Incident restore

1. Declare the incident and stop writes or isolate the damaged environment.
2. Preserve current disks, WAL, object versions, logs, and audit evidence before restore.
3. Select the recovery point with application, database, security, and data owners. Account for
   deletions and legal holds.
4. Restore into new infrastructure when possible; do not overwrite the only remaining copy.
5. Follow the restore order in [systems of record](../system-of-record.md).
6. Apply a deletion ledger before reopening traffic so erased records are not resurrected.
7. Compare signed desired state, database release registration, deployed image IDs, and model
   routes.
8. Cut traffic over gradually, monitor writes and duplicate side effects, and keep the old
   environment read-only until acceptance.

## Acceptance

A restore is successful only when integrity checks, critical user flows, authorization,
idempotency, retrieval fixtures, audit continuity, telemetry, backup re-enrollment, and owner
sign-off pass. A green backup job alone is not recovery evidence.
