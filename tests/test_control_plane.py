import httpx
import pytest
from llmops_control.app import create_app
from llmops_control.config import Settings


@pytest.fixture
def app():
    return create_app(
        Settings(
            auto_create_schema=False,
            database_url="sqlite+aiosqlite:///:memory:",
            bootstrap_admin_key="test-bootstrap-key-with-more-than-32-characters",
        )
    )


@pytest.mark.asyncio
async def test_health_is_public(app) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["x-request-id"]


@pytest.mark.asyncio
async def test_control_routes_require_api_key(app) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get("/v1/models")

    assert response.status_code == 401
