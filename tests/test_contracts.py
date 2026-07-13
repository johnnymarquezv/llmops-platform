from pathlib import Path

import pytest
import yaml
from llmops_contracts.prompt import PromptSpec
from llmops_contracts.release import CompoundRelease
from pydantic import ValidationError


def test_example_release_is_valid_and_fully_resolved() -> None:
    payload = yaml.safe_load(
        Path("release/examples/reference-assistant.yaml").read_text(encoding="utf-8")
    )
    release = CompoundRelease.model_validate(payload)

    assert release.name == "reference-assistant"
    assert release.retrieval is not None
    assert release.application_image.digest.startswith("sha256:")
    assert release.evaluations[0].passed is True


def test_release_rejects_mutable_image_reference() -> None:
    payload = yaml.safe_load(
        Path("release/examples/reference-assistant.yaml").read_text(encoding="utf-8")
    )
    payload["application_image"]["digest"] = "latest"

    with pytest.raises(ValidationError):
        CompoundRelease.model_validate(payload)


def test_chat_prompt_requires_messages() -> None:
    with pytest.raises(ValidationError):
        PromptSpec(
            name="assistant",
            version="1",
            type="chat",
            model_alias="mock-model",
        )
