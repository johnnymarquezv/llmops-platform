"""Runtime configuration loaded from environment variables."""

from functools import lru_cache

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    service_name: str = "llmops-control-plane"
    environment: str = "local"
    log_level: str = "INFO"
    host: str = "0.0.0.0"
    port: int = 8080

    database_url: str = "sqlite+aiosqlite:///./llmops-control.db"
    redis_url: str = "redis://localhost:6379/0"
    evaluator_broker_url: str = "redis://localhost:6379/1"
    evaluator_result_backend: str = "redis://localhost:6379/2"
    evaluator_queue: str = "evaluations"
    bootstrap_admin_key: SecretStr = SecretStr("local-bootstrap-key-change-me-000000")
    auto_create_schema: bool = True

    litellm_url: str = "http://localhost:4000"
    litellm_master_key: SecretStr | None = None
    langfuse_host: str = "http://localhost:3000"
    langfuse_public_key: str | None = None
    langfuse_secret_key: SecretStr | None = None
    mlflow_tracking_uri: str = "http://localhost:5000"
    mlflow_tracking_token: SecretStr | None = None
    argo_server_url: str = "http://argo-server.argo.svc.cluster.local:2746"
    argo_namespace: str = "llmops"
    argo_token: SecretStr | None = None
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: SecretStr | None = None

    request_timeout_seconds: float = Field(default=15, gt=0, le=120)
    allowed_origins: list[str] = Field(default_factory=list)
    otel_exporter_otlp_endpoint: str | None = None

    @model_validator(mode="after")
    def validate_production_secrets(self) -> "Settings":
        bootstrap_key = self.bootstrap_admin_key.get_secret_value()
        if self.environment.lower() in {"production", "staging"} and (
            len(bootstrap_key) < 32 or "change-me" in bootstrap_key
        ):
            raise ValueError("BOOTSTRAP_ADMIN_KEY must be a strong external secret")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
