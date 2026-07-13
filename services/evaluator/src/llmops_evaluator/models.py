"""Typed evaluation suite, observation, and result contracts."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any, Self

from pydantic import AliasChoices, BaseModel, Field, model_validator


class AssertionKind(StrEnum):
    """Supported deterministic assertion implementations."""

    EXACT_MATCH = "exact_match"
    CONTAINS = "contains"
    NOT_CONTAINS = "not_contains"
    REGEX = "regex"
    JSON_SCHEMA = "json_schema"
    MAX_LATENCY_MS = "max_latency_ms"
    MAX_COST_USD = "max_cost_usd"
    MIN_RAG_SCORE = "min_rag_score"


class AssertionSpec(BaseModel):
    """One deterministic acceptance rule."""

    type: AssertionKind
    value: Any = None
    path: str | None = None
    case_sensitive: bool = False
    metric: str | None = None

    @model_validator(mode="after")
    def validate_parameters(self) -> Self:
        numeric = {
            AssertionKind.MAX_LATENCY_MS,
            AssertionKind.MAX_COST_USD,
            AssertionKind.MIN_RAG_SCORE,
        }
        if self.type in numeric and not isinstance(self.value, (int, float)):
            raise ValueError(f"{self.type.value} requires a numeric value")
        if self.type is AssertionKind.JSON_SCHEMA and not isinstance(self.value, dict):
            raise ValueError("json_schema requires a schema object")
        if self.type is AssertionKind.MIN_RAG_SCORE and not self.metric:
            raise ValueError("min_rag_score requires a metric name")
        return self


class EvaluationCase(BaseModel):
    """A single test case sent to an evaluation target."""

    case_id: str = Field(
        validation_alias=AliasChoices("case_id", "id"),
        min_length=1,
        max_length=200,
    )
    input_payload: dict[str, Any] = Field(validation_alias=AliasChoices("input_payload", "input"))
    expected_output: Any = Field(
        default=None,
        validation_alias=AliasChoices("expected_output", "expected"),
    )
    assertions: list[AssertionSpec] = Field(default_factory=list)
    reference_answer: str | None = None
    reference_contexts: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class EvaluationSuite(BaseModel):
    """Versioned collection of deterministic and RAG cases."""

    name: str = Field(min_length=1, max_length=200)
    version: str = Field(min_length=1, max_length=100)
    description: str | None = None
    cases: list[EvaluationCase] = Field(min_length=1)


class TargetConfig(BaseModel):
    """HTTP target invoked for every case."""

    endpoint: str
    headers: dict[str, str] = Field(default_factory=dict)
    timeout_seconds: float = Field(default=60.0, gt=0.0, le=600.0)
    response_field: str | None = "answer"
    contexts_field: str | None = "citations"


class BaselineSnapshot(BaseModel):
    """Metrics from the currently promoted release."""

    metric_scores: dict[str, float] = Field(default_factory=dict)
    average_latency_ms: float | None = Field(default=None, ge=0.0)
    average_cost_usd: float | None = Field(default=None, ge=0.0)
    max_quality_regression_percent: float = Field(default=5.0, ge=0.0)
    max_latency_increase_percent: float = Field(default=10.0, ge=0.0)
    max_cost_increase_percent: float = Field(default=10.0, ge=0.0)


class EvaluationRunRequest(BaseModel):
    """Complete, serializable worker task input."""

    run_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    suite: EvaluationSuite
    target: TargetConfig
    baseline: BaselineSnapshot | None = None
    rag_metrics: list[str] = Field(default_factory=list)
    publish_to_langfuse: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)


class Observation(BaseModel):
    """Raw target output plus operational measurements."""

    case_id: str
    output: Any = None
    raw_response: dict[str, Any] | list[Any] | None = None
    latency_ms: float = Field(ge=0.0)
    cost_usd: float = Field(default=0.0, ge=0.0)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    contexts: list[str] = Field(default_factory=list)
    trace_id: str | None = None
    error: str | None = None


class MetricResult(BaseModel):
    """Normalized metric where 1 is best and pass is explicit."""

    name: str
    score: float = Field(ge=0.0, le=1.0)
    passed: bool
    details: dict[str, Any] = Field(default_factory=dict)


class CaseResult(BaseModel):
    """All evidence produced for one case."""

    case_id: str
    passed: bool
    observation: Observation
    metrics: list[MetricResult]


class AggregateMetric(BaseModel):
    """Suite-level mean and pass counts for one metric."""

    name: str
    score: float = Field(ge=0.0, le=1.0)
    passed: int = Field(ge=0)
    total: int = Field(ge=0)


class RegressionResult(BaseModel):
    """Comparison of candidate evidence to a named baseline value."""

    name: str
    baseline: float
    candidate: float
    change_percent: float
    threshold_percent: float
    passed: bool
    direction: str


class RunSummary(BaseModel):
    """Operational and quality rollup."""

    total_cases: int
    passed_cases: int
    pass_rate: float = Field(ge=0.0, le=1.0)
    average_latency_ms: float = Field(ge=0.0)
    p95_latency_ms: float = Field(ge=0.0)
    total_cost_usd: float = Field(ge=0.0)
    average_cost_usd: float = Field(ge=0.0)


class EvaluationRunResult(BaseModel):
    """Final result persisted by Celery and optionally Langfuse."""

    run_id: str
    suite_name: str
    suite_version: str
    status: str
    started_at: datetime
    finished_at: datetime
    summary: RunSummary
    cases: list[CaseResult]
    metrics: list[AggregateMetric]
    regressions: list[RegressionResult] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
