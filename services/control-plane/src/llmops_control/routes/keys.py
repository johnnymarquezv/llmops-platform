"""Scoped control-plane and LiteLLM virtual-key lifecycle."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from llmops_contracts.auth import APIKeyCreate, APIKeyCreated, APIKeyScope, Principal
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from llmops_control.audit import record_audit_event
from llmops_control.auth import generate_api_key, hash_api_key, require_scope
from llmops_control.config import Settings, get_settings
from llmops_control.db import get_session
from llmops_control.integrations import LiteLLMClient, UpstreamError
from llmops_control.models import APIKey

router = APIRouter(prefix="/v1/keys", tags=["keys"])


class APIKeySummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    key_prefix: str
    scopes: list[str]
    model_allowlist: list[str]
    max_budget_usd: float | None
    rpm_limit: int | None
    created_at: datetime
    expires_at: datetime | None
    revoked_at: datetime | None
    last_used_at: datetime | None


@router.post("", response_model=APIKeyCreated, status_code=status.HTTP_201_CREATED)
async def create_key(
    body: APIKeyCreate,
    request: Request,
    principal: Principal = Depends(require_scope(APIKeyScope.KEYS_WRITE)),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> APIKeyCreated:
    if body.expires_at and body.expires_at <= datetime.now(UTC):
        raise HTTPException(status_code=422, detail="expires_at must be in the future")

    raw_key, key_prefix = generate_api_key()
    inference_key: str | None = None
    litellm_key_id: str | None = None
    if settings.litellm_master_key:
        try:
            upstream = await LiteLLMClient(settings).create_virtual_key(
                name=body.name,
                models=body.model_allowlist,
                max_budget=body.max_budget_usd,
                rpm_limit=body.rpm_limit,
                metadata={
                    "organization_id": str(principal.organization_id),
                    "issued_by": str(principal.key_id),
                },
            )
            inference_key = upstream.get("key") or upstream.get("token")
            litellm_key_id = upstream.get("key_name") or upstream.get("token_id")
        except UpstreamError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    record = APIKey(
        organization_id=principal.organization_id,
        name=body.name,
        key_prefix=key_prefix,
        key_hash=hash_api_key(raw_key),
        scopes=sorted(scope.value for scope in body.scopes),
        expires_at=body.expires_at,
        litellm_key_id=litellm_key_id,
        model_allowlist=body.model_allowlist,
        max_budget_usd=body.max_budget_usd,
        rpm_limit=body.rpm_limit,
    )
    session.add(record)
    await session.flush()
    await record_audit_event(
        session,
        principal,
        action="key.create",
        resource_type="api_key",
        resource_id=str(record.id),
        request_id=getattr(request.state, "request_id", None),
        details={"scopes": record.scopes, "models": record.model_allowlist},
    )
    await session.commit()
    return APIKeyCreated(
        id=record.id,
        name=record.name,
        key=raw_key,
        key_prefix=record.key_prefix,
        scopes={APIKeyScope(scope) for scope in record.scopes},
        created_at=record.created_at,
        expires_at=record.expires_at,
        inference_key=inference_key,
    )


@router.get("", response_model=list[APIKeySummary])
async def list_keys(
    principal: Principal = Depends(require_scope(APIKeyScope.KEYS_WRITE)),
    session: AsyncSession = Depends(get_session),
) -> list[APIKeySummary]:
    rows = (
        await session.scalars(
            select(APIKey)
            .where(APIKey.organization_id == principal.organization_id)
            .order_by(APIKey.created_at.desc())
        )
    ).all()
    return [APIKeySummary.model_validate(row) for row in rows]


@router.delete("/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_key(
    key_id: UUID,
    request: Request,
    principal: Principal = Depends(require_scope(APIKeyScope.KEYS_WRITE)),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> None:
    record = await session.scalar(
        select(APIKey).where(
            APIKey.id == key_id,
            APIKey.organization_id == principal.organization_id,
        )
    )
    if record is None:
        raise HTTPException(status_code=404, detail="API key not found")
    if record.revoked_at is None:
        if record.litellm_key_id and settings.litellm_master_key:
            try:
                await LiteLLMClient(settings).delete_virtual_key(record.litellm_key_id)
            except UpstreamError as exc:
                raise HTTPException(status_code=502, detail=str(exc)) from exc
        record.revoked_at = datetime.now(UTC)
    await record_audit_event(
        session,
        principal,
        action="key.revoke",
        resource_type="api_key",
        resource_id=str(record.id),
        request_id=getattr(request.state, "request_id", None),
    )
    await session.commit()
