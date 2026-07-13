# ADR 0004: Promptfoo, evaluator, and MLflow evidence

- Status: Accepted
- Date: 2026-07-13

## Context

LLM changes can regress correctness, grounding, safety, latency, and cost without changing Python
interfaces. Pull requests need fast feedback, while larger asynchronous and adversarial suites
need durable lineage and artifacts.

## Decision

Use Promptfoo for small declarative golden and safety suites in CI. CI caps selected cases,
concurrency, per-call time, and total time, disables sharing and telemetry, and uses a
scoped assistant evaluation key. The assistant reaches providers through a separate,
budget-limited LiteLLM key.

Use the Python evaluator service for asynchronous, scheduled, or larger suites. Store run
parameters and metrics in MLflow and immutable result bytes in object storage. The compound release
references exact suite, dataset, run, artifact digest, and pass result.

Evaluation thresholds are versioned policy. A changed threshold is a reviewed behavior change, not
a way to make a failing run green.

## Consequences

- Developers get readable, bounded feedback while operators retain reproducible evidence.
- Online and offline evaluation share provider routing but use separate keys and quotas.
- Model-graded metrics remain probabilistic and need calibration and periodic human review.
- Evaluation data can contain sensitive content and follows strict access and retention.
- Promptfoo config execution is not trusted with secrets on pull-request code.

## Alternatives

Only unit tests miss semantic regressions. Only a hosted evaluation service increases data
disclosure and platform coupling. A custom evaluation framework provides control but duplicates
dataset, assertion, report, and integration capabilities.
