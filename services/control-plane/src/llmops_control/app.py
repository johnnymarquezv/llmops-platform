"""FastAPI application factory."""

import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import Counter, Histogram
from pythonjsonlogger.json import JsonFormatter
from sqlalchemy import select

from llmops_control.config import Settings, get_settings
from llmops_control.db import create_schema, session_factory
from llmops_control.models import DEFAULT_ORGANIZATION_ID, Organization
from llmops_control.routes import (
    audit,
    evaluations,
    feedback,
    health,
    keys,
    models,
    prompts,
    releases,
    tools,
)
from llmops_control.telemetry import configure_telemetry

REQUESTS = Counter(
    "llmops_control_http_requests_total",
    "Control-plane HTTP requests",
    ["method", "route", "status"],
)
LATENCY = Histogram(
    "llmops_control_http_request_duration_seconds",
    "Control-plane request latency",
    ["method", "route"],
)


def configure_logging(level: str) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level.upper())


async def seed_default_organization() -> None:
    async with session_factory() as session:
        organization = await session.scalar(
            select(Organization).where(Organization.id == DEFAULT_ORGANIZATION_ID)
        )
        if organization is None:
            session.add(
                Organization(
                    id=DEFAULT_ORGANIZATION_ID,
                    name="default",
                    active=True,
                )
            )
            await session.commit()


def create_app(settings: Settings | None = None) -> FastAPI:
    selected_settings = settings or get_settings()
    configure_logging(selected_settings.log_level)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if selected_settings.auto_create_schema:
            await create_schema()
        await seed_default_organization()
        yield

    app = FastAPI(
        title="LLMOps Control Plane",
        version="0.1.0",
        description="Lifecycle, policy, evidence, and promotion API for compound-AI releases.",
        lifespan=lifespan,
    )
    if selected_settings.allowed_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=selected_settings.allowed_origins,
            allow_credentials=False,
            allow_methods=["GET", "POST", "PUT", "DELETE"],
            allow_headers=["Authorization", "Content-Type", "X-API-Key", "X-Request-ID"],
        )

    @app.middleware("http")
    async def request_context(request: Request, call_next):  # type: ignore[no-untyped-def]
        request_id = request.headers.get("x-request-id") or str(uuid4())
        request.state.request_id = request_id
        start = time.perf_counter()
        response = await call_next(request)
        route = request.scope.get("route")
        route_path = getattr(route, "path", "unmatched")
        REQUESTS.labels(request.method, route_path, str(response.status_code)).inc()
        LATENCY.labels(request.method, route_path).observe(time.perf_counter() - start)
        response.headers["X-Request-ID"] = request_id
        return response

    app.include_router(health.router)
    app.include_router(audit.router)
    app.include_router(keys.router)
    app.include_router(models.router)
    app.include_router(prompts.router)
    app.include_router(evaluations.router)
    app.include_router(feedback.router)
    app.include_router(releases.router)
    app.include_router(tools.router)
    configure_telemetry(app, selected_settings)
    return app


app = create_app()
