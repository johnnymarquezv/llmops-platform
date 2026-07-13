"""Public and internal schemas for the assistant workflow."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ConversationMessage(BaseModel):
    """A prior conversational turn supplied by the caller."""

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=50_000)


class AssistantRequest(BaseModel):
    """Input accepted by the compound-AI workflow."""

    query: str = Field(min_length=1, max_length=50_000)
    conversation_id: str | None = None
    history: list[ConversationMessage] = Field(default_factory=list, max_length=100)
    metadata: dict[str, Any] = Field(default_factory=dict)
    use_retrieval: bool = True
    allowed_tools: list[str] = Field(
        default_factory=lambda: ["knowledge.search", "knowledge.get"],
        max_length=20,
    )
    approval_token: str | None = Field(default=None, repr=False)
    max_steps: int | None = Field(default=None, ge=1, le=12)
    model: str | None = None


class Citation(BaseModel):
    """Knowledge source used to ground an answer."""

    document_id: str
    title: str
    snippet: str
    score: float | None = None
    uri: str | None = None


class ToolRequest(BaseModel):
    """A model-requested MCP tool invocation."""

    name: str = Field(pattern=r"^(knowledge|tickets)\.[a-z_]+$")
    arguments: dict[str, Any] = Field(default_factory=dict)


class ModelDecision(BaseModel):
    """Strict shape requested from the model at each graph step."""

    answer: str | None = None
    tool: ToolRequest | None = None
    cited_document_ids: list[str] = Field(default_factory=list)
    finish_reason: Literal["stop", "tool_call", "refusal"] = "stop"


class TokenUsage(BaseModel):
    """Normalized token and estimated-cost accounting."""

    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    cost_usd: float | None = None

    def add(self, other: TokenUsage) -> TokenUsage:
        """Return the sum without mutating either usage record."""

        costs = [cost for cost in (self.cost_usd, other.cost_usd) if cost is not None]
        return TokenUsage(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            total_tokens=self.total_tokens + other.total_tokens,
            cost_usd=sum(costs) if costs else None,
        )


class ToolExecution(BaseModel):
    """Serializable record of a tool boundary crossing."""

    name: str
    ok: bool
    result: Any = None
    error: str | None = None


class VersionMetadata(BaseModel):
    """Versions required to reproduce a response."""

    service: str
    service_version: str
    workflow_version: str = "assistant-graph-v1"
    release_id: str
    source_commit: str
    model: str
    model_revision: str
    prompt_name: str
    prompt_version: str
    index_version: str | None = None
    policy_version: str
    environment: str
    trace_id: str | None = None


class AssistantResponse(BaseModel):
    """Stable, structured response returned by the API."""

    conversation_id: str
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    tool_executions: list[ToolExecution] = Field(default_factory=list)
    finish_reason: Literal["stop", "refusal", "step_limit", "error"]
    steps: int
    usage: TokenUsage = Field(default_factory=TokenUsage)
    version: VersionMetadata


class HealthResponse(BaseModel):
    """Liveness and dependency configuration summary."""

    status: Literal["ok"]
    service: str
    version: str
    model: str
    retrieval_configured: bool
    mcp_configured: bool
