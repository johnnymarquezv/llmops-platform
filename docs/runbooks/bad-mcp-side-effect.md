# Bad MCP side effect

Use when a tool creates, changes, sends, or deletes something unintended, duplicated, unauthorized,
or inconsistent with the approved proposal.

## Contain

1. Disable the affected MCP action or revoke its downstream credential. Keep read-only tools
   available only if isolation is proven.
2. Stop retries and queue consumers for the action. Preserve the idempotency record.
3. Record actor, tenant, request and trace IDs, proposal digest, approval ID, policy version,
   idempotency key, downstream object ID, release digest, and UTC time.
4. Notify the downstream system owner. Do not delete the object until they decide whether evidence
   or business workflow requires it.

## Diagnose

Trace proposal creation, normalized fields, policy result, approval presentation, approver,
approval-token claims, execution request, retries, and downstream response. Determine whether the
cause was prompt injection, misleading approval UX, stale or forged approval, schema mismatch,
authorization failure, replay, timeout ambiguity, or downstream behavior.

Check for sibling actions sharing the credential, proposal, approval, or idempotency key.

## Recover

1. Use the downstream system's supported compensating action; never issue an unreviewed inverse
   model call.
2. Record before/after state and link the compensation to the original audit event.
3. Rotate the credential if scope or token integrity is in doubt.
4. Fix server-side authorization, proposal binding, schema validation, idempotency, or approval UX.
5. Add a synthetic regression covering the failure and duplicate/replay behavior.
6. Re-enable in read-only or canary mode, then require a second reviewer for initial side effects.

## Close

Confirm downstream correctness, affected-object search, audit completeness, approver and owner
notification, and no queued duplicate remains. Record customer impact and whether stronger tool
isolation or narrower credentials are required.
