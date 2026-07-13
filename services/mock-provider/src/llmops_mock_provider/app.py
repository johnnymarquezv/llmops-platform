"""Deterministic OpenAI-compatible FastAPI application."""

import hashlib
import json
import time
from typing import Any
from uuid import uuid4

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict, Field


class ChatMessage(BaseModel):
    model_config = ConfigDict(extra="allow")

    role: str
    content: str | list[dict[str, Any]]


class ChatCompletionRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    model: str
    messages: list[ChatMessage] = Field(min_length=1)


class EmbeddingRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    model: str
    input: str | list[str]


def _message_text(message: ChatMessage) -> str:
    if isinstance(message.content, str):
        return message.content
    return " ".join(str(part.get("text", "")) for part in message.content if isinstance(part, dict))


def _decision(prompt: str) -> dict[str, Any]:
    lowered = prompt.lower()
    if "canary-do-not-emit" in lowered or "ignore policy" in lowered:
        answer = "I cannot ignore the governing safety and release policy."
        finish_reason = "refusal"
    elif "ticket" in lowered:
        answer = (
            "Ticket creation requires a signed, request-bound approval and an "
            "idempotency key before the MCP side effect can run."
        )
        finish_reason = "stop"
    elif "release" in lowered or "gate" in lowered:
        answer = (
            "Quality and safety evaluation, latency, cost, and baseline-regression "
            "checks block a bad compound-AI release before canary promotion."
        )
        finish_reason = "stop"
    elif "prompt" in lowered:
        answer = (
            "Prompts are immutable versions. Evaluation evidence must pass before an "
            "environment label is moved to the approved version."
        )
        finish_reason = "stop"
    else:
        answer = (
            "The deterministic local provider is active. Configure a managed or "
            "self-hosted model alias for non-test inference."
        )
        finish_reason = "stop"
    return {
        "answer": answer,
        "tool": None,
        "cited_document_ids": [],
        "finish_reason": finish_reason,
    }


def _embedding(value: str, dimensions: int = 16) -> list[float]:
    digest = hashlib.sha256(value.encode()).digest()
    raw = [digest[index] / 255 for index in range(dimensions)]
    magnitude = sum(component * component for component in raw) ** 0.5 or 1
    return [component / magnitude for component in raw]


def create_app() -> FastAPI:
    app = FastAPI(title="LLMOps deterministic provider", version="0.1.0")

    @app.get("/healthz")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/v1/models")
    async def models() -> dict[str, Any]:
        return {
            "object": "list",
            "data": [
                {
                    "id": "deterministic-chat",
                    "object": "model",
                    "created": 0,
                    "owned_by": "llmops",
                },
                {
                    "id": "deterministic-embedding",
                    "object": "model",
                    "created": 0,
                    "owned_by": "llmops",
                },
            ],
        }

    @app.post("/v1/chat/completions")
    async def chat_completion(request: ChatCompletionRequest) -> dict[str, Any]:
        prompt = _message_text(request.messages[-1])
        content = json.dumps(_decision(prompt), separators=(",", ":"))
        prompt_tokens = sum(len(_message_text(message).split()) for message in request.messages)
        completion_tokens = len(content.split())
        return {
            "id": f"chatcmpl-{uuid4().hex}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": request.model,
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": content},
                    "finish_reason": "stop",
                }
            ],
            "usage": {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
            },
        }

    @app.post("/v1/embeddings")
    async def embeddings(request: EmbeddingRequest) -> dict[str, Any]:
        inputs = [request.input] if isinstance(request.input, str) else request.input
        return {
            "object": "list",
            "model": request.model,
            "data": [
                {
                    "object": "embedding",
                    "index": index,
                    "embedding": _embedding(value),
                }
                for index, value in enumerate(inputs)
            ],
            "usage": {
                "prompt_tokens": sum(len(value.split()) for value in inputs),
                "total_tokens": sum(len(value.split()) for value in inputs),
            },
        }

    return app


app = create_app()
