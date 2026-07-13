"""Prompt registry contracts."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class PromptMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: str = Field(pattern="^(system|user|assistant)$")
    content: str = Field(min_length=1)


class PromptSpec(BaseModel):
    """Git-reviewed prompt synchronized to Langfuse."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(pattern=r"^[a-z0-9][a-z0-9._-]{1,119}$")
    version: str = Field(min_length=1, max_length=80)
    type: str = Field(default="chat", pattern="^(chat|text)$")
    labels: list[str] = Field(default_factory=lambda: ["development"])
    messages: list[PromptMessage] = Field(default_factory=list)
    template: str | None = None
    variables: list[str] = Field(default_factory=list)
    model_alias: str
    model_parameters: dict[str, Any] = Field(default_factory=dict)
    output_schema: dict[str, Any] | None = None
    fallback: str | None = None

    @model_validator(mode="after")
    def validate_prompt_body(self) -> "PromptSpec":
        if self.type == "chat" and not self.messages:
            raise ValueError("chat prompts require messages")
        if self.type == "text" and not self.template:
            raise ValueError("text prompts require a template")
        return self
