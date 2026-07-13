"""Compound-AI assistant service."""

from llmops_assistant.app import create_app
from llmops_assistant.models import AssistantRequest, AssistantResponse

__all__ = ["AssistantRequest", "AssistantResponse", "create_app"]
__version__ = "0.1.0"
