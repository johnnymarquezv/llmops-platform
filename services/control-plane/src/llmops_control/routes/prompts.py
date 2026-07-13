"""Git-to-Langfuse prompt synchronization and promotion."""

import hashlib

from fastapi import APIRouter, Depends, HTTPException, Request
from llmops_contracts.auth import APIKeyScope, Principal
from llmops_contracts.prompt import PromptSpec
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from llmops_control.audit import record_audit_event
from llmops_control.auth import require_scope
from llmops_control.config import Settings, get_settings
from llmops_control.db import get_session
from llmops_control.integrations import LangfuseClient, UpstreamError

router = APIRouter(prefix="/v1/prompts", tags=["prompts"])


class PromptPromotion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    label: str = Field(min_length=1, max_length=80)


async def _push_prompt(
    prompt: PromptSpec,
    *,
    principal: Principal,
    request: Request,
    session: AsyncSession,
    settings: Settings,
    action: str,
) -> dict[str, object]:
    payload = prompt.model_dump(mode="json", exclude_none=True)
    digest = hashlib.sha256(prompt.model_dump_json(exclude_none=True).encode("utf-8")).hexdigest()
    try:
        upstream = await LangfuseClient(settings).upsert_prompt(payload)
    except UpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    await record_audit_event(
        session,
        principal,
        action=action,
        resource_type="prompt",
        resource_id=f"{prompt.name}:{prompt.version}",
        request_id=getattr(request.state, "request_id", None),
        details={"labels": prompt.labels, "sha256": digest},
    )
    await session.commit()
    return {
        "name": prompt.name,
        "version": prompt.version,
        "labels": prompt.labels,
        "sha256": digest,
        "upstream": upstream,
    }


@router.post("/sync")
async def sync_prompt(
    prompt: PromptSpec,
    request: Request,
    principal: Principal = Depends(require_scope(APIKeyScope.PROMPTS_WRITE)),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    return await _push_prompt(
        prompt,
        principal=principal,
        request=request,
        session=session,
        settings=settings,
        action="prompt.sync",
    )


@router.post("/{name}/promote")
async def promote_prompt(
    name: str,
    promotion: PromptPromotion,
    request: Request,
    principal: Principal = Depends(require_scope(APIKeyScope.PROMPTS_WRITE)),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    try:
        upstream = await LangfuseClient(settings).update_prompt_labels(
            name=name,
            version=promotion.version,
            labels=[promotion.label],
        )
    except UpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    await record_audit_event(
        session,
        principal,
        action="prompt.promote",
        resource_type="prompt",
        resource_id=f"{name}:{promotion.version}",
        request_id=getattr(request.state, "request_id", None),
        details={"label": promotion.label},
    )
    await session.commit()
    return upstream
