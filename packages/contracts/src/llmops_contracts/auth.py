"""Authentication and authorization contracts."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class APIKeyScope(StrEnum):
    """Scopes accepted by the control plane."""

    ADMIN = "admin"
    KEYS_WRITE = "keys:write"
    MODELS_READ = "models:read"
    PROMPTS_READ = "prompts:read"
    PROMPTS_WRITE = "prompts:write"
    EVALUATIONS_READ = "evaluations:read"
    EVALUATIONS_RUN = "evaluations:run"
    FEEDBACK_WRITE = "feedback:write"
    RELEASES_READ = "releases:read"
    RELEASES_WRITE = "releases:write"
    TOOLS_INVOKE = "tools:invoke"


class APIKeyCreate(BaseModel):
    """Request for a new scoped control-plane key."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    scopes: set[APIKeyScope] = Field(min_length=1)
    expires_at: datetime | None = None
    model_allowlist: list[str] = Field(default_factory=list)
    max_budget_usd: float | None = Field(default=None, gt=0)
    rpm_limit: int | None = Field(default=None, gt=0)


class APIKeyCreated(BaseModel):
    """One-time key issuance response."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    name: str
    key: str
    key_prefix: str
    scopes: set[APIKeyScope]
    created_at: datetime
    expires_at: datetime | None = None
    inference_key: str | None = None


class Principal(BaseModel):
    """Authenticated request principal."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    key_id: UUID
    organization_id: UUID
    name: str
    scopes: frozenset[APIKeyScope]

    def can(self, scope: APIKeyScope) -> bool:
        return APIKeyScope.ADMIN in self.scopes or scope in self.scopes
