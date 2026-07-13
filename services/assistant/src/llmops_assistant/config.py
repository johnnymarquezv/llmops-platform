"""Runtime configuration for the assistant service."""

from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class AssistantSettings(BaseSettings):
    """Environment-backed assistant settings.

    LiteLLM exposes an OpenAI-compatible ``/v1`` API, so the service uses the
    regular OpenAI client while keeping all model routing in LiteLLM.
    """

    model_config = SettingsConfigDict(
        env_prefix="LLMOPS_ASSISTANT_",
        env_file=".env",
        extra="ignore",
    )

    service_name: str = "llmops-assistant"
    service_version: str = "0.1.0"
    environment: str = "development"
    release_id: str = "local-unregistered"
    source_commit: str = "0000000000000000000000000000000000000000"
    model_revision: str = "configured-by-gateway"
    index_version: str | None = None
    policy_version: str = "assistant-policy-v1"
    bind_host: str = "0.0.0.0"
    bind_port: int = Field(default=8080, ge=1, le=65_535)
    api_key: str | None = Field(default=None, repr=False)

    litellm_base_url: str = "http://localhost:4000/v1"
    litellm_api_key: str = "local-development"
    default_model: str = "assistant-default"
    request_timeout_seconds: float = Field(default=60.0, gt=0.0, le=600.0)
    temperature: float = Field(default=0.1, ge=0.0, le=2.0)
    max_output_tokens: int = Field(default=1200, ge=64, le=32_768)
    max_steps: int = Field(default=4, ge=1, le=12)

    prompt_name: str = "assistant-system"
    prompt_label: str = "production"
    prompt_cache_ttl_seconds: int = Field(default=60, ge=0, le=3600)
    langfuse_enabled: bool = True

    qdrant_url: str | None = None
    qdrant_api_key: str | None = None
    qdrant_collection: str = "llmops-knowledge"
    embedding_model: str = "text-embedding-3-small"
    retrieval_top_k: int = Field(default=4, ge=1, le=20)

    knowledge_mcp_url: str | None = None
    tickets_mcp_url: str | None = None
    mcp_timeout_seconds: float = Field(default=20.0, gt=0.0, le=120.0)
    allowed_tools: list[str] = Field(default_factory=lambda: ["knowledge.search", "knowledge.get"])

    cors_origins: list[str] = Field(default_factory=list)
    otel_exporter_otlp_endpoint: str | None = None

    @model_validator(mode="after")
    def require_nonlocal_auth(self) -> "AssistantSettings":
        if self.environment.lower() in {"staging", "production"} and not self.api_key:
            raise ValueError("LLMOPS_ASSISTANT_API_KEY is required outside development")
        return self


@lru_cache
def get_settings() -> AssistantSettings:
    """Return a process-wide immutable-by-convention settings instance."""

    return AssistantSettings()
