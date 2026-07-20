import pytest
from fastapi import HTTPException, status

from app.interfaces.auth import _parse_api_keys, authenticate_user_values
from core.config import get_settings


@pytest.fixture(autouse=True)
def clear_settings_cache():
    """Keep env-driven settings isolated between tests."""
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_parse_api_keys_ignores_malformed_items() -> None:
    """Only user:token pairs should become usable credentials."""
    assert _parse_api_keys("alice:a-token, malformed, bob:b-token") == {
        "alice": "a-token",
        "bob": "b-token",
    }


def test_auth_disabled_uses_default_or_header_user(monkeypatch) -> None:
    """Local mode keeps the app usable without login infrastructure."""
    monkeypatch.delenv("AUTH_ENABLED", raising=False)
    monkeypatch.setenv("DEFAULT_USER_ID", "local-default")

    assert authenticate_user_values(None, None).user_id == "local-default"
    assert authenticate_user_values("alice", None).user_id == "alice"


def test_auth_enabled_accepts_matching_api_key(monkeypatch) -> None:
    """When enabled, user id and API key must match configured pairs."""
    monkeypatch.setenv("AUTH_ENABLED", "true")
    monkeypatch.setenv("AUTH_API_KEYS", "alice:a-token,bob:b-token")

    assert authenticate_user_values("alice", "a-token").user_id == "alice"


def test_auth_enabled_rejects_missing_or_wrong_api_key(monkeypatch) -> None:
    """Missing credentials return 401 and wrong credentials return 403."""
    monkeypatch.setenv("AUTH_ENABLED", "true")
    monkeypatch.setenv("AUTH_API_KEYS", "alice:a-token")

    with pytest.raises(HTTPException) as missing:
        authenticate_user_values(None, None)
    assert missing.value.status_code == status.HTTP_401_UNAUTHORIZED

    with pytest.raises(HTTPException) as wrong:
        authenticate_user_values("alice", "wrong-token")
    assert wrong.value.status_code == status.HTTP_403_FORBIDDEN
