"""Signed, request-bound approval tokens for ticket mutations."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any, Literal

from pydantic import BaseModel, Field


class ApprovalError(ValueError):
    """Raised when a side-effect approval is missing or invalid."""


class ApprovalClaims(BaseModel):
    """Claims signed by an external approval authority."""

    action: Literal["ticket.create"]
    request_hash: str = Field(min_length=64, max_length=64)
    approver: str = Field(min_length=1, max_length=200)
    expires_at: int
    issued_at: int | None = None
    nonce: str | None = Field(default=None, max_length=200)


def request_digest(payload: dict[str, Any]) -> str:
    """Hash a canonical mutation payload for request-bound authorization."""

    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def encode_approval_token(claims: ApprovalClaims, secret: str) -> str:
    """Encode claims for an approval service or local integration test."""

    body = json.dumps(
        claims.model_dump(exclude_none=True),
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    encoded_body = _b64encode(body)
    signature = hmac.new(secret.encode(), encoded_body.encode(), hashlib.sha256).digest()
    return f"{encoded_body}.{_b64encode(signature)}"


class ApprovalVerifier:
    """Verify token authenticity, expiry, action, and request binding."""

    def __init__(self, secret: str | None, *, clock: Any = time.time) -> None:
        self._secret = secret
        self._clock = clock

    @property
    def configured(self) -> bool:
        return bool(self._secret)

    def verify(self, token: str, *, expected_request_hash: str) -> ApprovalClaims:
        if not self._secret:
            raise ApprovalError("ticket approval verification is not configured")
        try:
            encoded_body, encoded_signature = token.split(".", maxsplit=1)
            supplied_signature = _b64decode(encoded_signature)
            expected_signature = hmac.new(
                self._secret.encode(),
                encoded_body.encode(),
                hashlib.sha256,
            ).digest()
            if not hmac.compare_digest(supplied_signature, expected_signature):
                raise ApprovalError("approval token signature is invalid")
            payload = json.loads(_b64decode(encoded_body))
            claims = ApprovalClaims.model_validate(payload)
        except ApprovalError:
            raise
        except Exception as exc:
            raise ApprovalError("approval token is malformed") from exc

        now = int(self._clock())
        if claims.expires_at <= now:
            raise ApprovalError("approval token has expired")
        if claims.issued_at is not None and claims.issued_at > now + 60:
            raise ApprovalError("approval token was issued in the future")
        if not hmac.compare_digest(claims.request_hash, expected_request_hash):
            raise ApprovalError("approval token does not match this ticket request")
        return claims


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(f"{value}{padding}")
