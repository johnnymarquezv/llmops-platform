"""Model-catalog endpoint backed by LiteLLM."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from llmops_contracts.auth import APIKeyScope, Principal

from llmops_control.auth import require_scope
from llmops_control.config import Settings, get_settings
from llmops_control.integrations import LiteLLMClient, UpstreamError

router = APIRouter(prefix="/v1/models", tags=["models"])


@router.get("")
async def list_models(
    _principal: Principal = Depends(require_scope(APIKeyScope.MODELS_READ)),
    settings: Settings = Depends(get_settings),
) -> dict[str, list[dict[str, Any]]]:
    try:
        return {"data": await LiteLLMClient(settings).list_models()}
    except UpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
