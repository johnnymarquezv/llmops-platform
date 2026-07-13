# ADR 0005: OpenTelemetry and Langfuse observability

- Status: Accepted
- Date: 2026-07-13

## Context

Operators need ordinary service telemetry and model-specific context without binding application
code to one storage backend. LLM traces add prompts, model parameters, token usage, cost,
retrieval, and evaluation details that general metrics alone do not represent well.

## Decision

Instrument services with OpenTelemetry and export OTLP through a collector. Use Prometheus for
metrics, Tempo for traces, Loki for logs, and Grafana for operator views. Use Langfuse for
model-centric traces, generations, costs, and evaluation context, backed by ClickHouse and object
storage.

Correlation IDs and release digests link the two views. Telemetry exporters are asynchronous and
bounded. Raw content capture is disabled by default and governed by the privacy policy.

## Consequences

- Application instrumentation remains portable and backends can change at the collector.
- Operators can correlate a quality issue with latency, provider, release, and tool activity.
- Two trace views add operational cost and require consistent correlation and retention.
- Telemetry loss must alert but must not stop user requests.
- Langfuse and telemetry stores are evidence, not release or business-state authority.

## Alternatives

Provider-only dashboards omit application and tool context. General observability alone can model
LLM events but requires custom schemas and review tools. Sending all content to a hosted telemetry
service conflicts with data-minimization and deployment-neutral goals.
