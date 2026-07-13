# Data privacy and retention

This is an engineering baseline, not legal advice. The data owner and privacy counsel must map it
to applicable contracts, residency rules, legal holds, and data-subject rights. Where requirements
conflict, use the shorter retention unless a documented legal hold requires otherwise.

## Principles

- Collect the minimum content needed for the declared purpose.
- Keep identifiers, content, and operational metadata separate where practical.
- Do not place secrets, authentication material, payment data, health data, or government
  identifiers in prompts unless a specifically approved use case and provider contract permits it.
- Prefer deterministic metadata and aggregate metrics over raw prompt or response capture.
- Use per-tenant access controls and deletion indexes from ingestion onward.
- Make retention enforceable in each store; a policy document alone is not a control.
- Treat embeddings, traces, eval reports, and backups as potentially as sensitive as source text.

## Classification

Use four handling classes:

- **Public**: approved for unrestricted disclosure.
- **Internal**: ordinary company information with authenticated access.
- **Confidential**: customer content, personal data, source documents, prompts, responses, and
  business-sensitive evaluation data.
- **Restricted**: credentials, regulated data, highly sensitive identifiers, security evidence,
  and legal-hold material.

The assistant path supports Public through Confidential only by default. Restricted data requires
a separate threat model, provider approval, encryption and access design, and explicit content
capture policy.

## Collection boundaries

### Online requests

Record request ID, tenant, selected release, model alias, token counts, latency, status, safety
outcome, and cost. Capture raw prompts, responses, or retrieved chunks only when:

- the purpose is documented;
- the caller and tenant policy allow it;
- secrets and configured identifiers are redacted before export;
- sampling and retention are bounded;
- access is limited to named roles;
- the provider contract is eligible for the data class.

### Model providers

Use enterprise/API terms that prohibit training on submitted data and define provider retention,
subprocessors, region, incident notification, and deletion. Disable provider-side request logging
where possible. LiteLLM aliases must not silently fall back to an ineligible provider or region.

### Retrieval

Preserve source ACL and tenant metadata through parsing, chunking, embedding, and indexing. Do not
infer authorization from vector similarity. Store corpus and transformation versions in the
release manifest. Embeddings remain Confidential unless the data owner classifies them lower.

### Evaluation

Use synthetic or de-identified fixtures when possible. Golden datasets need an owner, provenance,
permitted purpose, review date, and deletion key. Promptfoo artifacts are private, are never shared
to Promptfoo Cloud by CI, and have short Actions retention. Human review exports must follow the
same controls.

### MCP tools

Store the minimum normalized proposal and result needed for audit. Do not copy entire conversations
into downstream tickets. Redact tool responses before feeding them back to the model.

## Recommended baseline retention

These defaults start when the record is created. Shorter tenant or legal requirements win.

- Raw prompt, response, retrieved-content, and model-trace content: **7 days**, disabled by default
  in production.
- Redacted Langfuse traces and detailed evaluation debugging: **30 days**.
- Tempo traces and Loki application logs without raw content: **30 days**.
- Prometheus high-resolution metrics: **30 days**; approved aggregates may remain **13 months**.
- Promptfoo GitHub Actions evidence: **7 days**.
- Container SBOM and scan artifacts in Actions: **30 days**; release-linked SBOMs follow the
  release lifetime.
- Passed release evaluation evidence in object storage and MLflow: release lifetime plus **1
  year**, unless reproducibility or regulation requires longer.
- Failed or exploratory evaluation runs: **90 days** unless linked to an incident.
- Approval, security, MCP side-effect, and administrative audit events: **400 days**.
- Cost and token accounting: **400 days**, without raw content.
- Valkey cache and ephemeral queue results: **24 hours** after completion; durable job state lives
  in PostgreSQL.
- Database and object-store backups: **35 days**, with at least one monthly restore point retained
  **13 months** where policy permits.
- Local OrbStack data: disposable; remove within **7 days** after the task.

Legal holds suspend only the affected records and require an owner, reason, scope, start time, and
review date.

## Store-specific enforcement

- PostgreSQL: partition time-series and audit data, run reviewed deletion jobs, and retain deletion
  evidence. Avoid cascading deletes that destroy required audit linkage.
- Langfuse and ClickHouse: configure project retention and content capture; purge event/object
  payloads together.
- Loki, Tempo, and Prometheus: set backend lifecycle and compaction, not only query limits.
- Object storage and MinIO: enable encryption, versioning, lifecycle expiration, and protected
  buckets for held evidence. Do not grant applications bucket-wide deletion.
- MLflow: deleting a run record does not guarantee artifact deletion; remove both and record
  hashes.
- Qdrant: delete by tenant and document identifiers, compact or rebuild the collection, and verify
  replicas and snapshots.
- GitHub: restrict Actions and Release access. Do not publish content-bearing evidence in a public
  repository.
- Backups: encrypt with separate keys, restrict restore access, expire copies, and propagate
  deletion at normal backup expiry unless law requires immediate destruction.

## Deletion procedure

1. Authenticate the requester and establish tenant, subject, document, request, trace, and tool
   identifiers without searching raw content broadly.
2. Check legal hold and record the authorized scope and deadline.
3. Stop new ingestion or re-indexing for the affected identifiers.
4. Delete or irreversibly de-identify PostgreSQL content while preserving minimum audit proof.
5. Delete Langfuse/ClickHouse events, Loki/Tempo content, MLflow runs, and object artifacts.
6. Delete Qdrant points by stable identifiers and verify search no longer returns them.
7. Remove relevant prompt/eval datasets or issue a new redacted version; never mutate a signed
   release silently.
8. Record which backups still contain the data and their expiry. Prevent a restore from
   reintroducing deleted records by maintaining a deletion ledger.
9. Verify with metadata queries, not by copying sensitive content into the ticket.
10. Notify the data owner and retain only the deletion evidence allowed by policy.

## Leakage response

Suspected leakage overrides normal retention: restrict access, stop content capture and affected
provider routes, preserve narrowly scoped evidence, rotate exposed credentials, and follow
[suspected data leakage](runbooks/leakage.md). Do not delete incident evidence until the incident
lead and privacy owner approve it.

## Ownership and review

- Product/data owner: purpose, collection, dataset provenance, and tenant commitments.
- Privacy owner: classification, data-subject workflow, residency, provider terms, and holds.
- Security owner: encryption, redaction, access, audit, and incident response.
- Platform owner: lifecycle jobs, backups, restore filtering, and evidence.

Review retention quarterly and whenever a provider, region, data class, telemetry sink, or
evaluation dataset changes.
