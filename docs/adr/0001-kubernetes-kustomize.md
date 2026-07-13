# ADR 0001: Kubernetes and Kustomize

- Status: Accepted
- Date: 2026-07-13

## Context

The platform must run locally and on different cloud providers without making one vendor's
application service the architecture boundary. Runtime components include stateless APIs,
workers, stateful dependencies, policies, and environment-specific sizing. The team needs rendered
YAML that is reviewable and works with pull-based GitOps.

## Decision

Use Kubernetes as the runtime portability boundary and Kustomize for manifest composition.
Reusable base and component directories contain vendor-neutral resources; `local-core`,
`local-full`, `staging`, and `production` overlays select components and patch environment
settings.

CI renders every Kustomization with load restrictions, rejects remote bases, and validates
rendered resources with kubeconform. Production deploys consume reviewed render inputs and
digest-pinned images.

## Consequences

- The same control and runtime topology can be exercised in OrbStack and hosted Kubernetes.
- Reviewers see ordinary YAML and patches; no template language is required.
- Kubernetes operations, admission policy, network policy, storage classes, and controller
  lifecycle remain operator responsibilities.
- Kustomize is intentionally not a secret manager or release registry.
- Third-party manifests must be vendored or managed separately and versioned explicitly.

## Alternatives

Helm offers packaging and templating but increases render-time logic and values indirection for
this reference platform. A cloud-specific serverless design reduces cluster operations but defeats
the portability goal. Raw duplicated YAML makes environment drift too likely.
