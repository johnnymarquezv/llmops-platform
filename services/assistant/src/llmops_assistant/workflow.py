"""Bounded LangGraph compound-AI workflow."""

from __future__ import annotations

import json
import uuid
from typing import Any, Literal, TypedDict, cast

from langgraph.graph import END, START, StateGraph

from llmops_assistant.config import AssistantSettings
from llmops_assistant.llm import ModelClient
from llmops_assistant.mcp_client import MCPRouter
from llmops_assistant.models import (
    AssistantRequest,
    AssistantResponse,
    Citation,
    TokenUsage,
    ToolExecution,
    ToolRequest,
    VersionMetadata,
)
from llmops_assistant.observability import TraceSink
from llmops_assistant.prompts import PromptProvider, PromptSnapshot
from llmops_assistant.retrieval import RetrievedDocument, Retriever


class _WorkflowState(TypedDict, total=False):
    request: AssistantRequest
    conversation_id: str
    model: str
    max_steps: int
    messages: list[dict[str, str]]
    prompt: PromptSnapshot
    citations: list[Citation]
    cited_document_ids: list[str]
    pending_tool: ToolRequest | None
    tool_executions: list[ToolExecution]
    steps: int
    usage: TokenUsage
    final_answer: str
    finish_reason: Literal["stop", "refusal", "step_limit", "error"]
    trace_id: str


class AssistantWorkflow:
    """Orchestrates prompt, retrieval, model, and MCP boundaries."""

    def __init__(
        self,
        *,
        settings: AssistantSettings,
        model_client: ModelClient,
        prompt_provider: PromptProvider,
        retriever: Retriever,
        mcp_router: MCPRouter,
        trace_sink: TraceSink,
    ) -> None:
        self._settings = settings
        self._model_client = model_client
        self._prompt_provider = prompt_provider
        self._retriever = retriever
        self._mcp_router = mcp_router
        self._trace_sink = trace_sink
        self._graph = self._build_graph()

    def _build_graph(self) -> Any:
        graph = StateGraph(_WorkflowState)
        graph.add_node("prepare", self._prepare)
        graph.add_node("model", self._call_model)
        graph.add_node("tool", self._call_tool)
        graph.add_edge(START, "prepare")
        graph.add_edge("prepare", "model")
        graph.add_conditional_edges(
            "model",
            self._route_after_model,
            {"tool": "tool", "done": END},
        )
        graph.add_edge("tool", "model")
        return graph.compile()

    async def run(self, request: AssistantRequest) -> AssistantResponse:
        """Execute one isolated workflow invocation."""

        trace = await self._trace_sink.start(request)
        max_steps = min(
            request.max_steps or self._settings.max_steps,
            self._settings.max_steps,
        )
        initial: _WorkflowState = {
            "request": request,
            "conversation_id": request.conversation_id or str(uuid.uuid4()),
            "model": request.model or self._settings.default_model,
            "max_steps": max_steps,
            "steps": 0,
            "messages": [],
            "citations": [],
            "cited_document_ids": [],
            "pending_tool": None,
            "tool_executions": [],
            "usage": TokenUsage(),
            "trace_id": trace.trace_id,
        }
        response: AssistantResponse | None = None
        error: Exception | None = None
        try:
            state = cast(
                _WorkflowState,
                await self._graph.ainvoke(
                    initial,
                    config={"recursion_limit": max_steps * 2 + 4},
                ),
            )
            response = self._to_response(state)
            return response
        except Exception as exc:
            error = exc
            raise
        finally:
            await self._trace_sink.finish(trace, response, error)

    async def _prepare(self, state: _WorkflowState) -> dict[str, Any]:
        request = state["request"]
        prompt = await self._prompt_provider.get()
        documents: list[RetrievedDocument] = []
        if request.use_retrieval:
            try:
                documents = await self._retriever.search(
                    request.query,
                    limit=self._settings.retrieval_top_k,
                )
            except Exception:
                documents = []

        citations = [
            Citation(
                document_id=document.document_id,
                title=document.title,
                snippet=document.text[:1000],
                score=document.score,
                uri=document.uri,
            )
            for document in documents
        ]
        available_tools = sorted(
            set(request.allowed_tools)
            & set(self._settings.allowed_tools)
            & set(self._mcp_router.tool_names)
        )
        system_parts = [
            prompt.content,
            f"Available tools for this request: {json.dumps(available_tools)}.",
        ]
        if documents:
            context = [
                {
                    "document_id": document.document_id,
                    "title": document.title,
                    "text": document.text[:4000],
                    "uri": document.uri,
                }
                for document in documents
            ]
            system_parts.append(
                "Grounding context (cite document_id values only):\n"
                + json.dumps(context, ensure_ascii=False)
            )
        messages: list[dict[str, str]] = [{"role": "system", "content": "\n\n".join(system_parts)}]
        messages.extend(
            {"role": message.role, "content": message.content} for message in request.history
        )
        messages.append({"role": "user", "content": request.query})
        return {"prompt": prompt, "messages": messages, "citations": citations}

    async def _call_model(self, state: _WorkflowState) -> dict[str, Any]:
        completion = await self._model_client.complete(
            state["messages"],
            model=state["model"],
        )
        decision = completion.decision
        steps = state["steps"] + 1
        usage = state["usage"].add(completion.usage)
        update: dict[str, Any] = {
            "steps": steps,
            "usage": usage,
            "pending_tool": decision.tool,
            "cited_document_ids": decision.cited_document_ids,
        }
        if decision.tool is None:
            update["final_answer"] = decision.answer or "No answer was produced."
            update["finish_reason"] = "refusal" if decision.finish_reason == "refusal" else "stop"
        elif steps >= state["max_steps"]:
            update["finish_reason"] = "step_limit"
            update["final_answer"] = (
                decision.answer
                or "I could not complete the request within the configured step limit."
            )
        return update

    async def _call_tool(self, state: _WorkflowState) -> dict[str, Any]:
        pending = state.get("pending_tool")
        if pending is None:
            return {}
        request = state["request"]
        execution = await self._mcp_router.execute(
            pending,
            allowed_tools=set(request.allowed_tools) & set(self._settings.allowed_tools),
            approval_token=request.approval_token,
        )
        message = {
            "role": "user",
            "content": (
                f"MCP tool result for {pending.name}: "
                f"{json.dumps(execution.model_dump(mode='json'), ensure_ascii=False)}"
            ),
        }
        return {
            "messages": [*state["messages"], message],
            "tool_executions": [*state["tool_executions"], execution],
            "pending_tool": None,
        }

    @staticmethod
    def _route_after_model(state: _WorkflowState) -> Literal["tool", "done"]:
        if state.get("pending_tool") is not None and state["steps"] < state["max_steps"]:
            return "tool"
        return "done"

    def _to_response(self, state: _WorkflowState) -> AssistantResponse:
        prompt = state["prompt"]
        cited_ids = set(state.get("cited_document_ids", []))
        all_citations = state.get("citations", [])
        citations = (
            [item for item in all_citations if item.document_id in cited_ids]
            if cited_ids
            else all_citations
        )
        finish_reason = state.get("finish_reason")
        if finish_reason is None:
            finish_reason = "step_limit" if state["steps"] >= state["max_steps"] else "error"
        return AssistantResponse(
            conversation_id=state["conversation_id"],
            answer=state.get(
                "final_answer",
                "I could not complete the request within the configured step limit.",
            ),
            citations=citations,
            tool_executions=state.get("tool_executions", []),
            finish_reason=finish_reason,
            steps=state["steps"],
            usage=state["usage"],
            version=VersionMetadata(
                service=self._settings.service_name,
                service_version=self._settings.service_version,
                release_id=self._settings.release_id,
                source_commit=self._settings.source_commit,
                model=state["model"],
                model_revision=self._settings.model_revision,
                prompt_name=prompt.name,
                prompt_version=prompt.version,
                index_version=self._settings.index_version,
                policy_version=self._settings.policy_version,
                environment=self._settings.environment,
                trace_id=state["trace_id"],
            ),
        )
