import pytest
from llmops_assistant.config import AssistantSettings
from llmops_assistant.llm import CompletionResult
from llmops_assistant.mcp_client import MCPRouter
from llmops_assistant.models import AssistantRequest, ModelDecision, TokenUsage
from llmops_assistant.observability import NullTraceSink
from llmops_assistant.prompts import StaticPromptProvider
from llmops_assistant.retrieval import NullRetriever
from llmops_assistant.workflow import AssistantWorkflow


class FakeModel:
    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        model: str,
    ) -> CompletionResult:
        assert messages[-1]["content"] == "How are releases promoted?"
        assert model == "mock-model"
        return CompletionResult(
            decision=ModelDecision(
                answer="Releases pass evaluation gates before canary promotion.",
                finish_reason="stop",
            ),
            usage=TokenUsage(input_tokens=10, output_tokens=8, total_tokens=18),
            response_id="mock-response",
        )


@pytest.mark.asyncio
async def test_bounded_workflow_returns_release_provenance() -> None:
    settings = AssistantSettings(
        langfuse_enabled=False,
        default_model="mock-model",
        release_id="release-123",
        source_commit="a" * 40,
        model_revision="mock-v1",
        policy_version="policy-v1",
        index_version="index-v1",
    )
    workflow = AssistantWorkflow(
        settings=settings,
        model_client=FakeModel(),
        prompt_provider=StaticPromptProvider(version="prompt-v1"),
        retriever=NullRetriever(),
        mcp_router=MCPRouter(),
        trace_sink=NullTraceSink(),
    )

    response = await workflow.run(
        AssistantRequest(query="How are releases promoted?", use_retrieval=False)
    )

    assert response.finish_reason == "stop"
    assert response.steps == 1
    assert response.usage.total_tokens == 18
    assert response.version.release_id == "release-123"
    assert response.version.prompt_version == "prompt-v1"
    assert response.version.index_version == "index-v1"


def test_nonlocal_assistant_requires_api_key() -> None:
    with pytest.raises(ValueError, match="API_KEY"):
        AssistantSettings(environment="production")


def test_tool_policy_defaults_to_read_only() -> None:
    settings = AssistantSettings()
    assert set(settings.allowed_tools) == {"knowledge.search", "knowledge.get"}
    assert "tickets.create" not in settings.allowed_tools
