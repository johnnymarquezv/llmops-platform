"""Celery application and evaluation task."""

from __future__ import annotations

import asyncio
from typing import Any

from celery import Celery

from llmops_evaluator.config import get_settings
from llmops_evaluator.engine import EvaluationEngine
from llmops_evaluator.models import EvaluationRunRequest
from llmops_evaluator.publisher import LangfuseResultPublisher

settings = get_settings()
celery_app = Celery(
    "llmops_evaluator",
    broker=settings.broker_url,
    backend=settings.result_backend,
)
celery_app.conf.update(
    task_default_queue=settings.queue,
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_soft_time_limit=settings.task_soft_time_limit_seconds,
    task_time_limit=settings.task_time_limit_seconds,
    result_extended=True,
)


def _run_evaluation(task: Any, payload: dict[str, Any]) -> dict[str, Any]:
    """Validate and run one serialized evaluation request."""

    request = EvaluationRunRequest.model_validate(payload)
    task.update_state(
        state="STARTED",
        meta={
            "run_id": request.run_id,
            "suite": request.suite.name,
            "total_cases": len(request.suite.cases),
        },
    )
    engine = EvaluationEngine(publisher=LangfuseResultPublisher(enabled=settings.langfuse_enabled))
    result = asyncio.run(engine.evaluate(request))
    return result.model_dump(mode="json")


run_evaluation: Any = celery_app.task(bind=True, name="llmops.evaluation.run")(_run_evaluation)


def main() -> None:
    """Start a worker dedicated to evaluation jobs."""

    celery_app.worker_main(
        [
            "worker",
            "--loglevel=INFO",
            f"--queues={settings.queue}",
            f"--concurrency={settings.concurrency}",
        ]
    )


if __name__ == "__main__":
    main()
