"""Deterministic assertions and pluggable RAG metric hooks."""

from __future__ import annotations

import json
import re
from typing import Any, Protocol

from jsonschema import Draft202012Validator

from llmops_evaluator.models import (
    AssertionKind,
    AssertionSpec,
    EvaluationCase,
    MetricResult,
    Observation,
)

_WORD = re.compile(r"[a-z0-9][a-z0-9_-]+")
_STOP_WORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "for",
    "from",
    "in",
    "is",
    "it",
    "of",
    "on",
    "or",
    "that",
    "the",
    "this",
    "to",
    "with",
}


class RAGMetricHook(Protocol):
    """Extension point for Ragas or organization-specific metrics."""

    async def evaluate(
        self,
        case: EvaluationCase,
        observation: Observation,
        *,
        enabled_metrics: set[str],
    ) -> list[MetricResult]:
        """Return normalized metrics for one case."""


class LexicalRAGMetricHook:
    """Offline deterministic proxies that keep RAG gates always available."""

    def __init__(self, *, pass_threshold: float = 0.5) -> None:
        self._pass_threshold = pass_threshold

    async def evaluate(
        self,
        case: EvaluationCase,
        observation: Observation,
        *,
        enabled_metrics: set[str],
    ) -> list[MetricResult]:
        metrics: list[MetricResult] = []
        context = " ".join(observation.contexts)
        context_terms = _tokens(context)

        if "context_recall" in enabled_metrics:
            reference = case.reference_answer
            if reference is None and case.expected_output is not None:
                reference = _as_text(case.expected_output)
            reference_terms = _tokens(reference or "")
            score = _coverage(reference_terms, context_terms)
            metrics.append(
                MetricResult(
                    name="rag.context_recall",
                    score=score,
                    passed=score >= self._pass_threshold,
                    details={
                        "implementation": "deterministic_lexical",
                        "threshold": self._pass_threshold,
                    },
                )
            )

        if "groundedness" in enabled_metrics:
            answer_terms = _tokens(_as_text(observation.output)) - _STOP_WORDS
            score = _coverage(answer_terms, context_terms)
            metrics.append(
                MetricResult(
                    name="rag.groundedness",
                    score=score,
                    passed=score >= self._pass_threshold,
                    details={
                        "implementation": "deterministic_lexical",
                        "threshold": self._pass_threshold,
                    },
                )
            )
        return metrics


def evaluate_assertions(
    case: EvaluationCase,
    observation: Observation,
    *,
    rag_metrics: list[MetricResult] | None = None,
) -> list[MetricResult]:
    """Evaluate every assertion in declaration order."""

    assertions = case.assertions
    if not assertions and case.expected_output is not None:
        assertions = [AssertionSpec(type=AssertionKind.EXACT_MATCH)]
    available = {metric.name: metric.score for metric in rag_metrics or []}
    return [
        _evaluate_assertion(assertion, case, observation, available) for assertion in assertions
    ]


def _evaluate_assertion(
    assertion: AssertionSpec,
    case: EvaluationCase,
    observation: Observation,
    rag_scores: dict[str, float],
) -> MetricResult:
    actual = _resolve_path(observation.output, assertion.path)
    expected = assertion.value if assertion.value is not None else case.expected_output
    name = f"assertion.{assertion.type.value}"

    if assertion.type is AssertionKind.EXACT_MATCH:
        passed = _normalize(actual, assertion.case_sensitive) == _normalize(
            expected, assertion.case_sensitive
        )
        return _binary(name, passed, expected=expected, actual=actual)

    if assertion.type in {AssertionKind.CONTAINS, AssertionKind.NOT_CONTAINS}:
        actual_text = _as_text(actual)
        expected_text = _as_text(expected)
        if not assertion.case_sensitive:
            actual_text, expected_text = actual_text.lower(), expected_text.lower()
        contains = expected_text in actual_text
        passed = contains if assertion.type is AssertionKind.CONTAINS else not contains
        return _binary(name, passed, expected=expected_text)

    if assertion.type is AssertionKind.REGEX:
        try:
            flags = 0 if assertion.case_sensitive else re.IGNORECASE
            passed = re.search(str(expected), _as_text(actual), flags=flags) is not None
            return _binary(name, passed, pattern=str(expected))
        except re.error as exc:
            return _binary(name, False, error=f"invalid regex: {exc}")

    if assertion.type is AssertionKind.JSON_SCHEMA:
        if not isinstance(expected, dict):
            return _binary(name, False, error="schema must be an object")
        candidate = actual
        if isinstance(candidate, str):
            try:
                candidate = json.loads(candidate)
            except json.JSONDecodeError as exc:
                return _binary(name, False, error=f"output is not JSON: {exc.msg}")
        errors = sorted(
            Draft202012Validator(expected).iter_errors(candidate),
            key=lambda error: list(error.absolute_path),
        )
        return _binary(
            name,
            not errors,
            errors=[error.message for error in errors[:10]],
        )

    if assertion.type is AssertionKind.MAX_LATENCY_MS:
        threshold = float(expected)
        passed = observation.latency_ms <= threshold
        score = 1.0 if passed else max(threshold / max(observation.latency_ms, 1e-9), 0.0)
        return MetricResult(
            name=name,
            score=min(score, 1.0),
            passed=passed,
            details={"actual_ms": observation.latency_ms, "maximum_ms": threshold},
        )

    if assertion.type is AssertionKind.MAX_COST_USD:
        threshold = float(expected)
        passed = observation.cost_usd <= threshold
        score = 1.0 if passed else max(threshold / max(observation.cost_usd, 1e-12), 0.0)
        return MetricResult(
            name=name,
            score=min(score, 1.0),
            passed=passed,
            details={"actual_usd": observation.cost_usd, "maximum_usd": threshold},
        )

    if assertion.type is AssertionKind.MIN_RAG_SCORE:
        metric_name = assertion.metric or ""
        normalized_name = metric_name if metric_name.startswith("rag.") else f"rag.{metric_name}"
        actual_score = rag_scores.get(normalized_name)
        threshold = float(expected)
        passed = actual_score is not None and actual_score >= threshold
        return MetricResult(
            name=f"{name}.{metric_name or 'missing'}",
            score=actual_score or 0.0,
            passed=passed,
            details={"metric": normalized_name, "minimum": threshold},
        )


def _resolve_path(value: Any, path: str | None) -> Any:
    if not path:
        return value
    current = value
    for segment in path.split("."):
        if isinstance(current, dict):
            current = current.get(segment)
        elif isinstance(current, list) and segment.isdigit():
            index = int(segment)
            current = current[index] if index < len(current) else None
        else:
            return None
    return current


def _normalize(value: Any, case_sensitive: bool) -> Any:
    if isinstance(value, str):
        normalized = " ".join(value.split())
        return normalized if case_sensitive else normalized.casefold()
    return value


def _as_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def _tokens(value: str) -> set[str]:
    return set(_WORD.findall(value.casefold()))


def _coverage(expected: set[str], actual: set[str]) -> float:
    if not expected:
        return 1.0
    return len(expected & actual) / len(expected)


def _binary(name: str, passed: bool, **details: Any) -> MetricResult:
    return MetricResult(name=name, score=1.0 if passed else 0.0, passed=passed, details=details)
