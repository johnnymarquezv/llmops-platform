"""Durable evaluation submission backed by Celery and Redis."""

import asyncio
from datetime import datetime
from typing import Any, Literal, cast
from uuid import UUID, uuid4

from celery import Celery
from fastapi import APIRouter, Depends, HTTPException, Request, status
from llmops_contracts.auth import APIKeyScope, Principal
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from llmops_control.audit import record_audit_event
from llmops_control.auth import require_scope
from llmops_control.config import Settings, get_settings
from llmops_control.db import get_session
from llmops_control.models import EvaluationRunRecord

router = APIRouter(prefix="/v1/evaluations", tags=["evaluations"])


class EvaluationSubmission(BaseModel):
    """Worker-compatible evaluation payload with release provenance."""

    model_config = ConfigDict(extra="forbid")

    suite: dict[str, Any]
    target: dict[str, Any]
    baseline: dict[str, Any] | None = None
    rag_metrics: list[str] = Field(default_factory=list)
    publish_to_langfuse: bool = True
    candidate_release_id: str = "unregistered"
    baseline_release_id: str | None = None
    model_alias: str = "assistant-default"
    metadata: dict[str, Any] = Field(default_factory=dict)


class EvaluationRunStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: UUID
    status: Literal["queued", "running", "passed", "failed", "error", "cancelled"]
    task_state: str
    suite_name: str
    suite_version: str
    candidate_release_id: str
    result: dict[str, Any] | None = None
    error: str | None = None
    created_at: datetime
    updated_at: datetime


def _celery(settings: Settings) -> Celery:
    return Celery(
        "llmops_control_dispatch",
        broker=settings.evaluator_broker_url,
        backend=settings.evaluator_result_backend,
    )


def _status_from_record(
    record: EvaluationRunRecord,
    *,
    task_state: str | None = None,
    task_result: Any = None,
) -> EvaluationRunStatus:
    state = (task_state or record.status).upper()
    result = record.result
    error = record.error
    normalized: Literal["queued", "running", "passed", "failed", "error", "cancelled"]
    if state in {"PENDING", "RECEIVED", "RETRY"}:
        normalized = "queued"
    elif state in {"STARTED", "PROGRESS"}:
        normalized = "running"
    elif state == "SUCCESS":
        if isinstance(task_result, dict):
            result = task_result
        result_status = result.get("status") if result else None
        normalized = "passed" if result_status == "passed" else "failed"
    elif state in {"REVOKED"}:
        normalized = "cancelled"
    elif state in {"FAILURE", "ERROR"}:
        normalized = "error"
        if task_result is not None:
            error = str(task_result)
    else:
        normalized = (
            cast(
                Literal["queued", "running", "passed", "failed", "error", "cancelled"],
                record.status,
            )
            if record.status in {"queued", "running", "passed", "failed", "error", "cancelled"}
            else "queued"
        )
    return EvaluationRunStatus(
        run_id=record.id,
        status=normalized,
        task_state=state,
        suite_name=record.suite_name,
        suite_version=record.suite_version,
        candidate_release_id=record.candidate_release_id,
        result=result,
        error=error,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


@router.post("", response_model=EvaluationRunStatus, status_code=status.HTTP_202_ACCEPTED)
@router.post(
    "/runs",
    response_model=EvaluationRunStatus,
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_run(
    body: EvaluationSubmission,
    request: Request,
    principal: Principal = Depends(require_scope(APIKeyScope.EVALUATIONS_RUN)),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> EvaluationRunStatus:
    run_id = uuid4()
    payload = body.model_dump(mode="json")
    payload["run_id"] = str(run_id)
    suite_name = str(body.suite.get("name") or "unnamed")
    suite_version = str(body.suite.get("version") or "unversioned")
    record = EvaluationRunRecord(
        id=run_id,
        organization_id=principal.organization_id,
        status="queued",
        candidate_release_id=body.candidate_release_id,
        baseline_release_id=body.baseline_release_id,
        suite_name=suite_name,
        suite_version=suite_version,
        model_alias=body.model_alias,
        request=payload,
    )
    session.add(record)
    await session.flush()
    await record_audit_event(
        session,
        principal,
        action="evaluation.queue",
        resource_type="evaluation_run",
        resource_id=str(run_id),
        request_id=getattr(request.state, "request_id", None),
        details={"suite": suite_name, "version": suite_version},
    )
    await session.commit()

    try:
        app = _celery(settings)
        await asyncio.to_thread(
            app.send_task,
            "llmops.evaluation.run",
            args=[payload],
            task_id=str(run_id),
            queue=settings.evaluator_queue,
        )
    except Exception as exc:
        record.status = "error"
        record.error = "failed to publish evaluation task"
        await session.commit()
        raise HTTPException(status_code=503, detail=record.error) from exc
    return _status_from_record(record, task_state="PENDING")


@router.get("/runs", response_model=list[EvaluationRunStatus])
async def list_runs(
    limit: int = 100,
    principal: Principal = Depends(require_scope(APIKeyScope.EVALUATIONS_READ)),
    session: AsyncSession = Depends(get_session),
) -> list[EvaluationRunStatus]:
    if limit < 1 or limit > 500:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 500")
    rows = (
        await session.scalars(
            select(EvaluationRunRecord)
            .where(EvaluationRunRecord.organization_id == principal.organization_id)
            .order_by(EvaluationRunRecord.created_at.desc())
            .limit(limit)
        )
    ).all()
    return [_status_from_record(record) for record in rows]


@router.get("/runs/{run_id}", response_model=EvaluationRunStatus)
async def get_run(
    run_id: UUID,
    principal: Principal = Depends(require_scope(APIKeyScope.EVALUATIONS_READ)),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> EvaluationRunStatus:
    record = await session.scalar(
        select(EvaluationRunRecord).where(
            EvaluationRunRecord.id == run_id,
            EvaluationRunRecord.organization_id == principal.organization_id,
        )
    )
    if record is None:
        raise HTTPException(status_code=404, detail="evaluation run not found")
    task = _celery(settings).AsyncResult(str(run_id))
    task_result = task.result if task.ready() else None
    response = _status_from_record(
        record,
        task_state=task.state,
        task_result=task_result,
    )
    if response.status != record.status or (
        response.result is not None and response.result != record.result
    ):
        record.status = response.status
        record.result = response.result
        record.error = response.error
        await session.commit()
    return response


@router.put("/runs/{run_id}", response_model=EvaluationRunStatus)
async def update_run(
    run_id: UUID,
    result: dict[str, Any],
    request: Request,
    principal: Principal = Depends(require_scope(APIKeyScope.EVALUATIONS_RUN)),
    session: AsyncSession = Depends(get_session),
) -> EvaluationRunStatus:
    record = await session.scalar(
        select(EvaluationRunRecord).where(
            EvaluationRunRecord.id == run_id,
            EvaluationRunRecord.organization_id == principal.organization_id,
        )
    )
    if record is None:
        raise HTTPException(status_code=404, detail="evaluation run not found")
    if str(result.get("run_id")) != str(run_id):
        raise HTTPException(status_code=422, detail="path and result IDs differ")
    result_status = str(result.get("status"))
    record.status = result_status if result_status in {"passed", "failed"} else "error"
    record.result = result
    await record_audit_event(
        session,
        principal,
        action="evaluation.complete",
        resource_type="evaluation_run",
        resource_id=str(record.id),
        request_id=getattr(request.state, "request_id", None),
        details={"status": record.status},
    )
    await session.commit()
    return _status_from_record(record)
