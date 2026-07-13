# Architecture decision records

ADRs are immutable after acceptance except for spelling or links. Supersede a decision with a new
ADR rather than rewriting its trade-offs.

- [0001: Kubernetes and Kustomize](0001-kubernetes-kustomize.md)
- [0002: LiteLLM provider gateway](0002-litellm-provider-gateway.md)
- [0003: Purpose-specific state stores](0003-purpose-specific-state-stores.md)
- [0004: Promptfoo, evaluator, and MLflow evidence](0004-evaluation-evidence.md)
- [0005: OpenTelemetry and Langfuse observability](0005-observability-stack.md)
- [0006: MCP isolation and approval](0006-mcp-tool-boundaries.md)
- [0007: Signed compound releases](0007-signed-compound-releases.md)
- [0008: GitHub Actions and Argo Workflows](0008-ci-and-in-cluster-pipelines.md)

Each ADR records context, decision, consequences, and credible alternatives. Operational settings
belong in configuration and runbooks, not in an ADR.
