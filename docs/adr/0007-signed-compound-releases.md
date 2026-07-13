# ADR 0007: Signed compound releases

- Status: Accepted
- Date: 2026-07-13

## Context

An LLM application's behavior depends on more than its container. Model revision, prompt,
retrieval corpus and transformation, tool schemas, policies, and evaluation evidence can change
independently. A container tag alone cannot support audit, rollback, or reproducibility.

## Decision

Promote a versioned compound release manifest as the immutable unit. It resolves every component
to an exact version or digest and links required evaluation evidence. Release CI validates the
manifest, emits deterministic JSON, signs it keylessly with Cosign using GitHub OIDC, and publishes
the manifest, signature bundle, and checksums as GitHub Release assets.

Images are built by digest, scanned with Trivy, described by a Syft SPDX SBOM, and signed. Protected
promotion verifies the exact release-workflow identity and records a separately signed intent.
Cluster access remains pull-based and outside GitHub Actions.

## Consequences

- Rollback and audit refer to one digest that describes the full behavior set.
- Release consumers must verify certificate issuer, workflow identity, signature, and digest.
- Signing proves provenance and integrity, not quality; evaluation and review remain required.
- Changing any bound component produces a new release.
- GitHub and Sigstore availability affect new releases but not verification of preserved bundles.

## Alternatives

Mutable tags are easy but do not identify behavior. A long-lived signing key increases theft and
rotation risk. Letting a push workflow deploy directly would place cluster credentials in CI and
weaken separation of duties.
