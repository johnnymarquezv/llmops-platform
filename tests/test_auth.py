from llmops_contracts.auth import APIKeyScope, Principal
from llmops_control.auth import generate_api_key, hash_api_key, verify_api_key
from llmops_control.models import DEFAULT_ORGANIZATION_ID


def test_api_key_is_one_way_hashed() -> None:
    key, prefix = generate_api_key()
    digest = hash_api_key(key)

    assert key.startswith(f"{prefix}_")
    assert key not in digest
    assert verify_api_key(digest, key)
    assert not verify_api_key(digest, f"{key}invalid")


def test_admin_scope_implies_every_scope() -> None:
    principal = Principal(
        key_id=DEFAULT_ORGANIZATION_ID,
        organization_id=DEFAULT_ORGANIZATION_ID,
        name="admin",
        scopes=frozenset({APIKeyScope.ADMIN}),
    )

    assert principal.can(APIKeyScope.PROMPTS_WRITE)
    assert principal.can(APIKeyScope.RELEASES_WRITE)
