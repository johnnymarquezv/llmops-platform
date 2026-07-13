# Key rotation

Use for scheduled rotation or suspected compromise of provider, LiteLLM, database, Valkey, Qdrant,
object-store, Langfuse, ClickHouse, MCP, registry, GitHub, encryption, or signing credentials.

## Plan

1. Identify credential owner, consumers, scopes, storage locations, logs, rotation support,
   revocation delay, and rollback window.
2. Reduce scope and budget before replacing the credential.
3. Confirm backups and recovery keys remain usable. Encryption-key rotation needs a tested
   re-encryption and old-key retention plan.
4. For compromise, open a security incident, stop risky use, preserve access logs, and rotate
   immediately.

## Rotate

Prefer overlap:

1. Create a new version with least privilege, expiry, environment restriction, and budget.
2. Store it in the authoritative secret manager; never paste it into Git, Actions logs, chat, or a
   ticket.
3. Update one canary consumer and verify authentication, authorization, audit, cost attribution,
   and telemetry.
4. Roll out remaining consumers through desired state. Confirm no workload still reads the old
   version.
5. Revoke the old credential and verify an authenticated probe with it fails.
6. Search access metadata for post-revocation use and unexpected source identities.

If dual credentials are unsupported, schedule a short outage, stop writers, update server then
clients in the documented order, verify, and reopen traffic.

## Credential notes

- Provider and LiteLLM keys: rotate runtime and evaluation separately; retain hard budgets.
- Database and state-store passwords: use role-specific users; rotate replicas, jobs, and backup
  agents before revocation.
- MCP approval-signing keys: publish a key ID, accept old signatures only through their short
  expiry, and prevent replay across key versions.
- Object encryption keys: do not destroy the old key until every retained object and backup is
  re-encrypted or expired.
- Cosign keyless signing: there is no repository private key. Rotate compromised GitHub access,
  workflow permissions, OIDC trust policy, and environment reviewers; preserve valid bundles.
- GitHub tokens: workflows should use short-lived `GITHUB_TOKEN`; investigate any added PAT.

## Close

Record key ID or version, affected services, creation and revocation times, verification, access-log
review, and next rotation date without recording the secret. Remove temporary overlap and rollback
credentials.
