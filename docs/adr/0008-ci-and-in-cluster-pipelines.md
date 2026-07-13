# ADR 0008: GitHub Actions and Argo Workflows

- Status: Accepted
- Date: 2026-07-13

## Context

Source validation and artifact publication belong close to pull requests, while data-heavy or
private-network pipelines may need Kubernetes resources, internal stores, and longer execution.
Giving hosted CI cluster credentials would couple trust domains and enlarge the blast radius.

## Decision

Use GitHub Actions for source linting, unit tests, bounded Promptfoo suites, manifest rendering,
container scanning, SBOM generation, signing, release publication, and signed promotion intent.
Actions are commit-pinned and receive minimal job permissions.

Use Argo Workflows for approved in-cluster candidate, data, or evaluation pipelines that need
cluster-local services. Argo templates use dedicated service accounts, explicit resources,
short-lived workspaces, TTL cleanup, and scoped registry credentials. Inputs are immutable commits,
digests, and versioned datasets.

Neither system is a business system of record. Durable metadata and evidence go to PostgreSQL,
MLflow, object storage, and the signed release.

## Consequences

- Pull requests receive familiar checks without exposing a cluster.
- Private pipeline traffic and large data stay in the controlled environment.
- Equivalent build steps in both systems must produce and verify compatible digests and evidence.
- Argo controller, service accounts, and registry secrets require cluster operations.
- Promotion remains a pull-based handoff rather than a hosted-CI deployment.

## Alternatives

Using only hosted CI would require private connectivity or cluster credentials. Using only Argo
would make untrusted source validation depend on the cluster and complicate pull-request feedback.
A bespoke orchestrator adds maintenance without improving the trust separation.
