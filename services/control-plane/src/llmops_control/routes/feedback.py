"""Qualified, trace-linked human feedback."""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from llmops_contracts.auth import APIKeyScope, Principal
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from llmops_control.audit import record_audit_event
from llmops_control.auth import require_scope
from llmops_control.config import Settings, get_settings
from llmops_control.db import get_session
from llmops_control.integrations import LangfuseClient, UpstreamError
from llmops_control.models import FeedbackRecord

router = APIRouter(prefix="/v1/feedback", tags=["feedback"])


class FeedbackCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trace_id: str = Field(min_length=1, max_length=200)
    score_name: str = Field(default="user-feedback", min_length=1, max_length=120)
    value: float = Field(ge=0, le=1)
    comment: str | None = Field(default=None, max_length=4_000)
    provenance: dict[str, Any] = Field(default_factory=dict)


class FeedbackCreated(BaseModel):
    id: UUID
    trace_id: str
    accepted: bool


@router.post("", response_model=FeedbackCreated, status_code=status.HTTP_201_CREATED)
async def create_feedback(
    body: FeedbackCreate,
    request: Request,
    principal: Principal = Depends(require_scope(APIKeyScope.FEEDBACK_WRITE)),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> FeedbackCreated:
    try:
        await LangfuseClient(settings).score(
            trace_id=body.trace_id,
            name=body.score_name,
            value=body.value,
            comment=body.comment,
        )
    except UpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    record = FeedbackRecord(
        organization_id=principal.organization_id,
        trace_id=body.trace_id,
        score_name=body.score_name,
        value=body.value,
        comment=body.comment,
        provenance=body.provenance,
    )
    session.add(record)
    await session.flush()
    await record_audit_event(
        session,
        principal,
        action="feedback.create",
        resource_type="trace",
        resource_id=body.trace_id,
        request_id=getattr(request.state, "request_id", None),
        details={"feedback_id": str(record.id), "score_name": body.score_name},
    )
    await session.commit()
    return FeedbackCreated(id=record.id, trace_id=record.trace_id, accepted=True)
