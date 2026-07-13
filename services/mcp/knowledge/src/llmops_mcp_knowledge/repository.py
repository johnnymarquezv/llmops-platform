"""Deterministic local corpus search for the knowledge MCP server."""

from __future__ import annotations

import json
import math
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

_TOKEN_PATTERN = re.compile(r"[a-z0-9][a-z0-9_-]+")


@dataclass(frozen=True, slots=True)
class KnowledgeDocument:
    """One immutable corpus record."""

    document_id: str
    title: str
    text: str
    uri: str | None = None
    tags: tuple[str, ...] = ()
    version: str = "1"

    @classmethod
    def from_mapping(cls, payload: dict[str, Any]) -> KnowledgeDocument:
        document_id = str(payload.get("document_id") or payload.get("id") or "").strip()
        if not document_id:
            raise ValueError("knowledge document is missing document_id")
        return cls(
            document_id=document_id,
            title=str(payload.get("title") or document_id),
            text=str(payload.get("text") or payload.get("content") or ""),
            uri=str(payload["uri"]) if payload.get("uri") else None,
            tags=tuple(str(tag) for tag in payload.get("tags", [])),
            version=str(payload.get("version", "1")),
        )

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


class KnowledgeRepository:
    """In-memory, read-only index loaded from a versioned corpus file."""

    def __init__(self, documents: list[KnowledgeDocument]) -> None:
        self._documents = {document.document_id: document for document in documents}

    @classmethod
    def from_path(cls, path: Path) -> KnowledgeRepository:
        if not path.exists():
            return cls([])
        if path.suffix == ".jsonl":
            records = [
                json.loads(line)
                for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
        else:
            raw = json.loads(path.read_text(encoding="utf-8"))
            records = raw["documents"] if isinstance(raw, dict) else raw
        if not isinstance(records, list):
            raise ValueError("knowledge corpus must contain a list of documents")
        return cls(
            [
                KnowledgeDocument.from_mapping(record)
                for record in records
                if isinstance(record, dict)
            ]
        )

    def get(self, document_id: str) -> KnowledgeDocument | None:
        """Return a document by stable identifier."""

        return self._documents.get(document_id)

    def search(self, query: str, *, limit: int) -> list[dict[str, Any]]:
        """Rank documents by deterministic lexical overlap."""

        query_terms = self._tokens(query)
        if not query_terms:
            return []
        ranked: list[tuple[float, KnowledgeDocument]] = []
        for document in self._documents.values():
            title_terms = self._tokens(document.title)
            body_terms = self._tokens(f"{document.text} {' '.join(document.tags)}")
            title_matches = len(query_terms & title_terms)
            body_matches = len(query_terms & body_terms)
            if title_matches + body_matches == 0:
                continue
            length_penalty = math.sqrt(max(len(body_terms), 1))
            score = (title_matches * 3.0) + (body_matches / length_penalty)
            ranked.append((score, document))
        ranked.sort(key=lambda item: (-item[0], item[1].document_id))
        return [
            {
                **document.as_dict(),
                "score": round(score, 6),
                "snippet": self._snippet(document.text, query_terms),
            }
            for score, document in ranked[:limit]
        ]

    @staticmethod
    def _tokens(value: str) -> set[str]:
        return set(_TOKEN_PATTERN.findall(value.lower()))

    @classmethod
    def _snippet(cls, text: str, query_terms: set[str], *, length: int = 500) -> str:
        lowered = text.lower()
        positions = [lowered.find(term) for term in query_terms if lowered.find(term) >= 0]
        start = max(min(positions, default=0) - 80, 0)
        snippet = text[start : start + length].strip()
        if start > 0:
            snippet = f"…{snippet}"
        if start + length < len(text):
            snippet = f"{snippet}…"
        return snippet
