"""MCP server whose only mutation requires signed human approval."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from mcp.server.fastmcp import FastMCP

from llmops_mcp_tickets.approval import ApprovalError, ApprovalVerifier
from llmops_mcp_tickets.store import FileTicketStore, TicketDraft, TicketStore


def _default_store_path() -> Path:
    return Path(__file__).resolve().parents[5] / ".artifacts" / "tickets.jsonl"


@dataclass(frozen=True, slots=True)
class TicketSettings:
    """Ticket server settings loaded without another runtime dependency."""

    store_path: Path
    approval_secret: str | None
    host: str
    port: int
    transport: Literal["stdio", "sse", "streamable-http"]

    @classmethod
    def from_env(cls) -> TicketSettings:
        raw_transport = os.getenv("LLMOPS_TICKETS_TRANSPORT", "streamable-http")
        transports = {"stdio", "sse", "streamable-http"}
        if raw_transport not in transports:
            raise ValueError(f"unsupported MCP transport: {raw_transport}")
        return cls(
            store_path=Path(os.getenv("LLMOPS_TICKETS_STORE_PATH", str(_default_store_path()))),
            approval_secret=os.getenv("LLMOPS_TICKETS_APPROVAL_SECRET"),
            host=os.getenv("LLMOPS_TICKETS_HOST", "0.0.0.0"),
            port=int(os.getenv("LLMOPS_TICKETS_PORT", "8080")),
            transport=raw_transport,  # type: ignore[arg-type]
        )


def create_server(
    *,
    store: TicketStore | None = None,
    verifier: ApprovalVerifier | None = None,
    settings: TicketSettings | None = None,
) -> FastMCP:
    """Build the approval-gated ticket MCP server."""

    resolved = settings or TicketSettings.from_env()
    ticket_store = store or FileTicketStore(resolved.store_path)
    approval_verifier = verifier or ApprovalVerifier(resolved.approval_secret)
    server = FastMCP("llmops-tickets", host=resolved.host, port=resolved.port)

    def preview_ticket(
        title: str,
        description: str,
        idempotency_key: str,
        severity: Literal["low", "medium", "high", "critical"] = "medium",
    ) -> dict[str, Any]:
        """Return the exact request hash an approval authority must sign."""

        draft = TicketDraft(
            title=title,
            description=description,
            severity=severity,
            idempotency_key=idempotency_key,
        )
        return {
            "action": "ticket.create",
            "request_hash": draft.request_hash,
            "approval_configured": approval_verifier.configured,
            "draft": draft.model_dump(mode="json"),
            "instructions": (
                "Obtain a signed approval token for this action and request_hash, "
                "then call create_ticket with the unchanged draft."
            ),
        }

    def create_ticket(
        title: str,
        description: str,
        approval_token: str,
        idempotency_key: str,
        severity: Literal["low", "medium", "high", "critical"] = "medium",
    ) -> dict[str, Any]:
        """Create a ticket only when approval is valid and request-bound."""

        draft = TicketDraft(
            title=title,
            description=description,
            severity=severity,
            idempotency_key=idempotency_key,
        )
        try:
            claims = approval_verifier.verify(
                approval_token,
                expected_request_hash=draft.request_hash,
            )
        except ApprovalError as exc:
            raise ValueError(str(exc)) from exc
        ticket, created = ticket_store.create(draft, approved_by=claims.approver)
        return {
            "created": created,
            "ticket": ticket.model_dump(mode="json"),
            "approval": {
                "approver": claims.approver,
                "request_hash": claims.request_hash,
            },
        }

    def get_ticket(ticket_id: str) -> dict[str, Any]:
        """Read an existing ticket without exposing approval tokens."""

        ticket = ticket_store.get(ticket_id)
        return {
            "found": ticket is not None,
            "ticket": ticket.model_dump(mode="json") if ticket is not None else None,
        }

    server.tool()(preview_ticket)
    server.tool()(create_ticket)
    server.tool()(get_ticket)
    return server


settings = TicketSettings.from_env()
mcp = create_server(settings=settings)


def main() -> None:
    """Run the configured MCP transport."""

    mcp.run(transport=settings.transport)


if __name__ == "__main__":
    main()
