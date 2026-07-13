from pathlib import Path

import yaml
from llmops_contracts.release import CompoundRelease
from llmops_control.routes.releases import canonical_digest


def test_release_digest_is_canonical() -> None:
    payload = yaml.safe_load(
        Path("release/examples/reference-assistant.yaml").read_text(encoding="utf-8")
    )
    release = CompoundRelease.model_validate(payload)
    reordered = CompoundRelease.model_validate(dict(reversed(list(payload.items()))))

    assert canonical_digest(release) == canonical_digest(reordered)
    assert canonical_digest(release).startswith("sha256:")
