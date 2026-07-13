# Unexpected spend

Use when spend velocity, tokens, request volume, evaluator use, fallback use, or infrastructure cost
departs materially from forecast.

## Contain

1. Record current and forecast spend, time window, tenant, alias, provider, key, workflow, release,
   and request volume.
2. Pause nonessential evaluations, batch jobs, red-team generation, and backfills.
3. Apply the dedicated key's hard budget or rate limit. Do not disable accounting or alerts.
4. If abuse or key theft is possible, revoke the key and follow [key rotation](key-rotation.md).
5. Cap agent/tool iterations, output tokens, retrieval size, concurrency, and retries at the
   gateway and application.

## Diagnose

- Reconcile LiteLLM, provider, and cloud billing by key, model, tenant, and request ID.
- Look for traffic growth, retry loops, cache loss, context inflation, high-cost fallback, grader
  multiplication, stuck queues, duplicate jobs, leaked keys, or changed provider pricing.
- Verify token and cost fields are complete; missing accounting is itself an incident.
- Separate LLM spend from ClickHouse, object storage, egress, logging cardinality, and idle
  Kubernetes resources.

## Recover

1. Stop the cause: cancel duplicate jobs, restore cache, remove bad fallback, block abusive
   callers, or revert the responsible release.
2. Use an approved lower-cost model only after critical quality and safety checks.
3. Restore workload classes separately with per-key budgets and alert thresholds.
4. Backfill accounting from provider data without storing raw content.

## Close

Confirm spend velocity remains normal for one billing window, provider and gateway totals
reconcile within the documented tolerance, and no hidden queue remains. Record budget, anomaly,
ownership, or capacity changes and add a regression for the triggering pattern.
