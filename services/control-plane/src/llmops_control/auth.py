"""API-key issuance, hashing, authentication, and scope enforcement."""

import hmac
import secrets
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import Depends, HTTPException, Request, status
from llmops_contracts.auth import APIKeyScope, Principal
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from llmops_control.config import Settings, get_settings
from llmops_control.db import get_session
from llmops_control.models import DEFAULT_ORGANIZATION_ID, APIKey

hasher = PasswordHasher()
BOOTSTRAP_KEY_ID = UUID("00000000-0000-0000-0000-000000000002")


def generate_api_key() -> tuple[str, str]:
    prefix = secrets.token_hex(6)
    secret = secrets.token_urlsafe(32)
    return f"llmops_{prefix}_{secret}", f"llmops_{prefix}"


def hash_api_key(raw_key: str) -> str:
    return hasher.hash(raw_key)


def verify_api_key(hash_value: str, raw_key: str) -> bool:
    try:
        return hasher.verify(hash_value, raw_key)
    except (InvalidHashError, VerifyMismatchError):
        return False


def extract_api_key(request: Request) -> str:
    header_key = request.headers.get("x-api-key")
    authorization = request.headers.get("authorization", "")
    if header_key:
        return header_key
    if authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="API key required",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def authenticate(
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> Principal:
    raw_key = extract_api_key(request)
    bootstrap_key = settings.bootstrap_admin_key.get_secret_value()
    if hmac.compare_digest(raw_key, bootstrap_key):
        return Principal(
            key_id=BOOTSTRAP_KEY_ID,
            organization_id=DEFAULT_ORGANIZATION_ID,
            name="bootstrap-admin",
            scopes=frozenset({APIKeyScope.ADMIN}),
        )

    parts = raw_key.split("_", maxsplit=2)
    if len(parts) != 3 or parts[0] != "llmops":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")
    prefix = "_".join(parts[:2])
    record = await session.scalar(select(APIKey).where(APIKey.key_prefix == prefix))
    if (
        record is None
        or record.revoked_at is not None
        or not verify_api_key(record.key_hash, raw_key)
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")

    now = datetime.now(UTC)
    expires_at = record.expires_at
    if expires_at is not None and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at is not None and expires_at <= now:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Expired API key")

    record.last_used_at = now
    await session.commit()
    return Principal(
        key_id=record.id,
        organization_id=record.organization_id,
        name=record.name,
        scopes=frozenset(APIKeyScope(scope) for scope in record.scopes),
    )


def require_scope(scope: APIKeyScope) -> Callable[..., Awaitable[Principal]]:
    async def dependency(principal: Principal = Depends(authenticate)) -> Principal:
        if not principal.can(scope):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing required scope: {scope}",
            )
        return principal

    return dependency
