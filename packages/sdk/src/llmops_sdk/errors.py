"""SDK exception hierarchy."""

from __future__ import annotations

from typing import Any


class LLMOpsError(RuntimeError):
    """Base exception for SDK failures."""


class TransportError(LLMOpsError):
    """The control plane could not be reached."""


class APIError(LLMOpsError):
    """The control plane returned a non-success response."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int,
        request_id: str | None = None,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.request_id = request_id
        self.details = details


class AuthenticationError(APIError):
    """Credentials were missing or rejected."""


class NotFoundError(APIError):
    """A requested control-plane resource does not exist."""


class ConflictError(APIError):
    """A mutation conflicted with current control-plane state."""
