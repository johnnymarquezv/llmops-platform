"""Failure-isolated Langfuse tracing boundary."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass
from typing import Any, Protocol

from llmops_assistant.models import AssistantRequest, AssistantResponse


@dataclass(slots=True)
class TraceHandle:
    """Opaque trace handle passed through a workflow invocation."""

    trace_id: str
    raw: Any | None = None


class TraceSink(Protocol):
    """Tracing interface that cannot affect workflow semantics."""

    async def start(self, request: AssistantRequest) -> TraceHandle:
        """Start one assistant trace."""

    async def finish(
        self,
        handle: TraceHandle,
        response: AssistantResponse | None,
        error: Exception | None,
    ) -> None:
        """Finish a trace and record either output or error."""


class NullTraceSink:
    """Local trace sink that still supplies a correlation identifier."""

    async def start(self, request: AssistantRequest) -> TraceHandle:
        del request
        return TraceHandle(trace_id=str(uuid.uuid4()))

    async def finish(
        self,
        handle: TraceHandle,
        response: AssistantResponse | None,
        error: Exception | None,
    ) -> None:
        del handle, response, error


class LangfuseTraceSink:
    """Compatibility adapter for Langfuse v2/v3 tracing APIs."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        client: Any | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self._client = client if client is not None else self._create_client(enabled)
        self._fallback = NullTraceSink()
        self._metadata = metadata or {}

    @staticmethod
    def _create_client(enabled: bool) -> Any | None:
        if not enabled:
            return None
        try:
            from langfuse import Langfuse

            return Langfuse()
        except Exception:
            return None

    async def start(self, request: AssistantRequest) -> TraceHandle:
        if self._client is None:
            return await self._fallback.start(request)
        try:
            return await asyncio.to_thread(self._start_sync, request)
        except Exception:
            return await self._fallback.start(request)

    def _start_sync(self, request: AssistantRequest) -> TraceHandle:
        client = self._client
        if client is None:
            raise RuntimeError("Langfuse trace client is not configured")
        payload = request.model_dump(exclude={"approval_token"})
        metadata = {**self._metadata, **request.metadata}
        trace_method = getattr(client, "trace", None)
        if callable(trace_method):
            raw = trace_method(
                name="assistant.response",
                input=payload,
                metadata=metadata,
                session_id=request.conversation_id,
            )
        else:
            raw = client.start_observation(
                name="assistant.response",
                as_type="span",
                input=payload,
                metadata=metadata,
            )
        trace_id = str(getattr(raw, "id", None) or getattr(raw, "trace_id", None) or uuid.uuid4())
        return TraceHandle(trace_id=trace_id, raw=raw)

    async def finish(
        self,
        handle: TraceHandle,
        response: AssistantResponse | None,
        error: Exception | None,
    ) -> None:
        if self._client is None or handle.raw is None:
            return
        try:
            await asyncio.to_thread(self._finish_sync, handle, response, error)
        except Exception:
            return

    def _finish_sync(
        self,
        handle: TraceHandle,
        response: AssistantResponse | None,
        error: Exception | None,
    ) -> None:
        output = response.model_dump(mode="json") if response is not None else None
        update = getattr(handle.raw, "update", None)
        if callable(update):
            update(
                output=output,
                level="ERROR" if error else "DEFAULT",
                status_message=str(error) if error else None,
            )
        end = getattr(handle.raw, "end", None)
        if callable(end):
            end()
        flush = getattr(self._client, "flush", None)
        if callable(flush):
            flush()
