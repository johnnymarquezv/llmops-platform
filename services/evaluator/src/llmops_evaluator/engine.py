"""Deterministic evaluation execution and baseline regression gates."""

from __future__ import annotations

import math
import time
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any, Protocol

import httpx

from llmops_evaluator.metrics import (
    LexicalRAGMetricHook,
    RAGMetricHook,
    evaluate_assertions,
)
from llmops_evaluator.models import (
    AggregateMetric,
    BaselineSnapshot,
    CaseResult,
    EvaluationCase,
    EvaluationRunRequest,
    EvaluationRunResult,
    MetricResult,
    Observation,
    RegressionResult,
    RunSummary,
    TargetConfig,
)
from llmops_evaluator.publisher import NullResultPublisher, ResultPublisher


class TargetRunner(Protocol):
    """Boundary between the engine and a model/application target."""

    async def run(self, case: EvaluationCase) -> Observation:
        """Invoke the target once and capture evidence."""


class HTTPAssistantRunner:
    """Invoke an assistant-compatible HTTP endpoint."""

    def __init__(self, config: TargetConfig) -> None:
        self._config = config

    async def run(self, case: EvaluationCase) -> Observation:
        started = time.perf_counter()
        async with httpx.AsyncClient(
            timeout=self._config.timeout_seconds,
            headers=self._config.headers,
        ) as client:
            response = await client.post(self._config.endpoint, json=case.input_payload)
            response.raise_for_status()
        latency_ms = (time.perf_counter() - started) * 1000
        payload = response.json()
        output = _resolve_path(payload, self._config.response_field)
        contexts = _extract_contexts(_resolve_path(payload, self._config.contexts_field))
        usage = payload.get("usage", {}) if isinstance(payload, dict) else {}
        version = payload.get("version", {}) if isinstance(payload, dict) else {}
        return Observation(
            case_id=case.case_id,
            output=output,
            raw_response=payload if isinstance(payload, (dict, list)) else None,
            latency_ms=latency_ms,
            cost_usd=float(usage.get("cost_usd") or 0.0),
            input_tokens=int(usage.get("input_tokens") or 0),
            output_tokens=int(usage.get("output_tokens") or 0),
            contexts=contexts,
            trace_id=str(version.get("trace_id")) if version.get("trace_id") else None,
        )


class EvaluationEngine:
    """Evaluate cases in stable order and enforce release regressions."""

    def __init__(
        self,
        *,
        runner: TargetRunner | None = None,
        rag_hooks: list[RAGMetricHook] | None = None,
        publisher: ResultPublisher | None = None,
    ) -> None:
        self._runner = runner
        self._rag_hooks = rag_hooks if rag_hooks is not None else [LexicalRAGMetricHook()]
        self._publisher = publisher or NullResultPublisher()

    async def evaluate(self, request: EvaluationRunRequest) -> EvaluationRunResult:
        """Run a complete evaluation without nondeterministic model judges."""

        started_at = datetime.now(UTC)
        runner = self._runner or HTTPAssistantRunner(request.target)
        case_results: list[CaseResult] = []
        for case in request.suite.cases:
            try:
                observation = await runner.run(case)
                rag_metrics: list[MetricResult] = []
                for hook in self._rag_hooks:
                    rag_metrics.extend(
                        await hook.evaluate(
                            case,
                            observation,
                            enabled_metrics=set(request.rag_metrics),
                        )
                    )
                assertion_metrics = evaluate_assertions(
                    case,
                    observation,
                    rag_metrics=rag_metrics,
                )
                metrics = [*assertion_metrics, *rag_metrics]
                if not metrics:
                    metrics = [
                        MetricResult(
                            name="execution.success",
                            score=1.0,
                            passed=True,
                        )
                    ]
            except Exception as exc:
                observation = Observation(
                    case_id=case.case_id,
                    latency_ms=0.0,
                    error=str(exc),
                )
                metrics = [
                    MetricResult(
                        name="execution.error",
                        score=0.0,
                        passed=False,
                        details={"error": str(exc)},
                    )
                ]
            case_results.append(
                CaseResult(
                    case_id=case.case_id,
                    passed=all(metric.passed for metric in metrics),
                    observation=observation,
                    metrics=metrics,
                )
            )

        aggregates = _aggregate_metrics(case_results)
        summary = _summarize(case_results)
        regressions = _compare_baseline(aggregates, summary, request.baseline)
        status = (
            "passed"
            if all(case.passed for case in case_results)
            and all(regression.passed for regression in regressions)
            else "failed"
        )
        result = EvaluationRunResult(
            run_id=request.run_id,
            suite_name=request.suite.name,
            suite_version=request.suite.version,
            status=status,
            started_at=started_at,
            finished_at=datetime.now(UTC),
            summary=summary,
            cases=case_results,
            metrics=aggregates,
            regressions=regressions,
            metadata=request.metadata,
        )
        if request.publish_to_langfuse:
            await self._publisher.publish(result)
        return result


def _resolve_path(value: Any, path: str | None) -> Any:
    if path is None:
        return value
    current = value
    for part in path.split("."):
        if isinstance(current, dict):
            current = current.get(part)
        elif isinstance(current, list) and part.isdigit():
            index = int(part)
            current = current[index] if index < len(current) else None
        else:
            return None
    return current


def _extract_contexts(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    contexts: list[str] = []
    for item in value:
        if isinstance(item, str):
            contexts.append(item)
        elif isinstance(item, dict):
            text = item.get("snippet") or item.get("text") or item.get("content")
            if text:
                contexts.append(str(text))
    return contexts


def _aggregate_metrics(cases: list[CaseResult]) -> list[AggregateMetric]:
    grouped: dict[str, list[MetricResult]] = defaultdict(list)
    for case in cases:
        for metric in case.metrics:
            grouped[metric.name].append(metric)
    return [
        AggregateMetric(
            name=name,
            score=sum(item.score for item in values) / len(values),
            passed=sum(item.passed for item in values),
            total=len(values),
        )
        for name, values in sorted(grouped.items())
    ]


def _summarize(cases: list[CaseResult]) -> RunSummary:
    latencies = sorted(case.observation.latency_ms for case in cases)
    costs = [case.observation.cost_usd for case in cases]
    count = len(cases)
    p95_index = max(math.ceil(0.95 * count) - 1, 0)
    passed = sum(case.passed for case in cases)
    total_cost = sum(costs)
    return RunSummary(
        total_cases=count,
        passed_cases=passed,
        pass_rate=passed / count,
        average_latency_ms=sum(latencies) / count,
        p95_latency_ms=latencies[p95_index],
        total_cost_usd=total_cost,
        average_cost_usd=total_cost / count,
    )


def _compare_baseline(
    metrics: list[AggregateMetric],
    summary: RunSummary,
    baseline: BaselineSnapshot | None,
) -> list[RegressionResult]:
    if baseline is None:
        return []
    candidate_metrics = {metric.name: metric.score for metric in metrics}
    results = [
        _quality_regression(
            name,
            baseline_score,
            candidate_metrics.get(name, 0.0),
            baseline.max_quality_regression_percent,
        )
        for name, baseline_score in sorted(baseline.metric_scores.items())
    ]
    if baseline.average_latency_ms is not None:
        results.append(
            _increase_regression(
                "average_latency_ms",
                baseline.average_latency_ms,
                summary.average_latency_ms,
                baseline.max_latency_increase_percent,
            )
        )
    if baseline.average_cost_usd is not None:
        results.append(
            _increase_regression(
                "average_cost_usd",
                baseline.average_cost_usd,
                summary.average_cost_usd,
                baseline.max_cost_increase_percent,
            )
        )
    return results


def _quality_regression(
    name: str,
    baseline: float,
    candidate: float,
    threshold: float,
) -> RegressionResult:
    regression = _percent_change(baseline, candidate, lower_is_worse=True)
    return RegressionResult(
        name=name,
        baseline=baseline,
        candidate=candidate,
        change_percent=regression,
        threshold_percent=threshold,
        passed=regression <= threshold,
        direction="higher_is_better",
    )


def _increase_regression(
    name: str,
    baseline: float,
    candidate: float,
    threshold: float,
) -> RegressionResult:
    increase = _percent_change(baseline, candidate, lower_is_worse=False)
    return RegressionResult(
        name=name,
        baseline=baseline,
        candidate=candidate,
        change_percent=increase,
        threshold_percent=threshold,
        passed=increase <= threshold,
        direction="lower_is_better",
    )


def _percent_change(baseline: float, candidate: float, *, lower_is_worse: bool) -> float:
    delta = baseline - candidate if lower_is_worse else candidate - baseline
    if baseline == 0:
        return 0.0 if delta <= 0 else 100.0
    return (delta / abs(baseline)) * 100
