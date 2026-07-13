# Provider outage or quota exhaustion

Use for elevated provider errors, timeouts, 429s, exhausted token/request quota, or a LiteLLM route
with no healthy deployment.

## Contain

1. Record affected aliases, providers, regions, keys, error classes, start time, traffic, spend,
   and current release.
2. Stop batch evaluation and other non-user workloads using the affected quota.
3. Lower concurrency and open the circuit to prevent retry amplification. Honor `Retry-After`.
4. Keep bounded queues; reject or degrade requests before they exceed their useful deadline.
5. Never move data to an unapproved provider or region solely to restore availability.

## Diagnose

- Check LiteLLM route health, key budgets, provider status, account billing, regional quota, model
  retirement, TLS/DNS, and recent config changes.
- Distinguish per-key, per-model, per-region, and account-wide limits.
- Confirm retries are bounded and failures are not caused by oversized context or invalid
  parameters.
- Compare gateway accounting with provider accounting and the unexpected-spend indicators.

## Recover

1. If an approved fallback exists, run its smoke and critical quality cases, then enable it for a
   small traffic slice.
2. Otherwise use a lower-cost approved alias, disable optional LLM features, or return a clear
   retryable response.
3. Request quota through the normal account process; do not share or reuse another environment's
   key.
4. Restore traffic in steps while watching errors, latency, quality, cost, and fallback rate.
5. Drain queued work with capped concurrency and expired-job checks.

## Close

Confirm normal route health and accounting, stop temporary fallback, rerun required evaluations,
and record capacity, retry, alert, or provider-diversity improvements. A permanent route change
requires a new signed compound release.
