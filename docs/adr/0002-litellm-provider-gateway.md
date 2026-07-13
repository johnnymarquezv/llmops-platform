# ADR 0002: LiteLLM provider gateway

- Status: Accepted
- Date: 2026-07-13

## Context

Applications and evaluators need stable model names while providers differ in APIs, credentials,
quotas, regions, failure behavior, and usage reporting. Direct provider calls spread routing and
budget policy through application code and make outage response risky.

## Decision

Route normal hosted-model traffic through LiteLLM. Applications call governed aliases such as
`assistant-default`; configuration maps an alias to an exact eligible model and parameters.
LiteLLM owns provider credentials, retries, health, routing, rate limits, and spend accounting.

Runtime and evaluation use separate scoped virtual keys and budgets. Fallback routes are explicit,
tested for quality and privacy eligibility, and observable. The signed compound release records
the provider, model revision, and parameters behind the released alias.

## Consequences

- Provider changes usually do not require application API changes.
- Central budgets and telemetry improve incident containment.
- LiteLLM becomes a critical availability and policy boundary and needs redundancy and protected
  configuration.
- A gateway cannot normalize semantic model differences; evaluations remain required.
- Provider-native features may need an approved extension rather than bypassing the gateway.

## Alternatives

Direct SDK calls reduce one network hop but duplicate credentials, retry, and budget logic.
Building a custom gateway creates long-term provider maintenance. A single provider simplifies
operations but does not meet portability or outage-isolation goals.
