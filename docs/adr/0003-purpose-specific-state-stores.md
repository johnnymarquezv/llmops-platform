# ADR 0003: Purpose-specific state stores

- Status: Accepted
- Date: 2026-07-13

## Context

The platform needs transactional control state, short-lived queues and locks, immutable artifacts,
vector retrieval, and high-volume trace analytics. Treating one database as every workload either
weakens guarantees or couples serving to analytical load.

## Decision

Use:

- PostgreSQL for durable control-plane, approval, idempotency, and audit metadata;
- Valkey for caches, rate limits, locks, and queues only;
- S3-compatible object storage for immutable corpora, evaluation evidence, artifacts, and backups;
- Qdrant for derived vector-serving indexes;
- ClickHouse behind Langfuse for high-volume model trace analytics.

The [systems-of-record document](../system-of-record.md) defines authority and rebuild direction.
Local overlays may run single-node PostgreSQL, Valkey, MinIO, Qdrant, and ClickHouse. Production
must use supported highly available topologies or managed equivalents.

## Consequences

- Each workload receives suitable consistency and query behavior.
- Qdrant and Valkey can be rebuilt without redefining business truth.
- Operators must secure, back up, upgrade, and monitor several systems.
- Cross-store transactions are avoided; durable jobs use explicit state transitions and
  idempotency.
- Object and metadata integrity is checked with digests in the release manifest.

## Alternatives

PostgreSQL extensions could cover vectors and queues at smaller scale but increase contention and
failure coupling. A single cloud data platform reduces components but weakens cloud neutrality.
Using Qdrant or Valkey as the only corpus copy would make recovery and deletion evidence fragile.
