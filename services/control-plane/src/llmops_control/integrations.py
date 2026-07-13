"""Small HTTP adapters around platform systems of record."""

import asyncio
from typing import Any, cast

import httpx

from llmops_control.config import Settings


class UpstreamError(RuntimeError):
    def __init__(self, system: str, status_code: int, detail: str) -> None:
        super().__init__(f"{system} returned {status_code}: {detail}")
        self.system = system
        self.status_code = status_code
        self.detail = detail


async def _request(
    system: str,
    method: str,
    url: str,
    *,
    timeout: float,
    headers: dict[str, str] | None = None,
    auth: tuple[str, str] | None = None,
    json: Any = None,
) -> Any:
    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.request(
            method,
            url,
            headers=headers,
            auth=auth,
            json=json,
        )
    if response.is_error:
        raise UpstreamError(system, response.status_code, response.text[:1_000])
    if response.status_code == 204 or not response.content:
        return None
    return response.json()


class LiteLLMClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _headers(self) -> dict[str, str]:
        if self.settings.litellm_master_key is None:
            return {}
        return {"Authorization": (f"Bearer {self.settings.litellm_master_key.get_secret_value()}")}

    async def list_models(self) -> list[dict[str, Any]]:
        payload = await _request(
            "litellm",
            "GET",
            f"{self.settings.litellm_url.rstrip('/')}/v1/models",
            timeout=self.settings.request_timeout_seconds,
            headers=self._headers(),
        )
        return list(payload.get("data", []))

    async def create_virtual_key(
        self,
        *,
        name: str,
        models: list[str],
        max_budget: float | None,
        rpm_limit: int | None,
        metadata: dict[str, str],
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "key_alias": name,
            "models": models,
            "metadata": metadata,
        }
        if max_budget is not None:
            body["max_budget"] = max_budget
            body["budget_duration"] = "30d"
        if rpm_limit is not None:
            body["rpm_limit"] = rpm_limit
        return cast(
            dict[str, Any],
            await _request(
                "litellm",
                "POST",
                f"{self.settings.litellm_url.rstrip('/')}/key/generate",
                timeout=self.settings.request_timeout_seconds,
                headers=self._headers(),
                json=body,
            ),
        )

    async def delete_virtual_key(self, key_id: str) -> None:
        await _request(
            "litellm",
            "POST",
            f"{self.settings.litellm_url.rstrip('/')}/key/delete",
            timeout=self.settings.request_timeout_seconds,
            headers=self._headers(),
            json={"keys": [key_id]},
        )


class LangfuseClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _auth(self) -> tuple[str, str] | None:
        if self.settings.langfuse_public_key and self.settings.langfuse_secret_key:
            return (
                self.settings.langfuse_public_key,
                self.settings.langfuse_secret_key.get_secret_value(),
            )
        return None

    async def upsert_prompt(self, prompt: dict[str, Any]) -> dict[str, Any]:
        prompt_body: dict[str, Any] = {
            "name": prompt["name"],
            "labels": prompt["labels"],
            "type": prompt["type"],
            "config": {
                "model": prompt["model_alias"],
                **prompt.get("model_parameters", {}),
                "gitVersion": prompt["version"],
            },
        }
        prompt_body["prompt"] = (
            prompt["messages"] if prompt["type"] == "chat" else prompt["template"]
        )
        return cast(
            dict[str, Any],
            await _request(
                "langfuse",
                "POST",
                f"{self.settings.langfuse_host.rstrip('/')}/api/public/v2/prompts",
                timeout=self.settings.request_timeout_seconds,
                auth=self._auth(),
                json=prompt_body,
            ),
        )

    async def score(
        self,
        *,
        trace_id: str,
        name: str,
        value: float,
        comment: str | None,
    ) -> dict[str, Any]:
        body = {
            "traceId": trace_id,
            "name": name,
            "value": value,
            "comment": comment,
            "dataType": "NUMERIC",
        }
        return cast(
            dict[str, Any],
            await _request(
                "langfuse",
                "POST",
                f"{self.settings.langfuse_host.rstrip('/')}/api/public/scores",
                timeout=self.settings.request_timeout_seconds,
                auth=self._auth(),
                json=body,
            ),
        )

    async def update_prompt_labels(
        self,
        *,
        name: str,
        version: int,
        labels: list[str],
    ) -> dict[str, Any]:
        if not self.settings.langfuse_public_key or not self.settings.langfuse_secret_key:
            raise UpstreamError("langfuse", 503, "prompt credentials are not configured")
        try:
            from langfuse import Langfuse

            client = Langfuse(
                public_key=self.settings.langfuse_public_key,
                secret_key=self.settings.langfuse_secret_key.get_secret_value(),
                host=self.settings.langfuse_host,
            )
            await asyncio.to_thread(
                client.update_prompt,
                name=name,
                version=version,
                new_labels=labels,
            )
            await asyncio.to_thread(client.flush)
        except Exception as exc:
            raise UpstreamError("langfuse", 502, str(exc)) from exc
        return {"name": name, "version": version, "labels": labels}


class MLflowClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def tag_release(self, run_id: str, key: str, value: str) -> None:
        headers: dict[str, str] = {}
        if self.settings.mlflow_tracking_token:
            headers["Authorization"] = (
                f"Bearer {self.settings.mlflow_tracking_token.get_secret_value()}"
            )
        await _request(
            "mlflow",
            "POST",
            f"{self.settings.mlflow_tracking_uri.rstrip('/')}/api/2.0/mlflow/runs/set-tag",
            timeout=self.settings.request_timeout_seconds,
            headers=headers,
            json={"run_id": run_id, "key": key, "value": value},
        )


class ArgoClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def submit_workflow_template(
        self, template_name: str, parameters: dict[str, str]
    ) -> dict[str, Any]:
        headers: dict[str, str] = {}
        if self.settings.argo_token:
            headers["Authorization"] = f"Bearer {self.settings.argo_token.get_secret_value()}"
        body = {
            "namespace": self.settings.argo_namespace,
            "resourceKind": "WorkflowTemplate",
            "resourceName": template_name,
            "submitOptions": {
                "parameters": [f"{key}={value}" for key, value in parameters.items()]
            },
        }
        return cast(
            dict[str, Any],
            await _request(
                "argo",
                "POST",
                (
                    f"{self.settings.argo_server_url.rstrip('/')}/api/v1/workflows/"
                    f"{self.settings.argo_namespace}/submit"
                ),
                timeout=self.settings.request_timeout_seconds,
                headers=headers,
                json=body,
            ),
        )
