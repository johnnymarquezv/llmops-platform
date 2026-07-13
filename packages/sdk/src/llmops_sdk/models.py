"""Lightweight SDK payload types with no runtime schema coupling."""

from __future__ import annotations

from typing import Any, NotRequired, TypedDict


class HealthResult(TypedDict, total=False):
    status: str
    service: str
    version: str
    dependencies: dict[str, Any]


class KeyCreateRequest(TypedDict):
    name: str
    scopes: list[str]
    expires_at: NotRequired[str]


class PromptSyncRequest(TypedDict):
    name: str
    content: str
    labels: list[str]
    metadata: dict[str, Any]


class FeedbackRequest(TypedDict):
    trace_id: str
    score: float
    name: str
    comment: NotRequired[str]
    metadata: dict[str, Any]


JSONValue = None | bool | int | float | str | list["JSONValue"] | dict[str, "JSONValue"]
