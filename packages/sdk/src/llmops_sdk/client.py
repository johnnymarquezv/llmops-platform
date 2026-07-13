"""Typed synchronous client for control-plane workflows."""

from __future__ import annotations

import os
from datetime import datetime
from types import TracebackType
from typing import Any, Self
from urllib.parse import quote

import httpx

from llmops_sdk.errors import (
    APIError,
    AuthenticationError,
    ConflictError,
    NotFoundError,
    TransportError,
)

_SDK_VERSION = "0.1.0"


class LLMOpsClient:
    """Control-plane SDK used directly and by the Typer CLI."""

    def __init__(
        self,
        base_url: str | None = None,
        *,
        api_key: str | None = None,
        timeout_seconds: float = 30.0,
        client: httpx.Client | None = None,
    ) -> None:
        resolved_base_url = base_url or os.getenv("LLMOPS_API_URL") or "http://localhost:8080"
        self.base_url = resolved_base_url.rstrip("/")
        self.api_key = api_key if api_key is not None else os.getenv("LLMOPS_API_KEY")
        self._client = client or httpx.Client(timeout=timeout_seconds)
        self._owns_client = client is None

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        del exc_type, exc_value, traceback
        self.close()

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/healthz")

    def list_keys(self) -> dict[str, Any]:
        return self._request("GET", "/v1/keys")

    def create_key(
        self,
        name: str,
        scopes: list[str],
        *,
        expires_at: datetime | None = None,
        model_allowlist: list[str] | None = None,
        max_budget_usd: float | None = None,
        rpm_limit: int | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "name": name,
            "scopes": scopes,
            "model_allowlist": model_allowlist or [],
        }
        if expires_at is not None:
            payload["expires_at"] = expires_at.isoformat()
        if max_budget_usd is not None:
            payload["max_budget_usd"] = max_budget_usd
        if rpm_limit is not None:
            payload["rpm_limit"] = rpm_limit
        return self._request("POST", "/v1/keys", json_payload=payload)

    def revoke_key(self, key_id: str) -> dict[str, Any]:
        return self._request("DELETE", f"/v1/keys/{_segment(key_id)}")

    def list_models(self) -> dict[str, Any]:
        return self._request("GET", "/v1/models")

    def sync_prompt(self, prompt: dict[str, Any]) -> dict[str, Any]:
        return self._request(
            "POST",
            "/v1/prompts/sync",
            json_payload=prompt,
        )

    def promote_prompt(
        self,
        name: str,
        version: int,
        *,
        label: str,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/v1/prompts/{_segment(name)}/promote",
            json_payload={"version": version, "label": label},
        )

    def run_evaluation(
        self,
        suite: dict[str, Any],
        target: dict[str, Any],
        *,
        baseline: dict[str, Any] | None = None,
        rag_metrics: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "suite": suite,
            "target": target,
            "rag_metrics": rag_metrics or [],
            "metadata": metadata or {},
        }
        if baseline is not None:
            payload["baseline"] = baseline
        return self._request("POST", "/v1/evaluations/runs", json_payload=payload)

    def evaluation_status(self, run_id: str) -> dict[str, Any]:
        return self._request("GET", f"/v1/evaluations/runs/{_segment(run_id)}")

    def submit_feedback(
        self,
        trace_id: str,
        score: float,
        *,
        name: str = "user-feedback",
        comment: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not 0.0 <= score <= 1.0:
            raise ValueError("score must be between 0 and 1")
        payload: dict[str, Any] = {
            "trace_id": trace_id,
            "value": score,
            "score_name": name,
            "provenance": metadata or {},
        }
        if comment is not None:
            payload["comment"] = comment
        return self._request("POST", "/v1/feedback", json_payload=payload)

    def validate_release(self, manifest: dict[str, Any]) -> dict[str, Any]:
        return self._request(
            "POST",
            "/v1/releases/validate",
            json_payload=manifest,
        )

    def register_release(self, manifest: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/v1/releases", json_payload=manifest)

    def promote_release(self, release_id: str, *, target: str, reason: str) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/v1/releases/{_segment(release_id)}/promote",
            json_payload={"target": target, "reason": reason},
        )

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        headers = {
            "Accept": "application/json",
            "User-Agent": f"llmops-python/{_SDK_VERSION}",
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        try:
            response = self._client.request(
                method,
                f"{self.base_url}{path}",
                headers=headers,
                json=json_payload,
            )
        except httpx.RequestError as exc:
            raise TransportError(f"control plane request failed: {exc}") from exc

        payload = _decode_response(response)
        if response.is_success:
            if isinstance(payload, dict):
                return payload
            return {"items": payload} if isinstance(payload, list) else {"value": payload}
        _raise_api_error(response, payload)
        raise AssertionError("unreachable")


Client = LLMOpsClient


def _segment(value: str) -> str:
    return quote(value, safe="")


def _decode_response(response: httpx.Response) -> Any:
    if response.status_code == 204 or not response.content:
        return {}
    try:
        return response.json()
    except ValueError:
        return {"message": response.text}


def _raise_api_error(response: httpx.Response, payload: Any) -> None:
    if isinstance(payload, dict):
        message = str(
            payload.get("detail")
            or payload.get("message")
            or payload.get("error")
            or f"HTTP {response.status_code}"
        )
    else:
        message = f"HTTP {response.status_code}"
    kwargs = {
        "status_code": response.status_code,
        "request_id": response.headers.get("x-request-id"),
        "details": payload,
    }
    error_type: type[APIError]
    if response.status_code in {401, 403}:
        error_type = AuthenticationError
    elif response.status_code == 404:
        error_type = NotFoundError
    elif response.status_code == 409:
        error_type = ConflictError
    else:
        error_type = APIError
    raise error_type(message, **kwargs)
