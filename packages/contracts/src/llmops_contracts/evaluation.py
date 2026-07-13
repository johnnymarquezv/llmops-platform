"""Evaluation suite, run, and evidence contracts."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field


class EvaluationStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    PASSED = "passed"
    FAILED = "failed"
    ERROR = "error"
    CANCELLED = "cancelled"


class EvaluationCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$")
    input: dict[str, Any]
    expected: dict[str, Any] = Field(default_factory=dict)
    tags: set[str] = Field(default_factory=set)
    metadata: dict[str, str] = Field(default_factory=dict)


class MetricThreshold(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    minimum: float | None = None
    maximum: float | None = None
    max_regression: float | None = Field(default=None, ge=0)
    required: bool = True


class EvaluationSuite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$")
    version: str
    description: str = ""
    dataset_digest: str
    cases: list[EvaluationCase] = Field(min_length=1)
    metrics: list[MetricThreshold] = Field(min_length=1)
    judge_model: str | None = None


class EvaluationRunCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    suite: EvaluationSuite
    candidate_release_id: str
    baseline_release_id: str | None = None
    model_alias: str
    prompt_label: str = "candidate"
    metadata: dict[str, str] = Field(default_factory=dict)


class MetricResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    value: float
    threshold: float | None = None
    baseline: float | None = None
    passed: bool
    sample_count: int = Field(default=1, ge=0)
    details: dict[str, Any] = Field(default_factory=dict)


class EvaluationRun(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID = Field(default_factory=uuid4)
    status: EvaluationStatus = EvaluationStatus.QUEUED
    candidate_release_id: str
    baseline_release_id: str | None = None
    suite_name: str
    suite_version: str
    model_alias: str
    metrics: list[MetricResult] = Field(default_factory=list)
    evidence_uri: str | None = None
    mlflow_run_id: str | None = None
    langfuse_run_id: str | None = None
    error: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    started_at: datetime | None = None
    completed_at: datetime | None = None
