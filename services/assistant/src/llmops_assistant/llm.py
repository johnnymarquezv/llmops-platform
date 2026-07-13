"""LiteLLM model gateway adapter."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Protocol

from llmops_assistant.models import ModelDecision, TokenUsage


@dataclass(frozen=True, slots=True)
class CompletionResult:
    """Normalized structured model completion."""

    decision: ModelDecision
    usage: TokenUsage
    response_id: str | None = None


class ModelClient(Protocol):
    """Model interface consumed by the graph and easily replaced in tests."""

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        model: str,
    ) -> CompletionResult:
        """Return one validated graph decision."""


class LiteLLMClient:
    """OpenAI client configured against LiteLLM's compatible endpoint."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        timeout_seconds: float,
        temperature: float,
        max_output_tokens: int,
        client: Any | None = None,
    ) -> None:
        if client is None:
            from openai import AsyncOpenAI

            client = AsyncOpenAI(base_url=base_url, api_key=api_key, timeout=timeout_seconds)
        self._client: Any = client
        self._temperature = temperature
        self._max_output_tokens = max_output_tokens

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        model: str,
    ) -> CompletionResult:
        completions: Any = self._client.chat.completions
        response = await completions.create(
            model=model,
            messages=messages,
            temperature=self._temperature,
            max_tokens=self._max_output_tokens,
            response_format={"type": "json_object"},
        )
        choice = response.choices[0]
        content = self._normalize_content(choice.message.content)
        decision = self._parse_decision(content)
        usage = getattr(response, "usage", None)
        input_tokens = int(
            getattr(usage, "prompt_tokens", None) or getattr(usage, "input_tokens", None) or 0
        )
        output_tokens = int(
            getattr(usage, "completion_tokens", None) or getattr(usage, "output_tokens", None) or 0
        )
        total_tokens = int(getattr(usage, "total_tokens", 0) or input_tokens + output_tokens)
        hidden_params = getattr(response, "_hidden_params", {}) or {}
        raw_cost = hidden_params.get("response_cost") if isinstance(hidden_params, dict) else None
        return CompletionResult(
            decision=decision,
            usage=TokenUsage(
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                total_tokens=total_tokens,
                cost_usd=float(raw_cost) if raw_cost is not None else None,
            ),
            response_id=getattr(response, "id", None),
        )

    @staticmethod
    def _normalize_content(content: Any) -> str:
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts: list[str] = []
            for part in content:
                if isinstance(part, dict):
                    parts.append(str(part.get("text", "")))
                else:
                    parts.append(str(getattr(part, "text", part)))
            return "".join(parts)
        return str(content or "")

    @staticmethod
    def _parse_decision(content: str) -> ModelDecision:
        try:
            payload = json.loads(content)
            return ModelDecision.model_validate(payload)
        except (json.JSONDecodeError, ValueError):
            # Some LiteLLM routes cannot enforce JSON mode. Preserve their
            # useful text while still returning the service's stable schema.
            return ModelDecision(answer=content.strip() or "The model returned an empty response.")
