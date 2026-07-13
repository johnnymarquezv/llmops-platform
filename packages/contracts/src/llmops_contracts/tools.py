"""MCP tool registration and audit contracts."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field


class ToolDescriptor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(pattern=r"^[a-z][a-z0-9._-]{1,119}$")
    description: str
    server_url: str
    schema_digest: str
    permissions: set[str] = Field(default_factory=set)
    approval_required: bool = False
    enabled: bool = True
    timeout_seconds: float = Field(default=10, gt=0, le=120)


class ToolCallAudit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID = Field(default_factory=uuid4)
    trace_id: str
    tool: str
    principal: str
    arguments_redacted: dict[str, Any]
    approval_id: str | None = None
    idempotency_key: str
    outcome: str
    started_at: datetime
    completed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
