import secrets
from dataclasses import dataclass
from typing import Dict

from fastapi import Header, HTTPException, status

from core.config import get_settings


@dataclass(frozen=True)
class CurrentUser:
    """Authenticated principal used for resource ownership checks."""

    user_id: str


def _parse_api_keys(raw: str) -> Dict[str, str]:
    pairs: Dict[str, str] = {}
    for item in raw.split(","):
        item = item.strip()
        if not item or ":" not in item:
            continue
        user_id, token = item.split(":", 1)
        user_id = user_id.strip()
        token = token.strip()
        if user_id and token:
            pairs[user_id] = token
    return pairs


async def get_current_user(
        x_user_id: str | None = Header(default=None, alias="X-User-Id"),
        x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> CurrentUser:
    """Return the current user.

    In development/local mode auth is disabled by default and all resources are
    owned by settings.default_user_id. When auth_enabled=true, callers must pass
    X-User-Id and X-API-Key matching AUTH_API_KEYS.
    """
    settings = get_settings()
    if not settings.auth_enabled:
        return CurrentUser(user_id=x_user_id or settings.default_user_id)

    return authenticate_user_values(x_user_id, x_api_key)


def authenticate_user_values(user_id: str | None, api_key: str | None) -> CurrentUser:
    """Authenticate raw header/query values for HTTP or WebSocket callers."""
    settings = get_settings()
    if not settings.auth_enabled:
        return CurrentUser(user_id=user_id or settings.default_user_id)

    if not user_id or not api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="缺少认证信息",
        )

    expected_key = _parse_api_keys(settings.auth_api_keys).get(user_id)
    if not expected_key or not secrets.compare_digest(expected_key, api_key):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="认证失败或无权访问该资源",
        )

    return CurrentUser(user_id=user_id)
