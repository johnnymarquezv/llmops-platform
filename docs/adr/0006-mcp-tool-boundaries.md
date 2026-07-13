# ADR 0006: MCP isolation and approval

- Status: Accepted
- Date: 2026-07-13

## Context

The assistant needs external knowledge and business actions. Model-generated tool calls are
untrusted, and giving the assistant broad API credentials creates a confused-deputy and prompt
injection path. Read operations and side effects have different risk.

## Decision

Use MCP as the tool protocol but isolate tools into least-privilege servers. `mcp-knowledge` is
read-only and corpus-scoped. `mcp-tickets` is side-effecting and separates proposal from execution.

A side effect requires a normalized proposal, policy result, explicit human approval bound to the
proposal digest and actor, durable idempotency key, and before/after audit event. MCP servers
enforce authorization and downstream scopes; the assistant cannot override them. Tool inputs,
outputs, iterations, and time are bounded.

## Consequences

- Tool schemas and credentials are isolated from the model-facing application.
- Read-only retrieval can degrade independently while side effects fail closed.
- Approval UX, token issuance, idempotency, and audit storage become security-critical.
- More MCP servers may be appropriate when tools have different owners or trust levels.
- Protocol compatibility does not imply a third-party server is safe; it still requires review.

## Alternatives

Embedding all integrations in the assistant is simpler initially but couples credentials and
authorization to model orchestration. Model confirmation text is not reliable approval. A generic
all-powerful MCP server has an unacceptable blast radius.
