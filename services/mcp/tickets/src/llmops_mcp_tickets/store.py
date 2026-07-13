"""Ticket models and an idempotent local backend."""

from __future__ import annotations

import json
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel, Field

from llmops_mcp_tickets.approval import request_digest


class TicketDraft(BaseModel):
    """Canonical fields covered by an approval."""

    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=1, max_length=20_000)
    severity: Literal["low", "medium", "high", "critical"] = "medium"
    idempotency_key: str = Field(min_length=8, max_length=200)

    @property
    def request_hash(self) -> str:
        return request_digest(
            {
                "title": self.title,
                "description": self.description,
                "severity": self.severity,
                "idempotency_key": self.idempotency_key,
            }
        )


class TicketRecord(TicketDraft):
    """Persisted ticket with approval audit metadata."""

    ticket_id: str
    status: Literal["open"] = "open"
    created_at: datetime
    approved_by: str


class TicketStore(Protocol):
    """Persistence boundary used by MCP tools."""

    def create(self, draft: TicketDraft, *, approved_by: str) -> tuple[TicketRecord, bool]:
        """Create or return an idempotent ticket and whether it was new."""

    def get(self, ticket_id: str) -> TicketRecord | None:
        """Return a ticket by identifier."""


class FileTicketStore:
    """Append-only JSONL store suitable for the reference server."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._by_id: dict[str, TicketRecord] = {}
        self._by_idempotency_key: dict[str, TicketRecord] = {}
        self._load()

    def _load(self) -> None:
        if not self._path.exists():
            return
        for line in self._path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = TicketRecord.model_validate_json(line)
            self._by_id[record.ticket_id] = record
            self._by_idempotency_key[record.idempotency_key] = record

    def create(self, draft: TicketDraft, *, approved_by: str) -> tuple[TicketRecord, bool]:
        with self._lock:
            existing = self._by_idempotency_key.get(draft.idempotency_key)
            if existing is not None:
                if existing.request_hash != draft.request_hash:
                    raise ValueError("idempotency key was already used for another request")
                return existing, False
            record = TicketRecord(
                **draft.model_dump(),
                ticket_id=f"TKT-{uuid.uuid4().hex[:12].upper()}",
                created_at=datetime.now(UTC),
                approved_by=approved_by,
            )
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record.model_dump(mode="json"), sort_keys=True))
                handle.write("\n")
            self._by_id[record.ticket_id] = record
            self._by_idempotency_key[record.idempotency_key] = record
            return record, True

    def get(self, ticket_id: str) -> TicketRecord | None:
        return self._by_id.get(ticket_id)
