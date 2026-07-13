"""Read-only access to the append-only audit trail."""

from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from llmops_contracts.auth import APIKeyScope, Principal
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from llmops_control.auth import require_scope
from llmops_control.db import get_session
from llmops_control.models import AuditEvent

router = APIRouter(prefix="/v1/audit", tags=["audit"])


class AuditEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    principal_id: str
    action: str
    resource_type: str
    resource_id: str | None
    outcome: str
    request_id: str | None
    details: dict[str, Any]
    created_at: datetime


@router.get("", response_model=list[AuditEventResponse])
async def list_audit_events(
    limit: int = Query(default=100, ge=1, le=500),
    principal: Principal = Depends(require_scope(APIKeyScope.ADMIN)),
    session: AsyncSession = Depends(get_session),
) -> list[AuditEventResponse]:
    rows = (
        await session.scalars(
            select(AuditEvent)
            .where(AuditEvent.organization_id == principal.organization_id)
            .order_by(AuditEvent.created_at.desc())
            .limit(limit)
        )
    ).all()
    return [AuditEventResponse.model_validate(row) for row in rows]
