"""Celery evaluator worker configuration."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class EvaluatorSettings(BaseSettings):
    """Environment-backed worker settings."""

    model_config = SettingsConfigDict(
        env_prefix="LLMOPS_EVALUATOR_",
        env_file=".env",
        extra="ignore",
    )

    broker_url: str = "redis://localhost:6379/1"
    result_backend: str = "redis://localhost:6379/2"
    queue: str = "evaluations"
    concurrency: int = Field(default=2, ge=1, le=64)
    task_soft_time_limit_seconds: int = Field(default=900, ge=30)
    task_time_limit_seconds: int = Field(default=960, ge=60)
    langfuse_enabled: bool = True


@lru_cache
def get_settings() -> EvaluatorSettings:
    return EvaluatorSettings()
