from llmops_mcp_tickets.approval import (
    ApprovalClaims,
    ApprovalError,
    ApprovalVerifier,
    encode_approval_token,
)
from llmops_mcp_tickets.server import TicketSettings, create_server
from llmops_mcp_tickets.store import FileTicketStore, TicketDraft


def test_approval_is_request_bound_and_idempotent(tmp_path) -> None:
    secret = "test-approval-secret-with-more-than-32-characters"
    draft = TicketDraft(
        title="Investigate model regression",
        description="The candidate failed its quality gate.",
        idempotency_key="release-123-regression",
    )
    claims = ApprovalClaims(
        action="ticket.create",
        request_hash=draft.request_hash,
        approver="release-manager",
        issued_at=100,
        expires_at=200,
    )
    token = encode_approval_token(claims, secret)
    verifier = ApprovalVerifier(secret, clock=lambda: 150)

    verified = verifier.verify(token, expected_request_hash=draft.request_hash)
    store = FileTicketStore(tmp_path / "tickets.jsonl")
    first, created = store.create(draft, approved_by=verified.approver)
    second, created_again = store.create(draft, approved_by=verified.approver)

    assert created is True
    assert created_again is False
    assert first.ticket_id == second.ticket_id


def test_approval_rejects_changed_request() -> None:
    secret = "test-approval-secret-with-more-than-32-characters"
    claims = ApprovalClaims(
        action="ticket.create",
        request_hash="a" * 64,
        approver="release-manager",
        expires_at=200,
    )
    token = encode_approval_token(claims, secret)

    try:
        ApprovalVerifier(secret, clock=lambda: 150).verify(
            token,
            expected_request_hash="b" * 64,
        )
    except ApprovalError as exc:
        assert "does not match" in str(exc)
    else:
        raise AssertionError("changed request unexpectedly passed approval")


def test_ticket_server_uses_container_port_contract(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("LLMOPS_TICKETS_PORT", raising=False)
    settings = TicketSettings.from_env()
    store = FileTicketStore(tmp_path / "tickets.jsonl")

    server = create_server(
        store=store,
        verifier=ApprovalVerifier("test-approval-secret-with-more-than-32-characters"),
        settings=settings,
    )

    assert settings.port == 8080
    assert server.name == "llmops-tickets"
