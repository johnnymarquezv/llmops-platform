"""Read-only MCP tools over the curated knowledge corpus."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from mcp.server.fastmcp import FastMCP
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from llmops_mcp_knowledge.repository import KnowledgeRepository


def _default_corpus_path() -> Path:
    return Path(__file__).resolve().parents[5] / "data" / "knowledge" / "corpus.json"


class KnowledgeSettings(BaseSettings):
    """Knowledge server runtime settings."""

    model_config = SettingsConfigDict(env_prefix="LLMOPS_KNOWLEDGE_", extra="ignore")

    corpus_path: Path = Field(default_factory=_default_corpus_path)
    host: str = "0.0.0.0"
    port: int = Field(default=8080, ge=1, le=65_535)
    transport: Literal["stdio", "sse", "streamable-http"] = "streamable-http"
    max_results: int = Field(default=10, ge=1, le=50)


def create_server(
    repository: KnowledgeRepository | None = None,
    *,
    settings: KnowledgeSettings | None = None,
) -> FastMCP:
    """Build an MCP server with no mutating tools."""

    resolved = settings or KnowledgeSettings()
    repo = repository or KnowledgeRepository.from_path(resolved.corpus_path)
    server = FastMCP("llmops-knowledge", host=resolved.host, port=resolved.port)

    def search_knowledge(query: str, limit: int = 5) -> dict[str, Any]:
        """Search the approved corpus. This operation is strictly read-only."""

        normalized_limit = min(max(limit, 1), resolved.max_results)
        results = repo.search(query, limit=normalized_limit)
        return {
            "query": query,
            "count": len(results),
            "results": results,
            "read_only": True,
        }

    def get_document(document_id: str) -> dict[str, Any]:
        """Fetch one approved corpus document by stable identifier."""

        document = repo.get(document_id)
        return {
            "found": document is not None,
            "document": document.as_dict() if document is not None else None,
            "read_only": True,
        }

    server.tool()(search_knowledge)
    server.tool()(get_document)
    return server


settings = KnowledgeSettings()
mcp = create_server(settings=settings)


def main() -> None:
    """Run the configured MCP transport."""

    mcp.run(transport=settings.transport)


if __name__ == "__main__":
    main()
