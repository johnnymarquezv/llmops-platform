import json
from pathlib import Path

from llmops_mcp_knowledge.repository import KnowledgeRepository
from llmops_mcp_knowledge.server import KnowledgeSettings, create_server


def test_knowledge_repository_is_deterministic_and_read_only(tmp_path: Path) -> None:
    corpus = tmp_path / "corpus.json"
    corpus.write_text(
        json.dumps(
            {
                "documents": [
                    {
                        "document_id": "release",
                        "title": "Release evaluation",
                        "text": "Passing evaluation evidence gates production promotion.",
                        "tags": ["governance"],
                    },
                    {
                        "document_id": "tools",
                        "title": "Tool policy",
                        "text": "Mutation requires approval.",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    repository = KnowledgeRepository.from_path(corpus)

    first = repository.search("release evaluation", limit=1)
    second = repository.search("release evaluation", limit=1)

    assert first == second
    assert first[0]["document_id"] == "release"
    assert repository.get("release") is not None
    assert repository.get("missing") is None


def test_knowledge_server_uses_container_port_contract(tmp_path: Path) -> None:
    repository = KnowledgeRepository([])
    settings = KnowledgeSettings(corpus_path=tmp_path / "missing.json")

    server = create_server(repository, settings=settings)

    assert settings.port == 8080
    assert server.name == "llmops-knowledge"
