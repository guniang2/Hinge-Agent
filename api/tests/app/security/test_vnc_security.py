import pytest

from app.application.errors.exceptions import BadRequestError
from app.application.services.session_service import SessionService
from app.domain.models.session import Session
from core.config import get_settings


class DummySessionRepository:
    async def get_by_id(self, session_id: str, owner_id: str | None = None) -> Session | None:
        if session_id == "session-1" and owner_id == "user-1":
            return Session(id="session-1", owner_id="user-1", sandbox_id="sandbox-1")
        return None


class DummyAuditRepository:
    async def save(self, audit_log):
        return None


class DummyUOW:
    def __init__(self):
        self.session = DummySessionRepository()
        self.audit = DummyAuditRepository()

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        return None


class DummySandbox:
    vnc_url = "ws://127.0.0.1:5901"

    @classmethod
    async def get(cls, sandbox_id: str):
        return cls() if sandbox_id == "sandbox-1" else None


class DummyRedisClient:
    def __init__(self):
        self.store = {}

    async def set(self, key, value, ex=None, nx=False):
        if nx and key in self.store:
            return False
        self.store[key] = value
        return True

    async def getdel(self, key):
        return self.store.pop(key, None)


class DummyRedis:
    def __init__(self):
        self.client = DummyRedisClient()


@pytest.fixture(autouse=True)
def clear_settings_cache(monkeypatch):
    dummy_redis = DummyRedis()
    monkeypatch.setattr(
        "app.application.services.session_service.get_redis",
        lambda: dummy_redis,
    )
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def make_service() -> SessionService:
    return SessionService(uow_factory=DummyUOW, sandbox_cls=DummySandbox)


@pytest.mark.anyio
async def test_vnc_token_round_trip(monkeypatch) -> None:
    monkeypatch.setenv("VNC_TOKEN_SECRET", "test-secret")
    monkeypatch.setenv("VNC_TOKEN_TTL_SECONDS", "60")
    service = make_service()

    token_data = await service.create_vnc_token("session-1", owner_id="user-1")
    owner_id = await service.verify_vnc_token("session-1", token_data["token"])

    assert owner_id == "user-1"

    with pytest.raises(BadRequestError):
        await service.verify_vnc_token("session-1", token_data["token"])


@pytest.mark.anyio
async def test_vnc_token_rejects_wrong_session(monkeypatch) -> None:
    monkeypatch.setenv("VNC_TOKEN_SECRET", "test-secret")
    service = make_service()

    token_data = await service.create_vnc_token("session-1", owner_id="user-1")

    with pytest.raises(BadRequestError):
        await service.verify_vnc_token("session-2", token_data["token"])
