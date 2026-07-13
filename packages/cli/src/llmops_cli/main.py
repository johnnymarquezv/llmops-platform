"""LLMOps administrative command-line interface."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

import typer
import yaml
from llmops_contracts.prompt import PromptSpec
from llmops_contracts.release import CompoundRelease
from llmops_sdk import LLMOpsClient, LLMOpsError
from pydantic import ValidationError
from rich.console import Console

app = typer.Typer(name="llmops", no_args_is_help=True, help="Operate the LLMOps platform.")
keys_app = typer.Typer(no_args_is_help=True, help="Manage API keys.")
models_app = typer.Typer(no_args_is_help=True, help="Inspect routed models.")
prompt_app = typer.Typer(no_args_is_help=True, help="Sync and promote prompts.")
eval_app = typer.Typer(no_args_is_help=True, help="Run and inspect evaluations.")
release_app = typer.Typer(no_args_is_help=True, help="Validate release manifests.")
app.add_typer(keys_app, name="keys")
app.add_typer(models_app, name="models")
app.add_typer(prompt_app, name="prompt")
app.add_typer(eval_app, name="eval")
app.add_typer(release_app, name="release")

console = Console()
error_console = Console(stderr=True)


class OutputFormat(StrEnum):
    JSON = "json"
    YAML = "yaml"


@dataclass(frozen=True, slots=True)
class CLIConfig:
    api_url: str
    api_key: str | None
    output: OutputFormat


@app.callback()
def configure(
    ctx: typer.Context,
    api_url: str = typer.Option(
        "http://localhost:8080",
        "--api-url",
        envvar="LLMOPS_API_URL",
        help="Control-plane base URL.",
    ),
    api_key: str | None = typer.Option(
        None,
        "--api-key",
        envvar="LLMOPS_API_KEY",
        help="Control-plane API key.",
    ),
    output: OutputFormat = typer.Option(OutputFormat.JSON, "--output", "-o"),
) -> None:
    """Configure connection and output options."""

    ctx.obj = CLIConfig(api_url=api_url, api_key=api_key, output=output)


@app.command()
def health(ctx: typer.Context) -> None:
    """Check control-plane health."""

    _invoke(ctx, lambda client: client.health())


@keys_app.command("list")
def list_keys(ctx: typer.Context) -> None:
    """List API key metadata (never key secrets)."""

    _invoke(ctx, lambda client: client.list_keys())


@keys_app.command("create")
def create_key(
    ctx: typer.Context,
    name: str = typer.Option(..., "--name"),
    scope: list[str] = typer.Option(
        ["models:read"],
        "--scope",
        help="Repeat for multiple scopes.",
    ),
    expires_at: str | None = typer.Option(None, "--expires-at", help="ISO-8601 timestamp."),
    model: list[str] = typer.Option([], "--model", help="Allowed LiteLLM model alias."),
    max_budget_usd: float | None = typer.Option(None, "--max-budget-usd", min=0.01),
    rpm_limit: int | None = typer.Option(None, "--rpm-limit", min=1),
) -> None:
    """Create an API key; the secret is shown once."""

    expiry = _parse_datetime(expires_at) if expires_at else None
    _invoke(
        ctx,
        lambda client: client.create_key(
            name,
            scope,
            expires_at=expiry,
            model_allowlist=model,
            max_budget_usd=max_budget_usd,
            rpm_limit=rpm_limit,
        ),
    )


@keys_app.command("revoke")
def revoke_key(ctx: typer.Context, key_id: str) -> None:
    """Revoke an API key."""

    _invoke(ctx, lambda client: client.revoke_key(key_id))


@models_app.command("list")
def list_models(ctx: typer.Context) -> None:
    """List model aliases and routing metadata."""

    _invoke(ctx, lambda client: client.list_models())


@prompt_app.command("sync")
def sync_prompt(
    ctx: typer.Context,
    path: Path = typer.Argument(..., exists=True, dir_okay=False, readable=True),
    name: str | None = typer.Option(None, "--name"),
    label: list[str] = typer.Option([], "--label"),
    version: str | None = typer.Option(None, "--version"),
    model: str = typer.Option("assistant-default", "--model"),
) -> None:
    """Sync a reviewed prompt manifest and its source as a new version."""

    prompt = _load_prompt_spec(
        path,
        name=name,
        labels=label,
        version=version,
        model=model,
    )
    _invoke(
        ctx,
        lambda client: client.sync_prompt(prompt.model_dump(mode="json", exclude_none=True)),
    )


@prompt_app.command("promote")
def promote_prompt(
    ctx: typer.Context,
    name: str,
    version: int = typer.Option(..., "--version", min=1),
    label: str = typer.Option("production", "--label"),
) -> None:
    """Promote one prompt version to an environment."""

    _invoke(
        ctx,
        lambda client: client.promote_prompt(
            name,
            version,
            label=label,
        ),
    )


@eval_app.command("run")
def run_eval(
    ctx: typer.Context,
    suite_path: Path = typer.Argument(..., exists=True, dir_okay=False, readable=True),
    target: str = typer.Option(..., "--target", help="Assistant response endpoint."),
    baseline_path: Path | None = typer.Option(
        None,
        "--baseline",
        exists=True,
        dir_okay=False,
        readable=True,
    ),
    rag_metric: list[str] = typer.Option([], "--rag-metric"),
) -> None:
    """Submit a deterministic evaluation suite."""

    suite_document = _load_mapping(suite_path)
    suite = suite_document.get("suite", suite_document)
    if not isinstance(suite, dict):
        raise typer.BadParameter("suite document must be an object")
    baseline = _load_mapping(baseline_path) if baseline_path else None
    _invoke(
        ctx,
        lambda client: client.run_evaluation(
            suite,
            {"endpoint": target},
            baseline=baseline,
            rag_metrics=rag_metric,
            metadata={"source_path": str(suite_path)},
        ),
    )


@eval_app.command("status")
def eval_status(ctx: typer.Context, run_id: str) -> None:
    """Fetch evaluation task status and evidence."""

    _invoke(ctx, lambda client: client.evaluation_status(run_id))


@app.command()
def feedback(
    ctx: typer.Context,
    trace_id: str = typer.Option(..., "--trace-id"),
    score: float = typer.Option(..., min=0.0, max=1.0),
    name: str = typer.Option("user-feedback", "--name"),
    comment: str | None = typer.Option(None, "--comment"),
) -> None:
    """Attach human feedback to an assistant trace."""

    _invoke(
        ctx,
        lambda client: client.submit_feedback(
            trace_id,
            score,
            name=name,
            comment=comment,
        ),
    )


@release_app.command("validate")
def validate_release(
    ctx: typer.Context,
    manifest_path: Path = typer.Argument(..., exists=True, dir_okay=False, readable=True),
    offline: bool = typer.Option(
        False,
        "--offline",
        help="Validate locally without contacting the control plane.",
    ),
) -> None:
    """Validate model, prompt, policy, and evaluation release evidence."""

    manifest = _load_mapping(manifest_path)
    try:
        validated = CompoundRelease.model_validate(manifest)
    except ValidationError as exc:
        error_console.print(f"[red]Invalid release:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    if offline:
        canonical = json.dumps(
            validated.model_dump(mode="json"),
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
        _render(
            {
                "valid": True,
                "release_id": str(validated.release_id),
                "name": validated.name,
                "version": validated.version,
                "digest": f"sha256:{hashlib.sha256(canonical).hexdigest()}",
            },
            _config(ctx).output,
        )
        return
    _invoke(
        ctx,
        lambda client: client.validate_release(validated.model_dump(mode="json")),
    )


@release_app.command("register")
def register_release(
    ctx: typer.Context,
    manifest_path: Path = typer.Argument(..., exists=True, dir_okay=False, readable=True),
) -> None:
    """Register a validated compound release in MLflow and the control plane."""

    try:
        release = CompoundRelease.model_validate(_load_mapping(manifest_path))
    except ValidationError as exc:
        raise typer.BadParameter(f"invalid release manifest: {exc}") from exc
    _invoke(
        ctx,
        lambda client: client.register_release(release.model_dump(mode="json")),
    )


@release_app.command("promote")
def promote_release(
    ctx: typer.Context,
    release_id: str,
    target: str = typer.Option(..., "--target"),
    reason: str = typer.Option(..., "--reason"),
) -> None:
    """Request the Argo GitOps promotion workflow for a release."""

    _invoke(
        ctx,
        lambda client: client.promote_release(release_id, target=target, reason=reason),
    )


def _invoke(
    ctx: typer.Context,
    operation: Callable[[LLMOpsClient], dict[str, Any]],
) -> None:
    config = _config(ctx)
    try:
        with LLMOpsClient(config.api_url, api_key=config.api_key) as client:
            result = operation(client)
    except (LLMOpsError, ValueError) as exc:
        error_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    _render(result, config.output)


def _config(ctx: typer.Context) -> CLIConfig:
    if not isinstance(ctx.obj, CLIConfig):
        raise RuntimeError("CLI context was not configured")
    return ctx.obj


def _render(value: Any, output: OutputFormat) -> None:
    if output is OutputFormat.YAML:
        console.print(yaml.safe_dump(value, sort_keys=False).rstrip())
    else:
        console.print_json(json.dumps(value, default=str))


def _load_mapping(path: Path) -> dict[str, Any]:
    try:
        value = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise typer.BadParameter(f"could not load {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise typer.BadParameter(f"{path} must contain an object")
    return value


def _load_prompt_spec(
    manifest_path: Path,
    *,
    name: str | None,
    labels: list[str],
    version: str | None,
    model: str,
) -> PromptSpec:
    manifest = _load_mapping(manifest_path)
    metadata = manifest.get("metadata", {})
    specification = manifest.get("spec", {})
    if not isinstance(metadata, dict) or not isinstance(specification, dict):
        raise typer.BadParameter("prompt manifest requires metadata and spec objects")
    source = specification.get("source")
    if not isinstance(source, str):
        raise typer.BadParameter("prompt manifest spec.source must be a file path")
    source_path = manifest_path.parent / source
    try:
        content = source_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise typer.BadParameter(f"could not read prompt source {source_path}: {exc}") from exc
    prompt_type = str(specification.get("type", "text"))
    configured_labels = specification.get("labels", {})
    resolved_labels = labels or (
        list(configured_labels) if isinstance(configured_labels, dict) else ["development"]
    )
    prompt_name = name or str(metadata.get("name") or manifest_path.stem)
    prompt_version = version or hashlib.sha256(content.encode()).hexdigest()[:12]
    parameters: dict[str, Any] = {}
    if response_format := specification.get("responseFormat"):
        parameters["response_format"] = response_format
    if prompt_type == "chat":
        messages = yaml.safe_load(content)
        if not isinstance(messages, list):
            raise typer.BadParameter("chat prompt source must contain a YAML message list")
        return PromptSpec.model_validate(
            {
                "name": prompt_name,
                "version": prompt_version,
                "type": "chat",
                "labels": resolved_labels,
                "messages": messages,
                "variables": specification.get("requiredVariables", []),
                "model_alias": model,
                "model_parameters": parameters,
                "fallback": content,
            }
        )
    return PromptSpec(
        name=prompt_name,
        version=prompt_version,
        type="text",
        labels=resolved_labels,
        template=content,
        variables=specification.get("requiredVariables", []),
        model_alias=model,
        model_parameters=parameters,
        fallback=content,
    )


def _parse_datetime(value: str) -> datetime:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise typer.BadParameter("--expires-at must be ISO-8601") from exc


if __name__ == "__main__":
    app()
