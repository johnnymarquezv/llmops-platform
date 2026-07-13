# Compound release manifest

`schema.json` defines the immutable unit promoted between environments. A release resolves
every mutable alias to an exact version or digest and links the evaluation evidence used by
the approval decision.

Generate and validate the schema:

```sh
uv run --package llmops-contracts python release/generate_schema.py
uv run llmops release validate --offline release/examples/reference-assistant.yaml
```

Omit `--offline` to run the same local schema validation and then ask a reachable control plane to
apply its release policy.

Publish the canonical manifest as an OCI artifact and sign it with Cosign. MLflow stores the
same digest as a run tag; the GitOps overlay references the signed digest rather than a mutable
tag.
