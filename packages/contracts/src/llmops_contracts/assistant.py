"""Serving contracts for the reference compound-AI application."""

from enum import StrEnum
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field


class MessageRole(StrEnum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class ChatMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: MessageRole
    content: str = Field(min_length=1, max_length=100_000)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    messages: list[ChatMessage] = Field(min_length=1, max_length=100)
    session_id: str | None = Field(default=None, max_length=200)
    model: str | None = Field(default=None, max_length=200)
    use_retrieval: bool = True
    allowed_tools: set[str] = Field(default_factory=set)
    response_format: Literal["text", "json"] = "text"
    metadata: dict[str, str] = Field(default_factory=dict)


class Citation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    document_id: str
    title: str
    uri: str | None = None
    score: float = Field(ge=0, le=1)
    excerpt: str = Field(max_length=2_000)


class ReleaseMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    release_id: str
    source_commit: str
    model: str
    model_revision: str
    prompt_version: str
    index_version: str | None = None
    policy_version: str


class ChatResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID = Field(default_factory=uuid4)
    trace_id: str
    content: str
    finish_reason: Literal["stop", "length", "tool_limit", "policy", "error"]
    citations: list[Citation] = Field(default_factory=list)
    release: ReleaseMetadata
    usage: dict[str, int] = Field(default_factory=dict)
    cost_usd: float | None = Field(default=None, ge=0)
    tool_results: list[dict[str, Any]] = Field(default_factory=list)
