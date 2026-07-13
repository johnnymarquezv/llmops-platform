"""Immutable compound-AI release manifest."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

SHA256_PATTERN = r"^sha256:[a-f0-9]{64}$"
GIT_SHA_PATTERN = r"^[a-f0-9]{40}$"


class ReleaseStage(StrEnum):
    CANDIDATE = "candidate"
    APPROVED = "approved"
    STAGING = "staging"
    CANARY = "canary"
    PRODUCTION = "production"
    RETIRED = "retired"


class DigestRef(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    uri: str
    digest: str = Field(pattern=SHA256_PATTERN)


class ModelRef(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: str
    model: str
    revision: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    artifact: DigestRef | None = None


class PromptRef(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    version: str
    label: str
    content_digest: str = Field(pattern=SHA256_PATTERN)
    output_schema_digest: str = Field(pattern=SHA256_PATTERN)


class RetrievalRef(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    corpus: DigestRef
    parser_version: str
    chunker_version: str
    embedding_model: ModelRef
    reranker_model: ModelRef | None = None
    vector_store: str = "qdrant"
    collection: str
    collection_snapshot: str


class ToolRef(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    server_image: DigestRef
    schema_digest: str = Field(pattern=SHA256_PATTERN)
    permissions: frozenset[str] = Field(default_factory=frozenset)
    approval_required: bool = False


class PolicyRef(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    version: str
    digest: str = Field(pattern=SHA256_PATTERN)


class EvaluationEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    suite: str
    suite_version: str
    dataset: DigestRef
    run_id: str
    artifact: DigestRef
    passed: bool
    metrics: dict[str, float] = Field(default_factory=dict)


class Approval(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    principal: str
    role: str
    timestamp: datetime
    evidence_digest: str = Field(pattern=SHA256_PATTERN)


class CompoundRelease(BaseModel):
    """Fully resolved release unit promoted between environments."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = "llmops.dev/release/v1"
    release_id: UUID = Field(default_factory=uuid4)
    name: str = Field(pattern=r"^[a-z0-9][a-z0-9._-]{1,119}$")
    version: str
    stage: ReleaseStage = ReleaseStage.CANDIDATE
    source_commit: str = Field(pattern=GIT_SHA_PATTERN)
    application_image: DigestRef
    model: ModelRef
    prompt: PromptRef
    retrieval: RetrievalRef | None = None
    tools: list[ToolRef] = Field(default_factory=list)
    policies: list[PolicyRef] = Field(min_length=1)
    evaluations: list[EvaluationEvidence] = Field(min_length=1)
    telemetry_policy: PolicyRef
    data_retention_policy: PolicyRef
    mlflow_run_id: str
    approvals: list[Approval] = Field(default_factory=list)
    rollback_release_id: UUID | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    metadata: dict[str, str] = Field(default_factory=dict)

    @field_validator("created_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("created_at must be timezone-aware")
        return value
