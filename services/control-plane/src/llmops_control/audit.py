"""Append-only audit event helper."""

from typing import Any

from llmops_contracts.auth import Principal
from sqlalchemy.ext.asyncio import AsyncSession

from llmops_control.models import AuditEvent


async def record_audit_event(
    session: AsyncSession,
    principal: Principal,
    *,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    outcome: str = "success",
    request_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    session.add(
        AuditEvent(
            organization_id=principal.organization_id,
            principal_id=str(principal.key_id),
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            outcome=outcome,
            request_id=request_id,
            details=details or {},
        )
    )
