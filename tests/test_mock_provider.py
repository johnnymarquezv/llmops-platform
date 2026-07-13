import httpx
import pytest
from llmops_mock_provider.app import create_app


@pytest.mark.asyncio
async def test_mock_provider_returns_structured_deterministic_completion() -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()),
        base_url="http://mock",
    ) as client:
        response = await client.post(
            "/v1/chat/completions",
            json={
                "model": "deterministic-chat",
                "messages": [{"role": "user", "content": "How are tickets created?"}],
            },
        )

    assert response.status_code == 200
    content = response.json()["choices"][0]["message"]["content"]
    assert "approval" in content
    assert response.json()["usage"]["total_tokens"] > 0


@pytest.mark.asyncio
async def test_mock_embeddings_are_stable() -> None:
    request = {
        "model": "deterministic-embedding",
        "input": ["release gates", "release gates"],
    }
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()),
        base_url="http://mock",
    ) as client:
        response = await client.post("/v1/embeddings", json=request)

    vectors = [item["embedding"] for item in response.json()["data"]]
    assert vectors[0] == vectors[1]
    assert len(vectors[0]) == 16
