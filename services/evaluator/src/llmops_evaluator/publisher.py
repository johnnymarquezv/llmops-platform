"""Failure-isolated Langfuse evaluation result publication."""

from __future__ import annotations

import asyncio
from typing import Any, Protocol

from llmops_evaluator.models import EvaluationRunResult


class ResultPublisher(Protocol):
    """Boundary for external evaluation evidence sinks."""

    async def publish(self, result: EvaluationRunResult) -> None:
        """Publish a complete result without modifying it."""


class NullResultPublisher:
    """No-op publisher for offline and deterministic test runs."""

    async def publish(self, result: EvaluationRunResult) -> None:
        del result


class LangfuseResultPublisher:
    """Attach deterministic scores to the assistant's Langfuse traces."""

    def __init__(self, *, enabled: bool = True, client: Any | None = None) -> None:
        self._client = client if client is not None else self._create_client(enabled)

    @staticmethod
    def _create_client(enabled: bool) -> Any | None:
        if not enabled:
            return None
        try:
            from langfuse import Langfuse

            return Langfuse()
        except Exception:
            return None

    async def publish(self, result: EvaluationRunResult) -> None:
        if self._client is None:
            return
        try:
            await asyncio.to_thread(self._publish_sync, result)
        except Exception:
            # Evaluation evidence remains in the Celery result backend; an
            # observability outage must not change a release gate's outcome.
            return

    def _publish_sync(self, result: EvaluationRunResult) -> None:
        for case in result.cases:
            trace_id = case.observation.trace_id
            if not trace_id:
                continue
            for metric in case.metrics:
                self._score(
                    trace_id=trace_id,
                    name=f"eval.{metric.name}",
                    value=metric.score,
                    comment=(
                        f"run={result.run_id}; suite={result.suite_name}@"
                        f"{result.suite_version}; passed={metric.passed}"
                    ),
                )
        flush = getattr(self._client, "flush", None)
        if callable(flush):
            flush()

    def _score(self, *, trace_id: str, name: str, value: float, comment: str) -> None:
        score = getattr(self._client, "score", None)
        if callable(score):
            score(trace_id=trace_id, name=name, value=value, comment=comment)
            return
        create_score = getattr(self._client, "create_score", None)
        if callable(create_score):
            create_score(trace_id=trace_id, name=name, value=value, comment=comment)
