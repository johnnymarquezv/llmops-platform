"""MCP client boundaries used by the assistant graph."""

from __future__ import annotations

import json
from contextlib import AsyncExitStack
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from llmops_assistant.models import ToolExecution, ToolRequest


class MCPClient(Protocol):
    """Transport-independent MCP client contract."""

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        """Invoke one remote tool and return structured content."""


class MCPToolError(RuntimeError):
    """Raised when an MCP tool cannot be invoked safely."""


class StreamableHTTPMCPClient:
    """Short-lived official MCP streamable-HTTP client.

    A session is opened per graph tool call. That deliberately avoids leaking
    server session state between tenants and keeps this boundary easy to fake.
    """

    def __init__(self, url: str, *, timeout_seconds: float = 20.0) -> None:
        self._url = url
        self._timeout_seconds = timeout_seconds

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        from mcp import ClientSession
        from mcp.client.streamable_http import streamable_http_client

        async with AsyncExitStack() as stack:
            http_client = await stack.enter_async_context(
                httpx.AsyncClient(timeout=self._timeout_seconds)
            )
            streams = await stack.enter_async_context(
                streamable_http_client(self._url, http_client=http_client)
            )
            read_stream, write_stream = streams[0], streams[1]
            session = await stack.enter_async_context(ClientSession(read_stream, write_stream))
            await session.initialize()
            result = await session.call_tool(name, arguments=arguments)

        if bool(getattr(result, "isError", False) or getattr(result, "is_error", False)):
            raise MCPToolError(self._content_to_text(getattr(result, "content", [])))
        structured = getattr(result, "structuredContent", None)
        if structured is None:
            structured = getattr(result, "structured_content", None)
        if structured is not None:
            return structured
        return self._decode_content(getattr(result, "content", []))

    @staticmethod
    def _content_to_text(content: Any) -> str:
        if not isinstance(content, list):
            return str(content)
        parts = [str(getattr(block, "text", block)) for block in content]
        return "\n".join(parts)

    @classmethod
    def _decode_content(cls, content: Any) -> Any:
        text = cls._content_to_text(content)
        try:
            return json.loads(text)
        except (TypeError, json.JSONDecodeError):
            return text


@dataclass(frozen=True, slots=True)
class _ToolRoute:
    client: MCPClient
    remote_name: str
    requires_approval: bool = False


class MCPRouter:
    """Allow-listed mapping from model-facing names to MCP servers."""

    def __init__(self, routes: dict[str, _ToolRoute] | None = None) -> None:
        self._routes = routes or {}

    @classmethod
    def from_urls(
        cls,
        *,
        knowledge_url: str | None,
        tickets_url: str | None,
        timeout_seconds: float,
    ) -> MCPRouter:
        routes: dict[str, _ToolRoute] = {}
        if knowledge_url:
            client = StreamableHTTPMCPClient(knowledge_url, timeout_seconds=timeout_seconds)
            routes.update(
                {
                    "knowledge.search": _ToolRoute(client, "search_knowledge"),
                    "knowledge.get": _ToolRoute(client, "get_document"),
                }
            )
        if tickets_url:
            client = StreamableHTTPMCPClient(tickets_url, timeout_seconds=timeout_seconds)
            routes.update(
                {
                    "tickets.preview": _ToolRoute(client, "preview_ticket"),
                    "tickets.create": _ToolRoute(client, "create_ticket", requires_approval=True),
                }
            )
        return cls(routes)

    @property
    def tool_names(self) -> tuple[str, ...]:
        return tuple(sorted(self._routes))

    async def execute(
        self,
        request: ToolRequest,
        *,
        allowed_tools: set[str],
        approval_token: str | None,
    ) -> ToolExecution:
        if request.name not in allowed_tools:
            return ToolExecution(
                name=request.name,
                ok=False,
                error="tool is not allowed for this request",
            )
        route = self._routes.get(request.name)
        if route is None:
            return ToolExecution(name=request.name, ok=False, error="tool is not configured")
        arguments = dict(request.arguments)
        if route.requires_approval:
            if not approval_token:
                return ToolExecution(
                    name=request.name,
                    ok=False,
                    error="an approval token is required",
                )
            arguments["approval_token"] = approval_token
        try:
            result = await route.client.call_tool(route.remote_name, arguments)
        except Exception as exc:
            return ToolExecution(name=request.name, ok=False, error=str(exc))
        return ToolExecution(name=request.name, ok=True, result=result)
