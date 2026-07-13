"""Compound release registration and promotion."""

import hashlib
import json
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from llmops_contracts.auth import APIKeyScope, Principal
from llmops_contracts.release import CompoundRelease, ReleaseStage
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from llmops_control.audit import record_audit_event
from llmops_control.auth import require_scope
from llmops_control.config import Settings, get_settings
from llmops_control.db import get_session
from llmops_control.integrations import ArgoClient, MLflowClient, UpstreamError
from llmops_control.models import ReleaseRecord

router = APIRouter(prefix="/v1/releases", tags=["releases"])


class RegisteredRelease(BaseModel):
    model_config = ConfigDict(extra="forbid")

    manifest: CompoundRelease
    digest: str


class PromotionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target: ReleaseStage
    reason: str


def canonical_digest(release: CompoundRelease) -> str:
    canonical = json.dumps(
        release.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return f"sha256:{hashlib.sha256(canonical).hexdigest()}"


@router.post("/validate")
async def validate_release(
    release: CompoundRelease,
    _principal: Principal = Depends(require_scope(APIKeyScope.RELEASES_READ)),
) -> dict[str, Any]:
    return {
        "valid": True,
        "release_id": str(release.release_id),
        "name": release.name,
        "version": release.version,
        "digest": canonical_digest(release),
    }


@router.post("", response_model=RegisteredRelease, status_code=status.HTTP_201_CREATED)
async def register_release(
    release: CompoundRelease,
    request: Request,
    principal: Principal = Depends(require_scope(APIKeyScope.RELEASES_WRITE)),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> RegisteredRelease:
    digest = canonical_digest(release)
    existing = await session.scalar(
        select(ReleaseRecord).where(ReleaseRecord.manifest_digest == digest)
    )
    if existing:
        return RegisteredRelease(
            manifest=CompoundRelease.model_validate(existing.manifest),
            digest=existing.manifest_digest,
        )
    try:
        await MLflowClient(settings).tag_release(
            release.mlflow_run_id, "llmops.release.digest", digest
        )
    except UpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    record = ReleaseRecord(
        id=release.release_id,
        organization_id=principal.organization_id,
        name=release.name,
        version=release.version,
        stage=release.stage.value,
        manifest_digest=digest,
        manifest=release.model_dump(mode="json"),
        mlflow_run_id=release.mlflow_run_id,
    )
    session.add(record)
    await record_audit_event(
        session,
        principal,
        action="release.register",
        resource_type="compound_release",
        resource_id=str(release.release_id),
        request_id=getattr(request.state, "request_id", None),
        details={"digest": digest, "stage": release.stage.value},
    )
    await session.commit()
    return RegisteredRelease(manifest=release, digest=digest)


@router.get("", response_model=list[RegisteredRelease])
async def list_releases(
    principal: Principal = Depends(require_scope(APIKeyScope.RELEASES_READ)),
    session: AsyncSession = Depends(get_session),
) -> list[RegisteredRelease]:
    rows = (
        await session.scalars(
            select(ReleaseRecord)
            .where(ReleaseRecord.organization_id == principal.organization_id)
            .order_by(ReleaseRecord.created_at.desc())
        )
    ).all()
    return [
        RegisteredRelease(
            manifest=CompoundRelease.model_validate(record.manifest),
            digest=record.manifest_digest,
        )
        for record in rows
    ]


@router.get("/{release_id}", response_model=RegisteredRelease)
async def get_release(
    release_id: UUID,
    principal: Principal = Depends(require_scope(APIKeyScope.RELEASES_READ)),
    session: AsyncSession = Depends(get_session),
) -> RegisteredRelease:
    record = await session.scalar(
        select(ReleaseRecord).where(
            ReleaseRecord.id == release_id,
            ReleaseRecord.organization_id == principal.organization_id,
        )
    )
    if record is None:
        raise HTTPException(status_code=404, detail="release not found")
    return RegisteredRelease(
        manifest=CompoundRelease.model_validate(record.manifest),
        digest=record.manifest_digest,
    )


@router.post("/{release_id}/promote", status_code=status.HTTP_202_ACCEPTED)
async def promote_release(
    release_id: UUID,
    body: PromotionRequest,
    request: Request,
    principal: Principal = Depends(require_scope(APIKeyScope.RELEASES_WRITE)),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    record = await session.scalar(
        select(ReleaseRecord).where(
            ReleaseRecord.id == release_id,
            ReleaseRecord.organization_id == principal.organization_id,
        )
    )
    if record is None:
        raise HTTPException(status_code=404, detail="release not found")
    if body.target in {ReleaseStage.CANDIDATE, ReleaseStage.RETIRED}:
        raise HTTPException(status_code=422, detail="invalid promotion target")
    try:
        workflow = await ArgoClient(settings).submit_workflow_template(
            "llmops-promote-release",
            {
                "release-id": str(release_id),
                "release-digest": record.manifest_digest,
                "target": body.target.value,
            },
        )
    except UpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    await record_audit_event(
        session,
        principal,
        action="release.promote.request",
        resource_type="compound_release",
        resource_id=str(release_id),
        request_id=getattr(request.state, "request_id", None),
        details={"target": body.target.value, "reason": body.reason},
    )
    await session.commit()
    return {"accepted": True, "target": body.target.value, "workflow": workflow}
