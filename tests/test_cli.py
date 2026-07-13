from pathlib import Path

from llmops_cli.main import _load_prompt_spec, app
from typer.testing import CliRunner


def test_prompt_manifest_resolves_source_and_content_hash() -> None:
    manifest = Path("prompts/assistant/manifest.yaml")

    prompt = _load_prompt_spec(
        manifest,
        name=None,
        labels=["candidate"],
        version=None,
        model="assistant-default",
    )

    assert prompt.name == "assistant-system"
    assert prompt.type == "text"
    assert prompt.labels == ["candidate"]
    assert prompt.template is not None
    assert "request-bound" in prompt.template
    assert len(prompt.version) == 12


def test_release_validate_supports_offline_mode() -> None:
    result = CliRunner().invoke(
        app,
        [
            "release",
            "validate",
            "release/examples/reference-assistant.yaml",
            "--offline",
        ],
    )

    assert result.exit_code == 0, result.output
    assert '"valid": true' in result.output
    assert '"digest": "sha256:' in result.output
