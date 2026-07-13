"""MCP tool registry, allowlist, and kill switches."""

from fastapi import APIRouter, Depends, HTTPException, Request
from llmops_contracts.auth import APIKeyScope, Principal
from llmops_contracts.tools import ToolDescriptor
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from llmops_control.audit import record_audit_event
from llmops_control.auth import require_scope
from llmops_control.db import get_session
from llmops_control.models import ToolRegistration

router = APIRouter(prefix="/v1/tools", tags=["tools"])


def _to_descriptor(record: ToolRegistration) -> ToolDescriptor:
    return ToolDescriptor(
        name=record.name,
        description=f"Registered MCP tool server: {record.name}",
        server_url=record.server_url,
        schema_digest=record.schema_digest,
        permissions=set(record.permissions),
        approval_required=record.approval_required,
        enabled=record.enabled,
    )


@router.get("", response_model=list[ToolDescriptor])
async def list_tools(
    principal: Principal = Depends(require_scope(APIKeyScope.TOOLS_INVOKE)),
    session: AsyncSession = Depends(get_session),
) -> list[ToolDescriptor]:
    rows = (
        await session.scalars(
            select(ToolRegistration)
            .where(ToolRegistration.organization_id == principal.organization_id)
            .order_by(ToolRegistration.name)
        )
    ).all()
    return [_to_descriptor(row) for row in rows]


@router.put("/{name}", response_model=ToolDescriptor)
async def register_tool(
    name: str,
    tool: ToolDescriptor,
    request: Request,
    principal: Principal = Depends(require_scope(APIKeyScope.ADMIN)),
    session: AsyncSession = Depends(get_session),
) -> ToolDescriptor:
    if name != tool.name:
        raise HTTPException(status_code=422, detail="path and tool names differ")
    record = await session.scalar(
        select(ToolRegistration).where(
            ToolRegistration.organization_id == principal.organization_id,
            ToolRegistration.name == name,
        )
    )
    if record is None:
        record = ToolRegistration(
            organization_id=principal.organization_id,
            name=tool.name,
            server_url=tool.server_url,
            schema_digest=tool.schema_digest,
            permissions=sorted(tool.permissions),
            approval_required=tool.approval_required,
            enabled=tool.enabled,
        )
        session.add(record)
    else:
        record.server_url = tool.server_url
        record.schema_digest = tool.schema_digest
        record.permissions = sorted(tool.permissions)
        record.approval_required = tool.approval_required
        record.enabled = tool.enabled
    await record_audit_event(
        session,
        principal,
        action="tool.register",
        resource_type="mcp_tool",
        resource_id=name,
        request_id=getattr(request.state, "request_id", None),
        details={"enabled": tool.enabled, "permissions": sorted(tool.permissions)},
    )
    await session.commit()
    return _to_descriptor(record)


@router.post("/{name}/disable", response_model=ToolDescriptor)
async def disable_tool(
    name: str,
    request: Request,
    principal: Principal = Depends(require_scope(APIKeyScope.ADMIN)),
    session: AsyncSession = Depends(get_session),
) -> ToolDescriptor:
    record = await session.scalar(
        select(ToolRegistration).where(
            ToolRegistration.organization_id == principal.organization_id,
            ToolRegistration.name == name,
        )
    )
    if record is None:
        raise HTTPException(status_code=404, detail="tool not found")
    record.enabled = False
    await record_audit_event(
        session,
        principal,
        action="tool.disable",
        resource_type="mcp_tool",
        resource_id=name,
        request_id=getattr(request.state, "request_id", None),
    )
    await session.commit()
    return _to_descriptor(record)
