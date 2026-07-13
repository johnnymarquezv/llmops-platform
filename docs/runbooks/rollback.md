# Rollback

Rollback restores a complete previously approved compound release. Reverting only the container
while leaving a newer prompt, model route, corpus, tool schema, or migration can create a state
that was never evaluated.

## Decide

Rollback for user harm, security control failure, sustained error or latency breach, failed
quality gate, data-integrity risk, uncontrolled spend, or rollout that cannot complete inside the
change window.

Record current and target release digests, reason, incident/change ID, database compatibility,
irreversible side effects, and owner approval. Pause promotions and background jobs that write
incompatible state.

## Verify the target

1. Verify the target manifest's Cosign bundle and checksums.
2. Confirm every image, prompt, policy, model revision, corpus snapshot, tool schema, and evaluation
   artifact remains available.
3. Verify current data and database schema are backward compatible.
4. If a migration is irreversible, use forward recovery or restore into new infrastructure; do not
   run an improvised down migration.
5. Confirm old provider routes and credentials remain eligible and budgeted.

## Execute

1. Dispatch the protected promotion workflow for the last good signed release and state
   “rollback” plus the incident/change ID in the reason.
2. Let the pull-based reconciler apply the target digest. Do not use mutable tags.
3. For urgent break-glass rollback, use an exact context and digest, capture the pre-change state,
   and immediately create the matching reviewed desired-state change.
4. Monitor rollout status, startup/migration logs, error rate, latency, queue depth, quality, cost,
   retrieval fixtures, MCP authorization, and telemetry.
5. If writes occurred under the bad release, reconcile or compensate them explicitly. A workload
   rollback does not undo business side effects.

## Validate and close

Run critical smoke, authorization, golden, adversarial, retrieval, and side-effect-boundary tests.
Confirm served image IDs and model routes match the target manifest. Mark the deployment failed or
successful accurately, preserve incident evidence, and keep promotions paused until the defect has
a new regression case.

Do not delete the failed release or overwrite its evidence. Correct it with a new signed version.
