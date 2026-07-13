"""Langfuse-backed prompt resolution with a local fail-safe."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Any, Protocol

DEFAULT_SYSTEM_PROMPT = """\
You are the LLMOps platform assistant. Give concise, grounded answers.

Use supplied knowledge context when it is relevant. Never invent a source.
You may request at most one tool per turn and may only use a listed tool.
Ticket creation is a side effect and always requires an approval token.

Return one JSON object with exactly this conceptual shape:
{
  "answer": "final response or null while requesting a tool",
  "tool": {"name": "knowledge.search", "arguments": {"query": "..."}} | null,
  "cited_document_ids": ["document-id"],
  "finish_reason": "stop" | "tool_call" | "refusal"
}
Do not wrap the object in Markdown.
"""


@dataclass(frozen=True, slots=True)
class PromptSnapshot:
    """Resolved prompt content and immutable provenance."""

    name: str
    version: str
    content: str
    source: str


class PromptProvider(Protocol):
    """Boundary used by the workflow to resolve a versioned prompt."""

    async def get(self) -> PromptSnapshot:
        """Return the active prompt, falling back locally when unavailable."""


class StaticPromptProvider:
    """Deterministic provider useful for local operation and tests."""

    def __init__(
        self,
        content: str = DEFAULT_SYSTEM_PROMPT,
        *,
        name: str = "assistant-system",
        version: str = "fallback-v1",
    ) -> None:
        self._snapshot = PromptSnapshot(
            name=name,
            version=version,
            content=content,
            source="local",
        )

    async def get(self) -> PromptSnapshot:
        return self._snapshot


class LangfusePromptProvider:
    """Fetch a labelled prompt from Langfuse and cache a safe fallback.

    All Langfuse interaction is isolated here so a telemetry outage cannot
    make the assistant unavailable.
    """

    def __init__(
        self,
        *,
        name: str,
        label: str,
        fallback: str = DEFAULT_SYSTEM_PROMPT,
        cache_ttl_seconds: int = 60,
        enabled: bool = True,
        client: Any | None = None,
    ) -> None:
        self._name = name
        self._label = label
        self._fallback = PromptSnapshot(name, "fallback-v1", fallback, "local")
        self._cache_ttl_seconds = cache_ttl_seconds
        self._client = client if client is not None else self._create_client(enabled)
        self._cached: PromptSnapshot | None = None
        self._cached_at = 0.0
        self._lock = asyncio.Lock()

    @staticmethod
    def _create_client(enabled: bool) -> Any | None:
        if not enabled:
            return None
        try:
            from langfuse import Langfuse

            return Langfuse()
        except Exception:
            return None

    async def get(self) -> PromptSnapshot:
        now = time.monotonic()
        if self._cached is not None and now - self._cached_at <= self._cache_ttl_seconds:
            return self._cached

        async with self._lock:
            now = time.monotonic()
            if self._cached is not None and now - self._cached_at <= self._cache_ttl_seconds:
                return self._cached
            if self._client is None:
                return self._fallback
            try:
                snapshot = await asyncio.to_thread(self._fetch)
            except Exception:
                return self._cached or self._fallback
            self._cached = snapshot
            self._cached_at = now
            return snapshot

    def _fetch(self) -> PromptSnapshot:
        client = self._client
        if client is None:
            raise RuntimeError("Langfuse prompt client is not configured")
        prompt = client.get_prompt(self._name, label=self._label)
        raw_content = getattr(prompt, "prompt", None)
        if isinstance(raw_content, str):
            content = raw_content
        elif isinstance(raw_content, list):
            parts: list[str] = []
            for message in raw_content:
                if isinstance(message, dict):
                    role = str(message.get("role", "system"))
                    body = str(message.get("content", ""))
                    parts.append(f"{role}: {body}")
            content = "\n".join(parts)
        else:
            compile_prompt = getattr(prompt, "compile", None)
            content = str(compile_prompt()) if callable(compile_prompt) else ""
        if not content.strip():
            raise ValueError("Langfuse returned an empty prompt")
        version = str(getattr(prompt, "version", self._label))
        return PromptSnapshot(self._name, version, content, "langfuse")
