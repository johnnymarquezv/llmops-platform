FROM ghcr.io/astral-sh/uv:0.11.28@sha256:0f36cb9361a3346885ca3677e3767016687b5a170c1a6b88465ec14aefec90aa AS uv

FROM python:3.12.13-slim-bookworm@sha256:8a7e7cc04fd3e2bd787f7f24e22d5d119aa590d429b50c95dfe12b3abe52f48b AS runtime

ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1

RUN groupadd --gid 10001 llmops \
    && useradd --uid 10001 --gid llmops --create-home llmops

WORKDIR /app
COPY --from=uv /uv /uvx /usr/local/bin/
COPY pyproject.toml uv.lock ./
COPY packages ./packages
COPY services ./services
RUN uv sync --frozen --no-dev --all-packages \
    && chown -R llmops:llmops /app

USER 10001:10001

FROM runtime AS control-plane
EXPOSE 8080
CMD ["llmops-control-plane"]

FROM runtime AS assistant
EXPOSE 8080
CMD ["llmops-assistant"]

FROM runtime AS evaluator
CMD ["llmops-evaluator"]

FROM runtime AS evaluator-ragas
RUN uv sync --frozen --no-dev --package llmops-evaluator --extra ragas
CMD ["python", "-c", "import ragas; print(ragas.__version__)"]

FROM runtime AS evaluator-garak
RUN uv sync --frozen --no-dev --package llmops-evaluator --extra garak
CMD ["python", "-m", "garak"]

FROM runtime AS trainer
COPY pipelines/training ./pipelines/training
COPY config/training ./config/training
RUN uv sync --frozen --no-dev --all-packages --group training
CMD ["python", "pipelines/training/train.py", "--config", "config/training/sft.yaml"]

FROM runtime AS mlflow
RUN uv sync --frozen --no-dev --all-packages --group mlflow-server
CMD ["mlflow", "server", "--host", "0.0.0.0", "--port", "5000"]

FROM runtime AS mock-provider
EXPOSE 8080
CMD ["llmops-mock-provider"]

FROM runtime AS mcp-knowledge
EXPOSE 8080
CMD ["llmops-mcp-knowledge"]

FROM runtime AS mcp-tickets
EXPOSE 8080
CMD ["llmops-mcp-tickets"]
