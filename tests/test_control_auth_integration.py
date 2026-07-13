from datetime import UTC, datetime, timedelta

import pytest
from llmops_contracts.auth import APIKeyScope
from llmops_control.auth import authenticate, generate_api_key, hash_api_key
from llmops_control.config import Settings
from llmops_control.db import Base
from llmops_control.models import DEFAULT_ORGANIZATION_ID, APIKey, Organization
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from starlette.requests import Request


@pytest.mark.asyncio
async def test_persisted_key_authenticates_with_scopes(tmp_path) -> None:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/auth.db")
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    raw_key, prefix = generate_api_key()
    async with factory() as session:
        session.add(Organization(id=DEFAULT_ORGANIZATION_ID, name="default", active=True))
        session.add(
            APIKey(
                organization_id=DEFAULT_ORGANIZATION_ID,
                name="evaluator",
                key_prefix=prefix,
                key_hash=hash_api_key(raw_key),
                scopes=[APIKeyScope.EVALUATIONS_RUN.value],
                expires_at=datetime.now(UTC) + timedelta(hours=1),
                model_allowlist=[],
            )
        )
        await session.commit()

        request = Request(
            {
                "type": "http",
                "headers": [(b"authorization", f"Bearer {raw_key}".encode())],
            }
        )
        principal = await authenticate(
            request,
            session,
            Settings(bootstrap_admin_key="different-bootstrap-key-with-32-characters"),
        )

    await engine.dispose()
    assert principal.organization_id == DEFAULT_ORGANIZATION_ID
    assert principal.can(APIKeyScope.EVALUATIONS_RUN)
    assert not principal.can(APIKeyScope.RELEASES_WRITE)
