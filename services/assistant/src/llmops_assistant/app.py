"""FastAPI application factory for the assistant."""

from __future__ import annotations

import hmac
import json
import time
from collections.abc import AsyncIterator

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, StreamingResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

from llmops_assistant.config import AssistantSettings, get_settings
from llmops_assistant.llm import LiteLLMClient
from llmops_assistant.mcp_client import MCPRouter
from llmops_assistant.models import AssistantRequest, AssistantResponse, HealthResponse
from llmops_assistant.observability import LangfuseTraceSink
from llmops_assistant.prompts import LangfusePromptProvider
from llmops_assistant.retrieval import LlamaIndexQdrantRetriever, NullRetriever, Retriever
from llmops_assistant.telemetry import configure_telemetry
from llmops_assistant.workflow import AssistantWorkflow

REQUESTS = Counter(
    "llmops_assistant_requests_total",
    "Assistant HTTP requests",
    ["method", "route", "status"],
)
LATENCY = Histogram(
    "llmops_assistant_request_duration_seconds",
    "Assistant HTTP request latency",
    ["method", "route"],
)


def build_workflow(settings: AssistantSettings) -> AssistantWorkflow:
    """Assemble production adapters around the graph."""

    model_client = LiteLLMClient(
        base_url=settings.litellm_base_url,
        api_key=settings.litellm_api_key,
        timeout_seconds=settings.request_timeout_seconds,
        temperature=settings.temperature,
        max_output_tokens=settings.max_output_tokens,
    )
    retriever: Retriever
    if settings.qdrant_url:
        retriever = LlamaIndexQdrantRetriever(
            qdrant_url=settings.qdrant_url,
            collection=settings.qdrant_collection,
            qdrant_api_key=settings.qdrant_api_key,
            embedding_model=settings.embedding_model,
            embedding_api_base=settings.litellm_base_url,
            embedding_api_key=settings.litellm_api_key,
        )
    else:
        retriever = NullRetriever()
    return AssistantWorkflow(
        settings=settings,
        model_client=model_client,
        prompt_provider=LangfusePromptProvider(
            name=settings.prompt_name,
            label=settings.prompt_label,
            cache_ttl_seconds=settings.prompt_cache_ttl_seconds,
            enabled=settings.langfuse_enabled,
        ),
        retriever=retriever,
        mcp_router=MCPRouter.from_urls(
            knowledge_url=settings.knowledge_mcp_url,
            tickets_url=settings.tickets_mcp_url,
            timeout_seconds=settings.mcp_timeout_seconds,
        ),
        trace_sink=LangfuseTraceSink(
            enabled=settings.langfuse_enabled,
            metadata={
                "release_id": settings.release_id,
                "source_commit": settings.source_commit,
                "model_revision": settings.model_revision,
                "index_version": settings.index_version,
                "policy_version": settings.policy_version,
                "environment": settings.environment,
            },
        ),
    )


def create_app(
    settings: AssistantSettings | None = None,
    *,
    workflow: AssistantWorkflow | None = None,
) -> FastAPI:
    """Create an app with injectable workflow dependencies."""

    resolved_settings = settings or get_settings()
    resolved_workflow = workflow or build_workflow(resolved_settings)
    app = FastAPI(
        title="LLMOps Compound AI Assistant",
        version=resolved_settings.service_version,
    )
    app.state.settings = resolved_settings
    app.state.workflow = resolved_workflow

    async def authorize(request: Request) -> None:
        if resolved_settings.api_key is None:
            return
        raw_key = request.headers.get("x-api-key")
        authorization = request.headers.get("authorization", "")
        if raw_key is None and authorization.lower().startswith("bearer "):
            raw_key = authorization[7:].strip()
        if raw_key is None or not hmac.compare_digest(raw_key, resolved_settings.api_key):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="valid assistant API key required",
            )

    @app.middleware("http")
    async def observe_request(request: Request, call_next):  # type: ignore[no-untyped-def]
        started = time.perf_counter()
        response = await call_next(request)
        route = request.scope.get("route")
        route_path = getattr(route, "path", "unmatched")
        REQUESTS.labels(request.method, route_path, str(response.status_code)).inc()
        LATENCY.labels(request.method, route_path).observe(time.perf_counter() - started)
        return response

    if resolved_settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=resolved_settings.cors_origins,
            allow_credentials=False,
            allow_methods=["GET", "POST"],
            allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        )

    @app.get("/healthz", response_model=HealthResponse, tags=["operations"])
    async def health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            service=resolved_settings.service_name,
            version=resolved_settings.service_version,
            model=resolved_settings.default_model,
            retrieval_configured=bool(resolved_settings.qdrant_url),
            mcp_configured=bool(
                resolved_settings.knowledge_mcp_url or resolved_settings.tickets_mcp_url
            ),
        )

    @app.get("/version", tags=["operations"])
    async def version() -> dict[str, str]:
        return {
            "service": resolved_settings.service_name,
            "service_version": resolved_settings.service_version,
            "release_id": resolved_settings.release_id,
            "source_commit": resolved_settings.source_commit,
            "workflow_version": "assistant-graph-v1",
            "default_model": resolved_settings.default_model,
            "model_revision": resolved_settings.model_revision,
            "prompt_name": resolved_settings.prompt_name,
            "prompt_label": resolved_settings.prompt_label,
            "index_version": resolved_settings.index_version or "disabled",
            "policy_version": resolved_settings.policy_version,
        }

    @app.get("/metrics", include_in_schema=False)
    async def metrics() -> Response:
        return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.post(
        "/v1/assistant/responses",
        response_model=AssistantResponse,
        tags=["assistant"],
        dependencies=[Depends(authorize)],
    )
    @app.post(
        "/v1/responses",
        response_model=AssistantResponse,
        include_in_schema=False,
        dependencies=[Depends(authorize)],
    )
    async def respond(request: AssistantRequest) -> AssistantResponse:
        try:
            return await resolved_workflow.run(request)
        except Exception as exc:
            raise HTTPException(status_code=502, detail="assistant workflow failed") from exc

    @app.post(
        "/v1/assistant/responses/stream",
        response_class=StreamingResponse,
        tags=["assistant"],
        dependencies=[Depends(authorize)],
    )
    async def respond_stream(request: AssistantRequest) -> StreamingResponse:
        async def events() -> AsyncIterator[str]:
            yield json.dumps({"type": "response.started"}) + "\n"
            try:
                response = await resolved_workflow.run(request)
                yield (
                    json.dumps(
                        {"type": "response.completed", "response": response.model_dump(mode="json")}
                    )
                    + "\n"
                )
            except Exception:
                yield (
                    json.dumps({"type": "response.failed", "error": "assistant workflow failed"})
                    + "\n"
                )

        return StreamingResponse(events(), media_type="application/x-ndjson")

    configure_telemetry(app, resolved_settings)
    return app
