# Suspected data leakage

Use for secrets, personal data, tenant content, system prompts, approval tokens, or restricted
documents appearing in model output, logs, traces, evaluation artifacts, tools, or provider
records.

## Contain

1. Declare a security/privacy incident and restrict the incident channel and artifacts.
2. Disable the affected route, tool, corpus, content capture, or provider alias. Prefer a known-safe
   fallback or fail closed.
3. Revoke exposed credentials immediately; do not wait to prove they were used.
4. Restrict access to affected Langfuse, ClickHouse, Loki, Tempo, MLflow, object-store, and Actions
   artifacts. Disable public links.
5. Preserve narrowly scoped hashes, IDs, access logs, release digests, and UTC times. Do not paste
   leaked content into tickets.

## Scope

Determine:

- data class, subjects or tenants, source system, and whether the content was real or synthetic;
- first and last exposure, request and trace IDs, model/provider, region, release, corpus snapshot,
  MCP call, and recipients;
- all copies in provider logs, telemetry, caches, evaluation outputs, object versions, backups, and
  downstream tickets;
- whether retrieval ACL, redaction, prompt injection, logging, or operator export caused it.

Contact privacy, legal, and the provider through the approved incident path. Preserve notification
deadlines without speculating to users.

## Eradicate and recover

1. Fix the source boundary: ACL, redaction, corpus filter, prompt/tool policy, output filter, or
   logging configuration.
2. Purge active copies under privacy-owner direction; record backup expiry and a deletion tombstone
   so restore cannot reintroduce data.
3. Rotate all possibly exposed keys using [key rotation](key-rotation.md).
4. Rebuild affected Qdrant collections from an approved corpus if retrieval scope was wrong.
5. Add a non-sensitive canary regression case and run leakage and cross-tenant tests.
6. Release and promote a new signed compound version, then restore traffic gradually.

## Close

Confirm deletion or legal hold in each store, provider response, credential revocation, access-log
review, affected-party decision, and monitoring. Record the control gap and owner without retaining
unnecessary leaked content.
