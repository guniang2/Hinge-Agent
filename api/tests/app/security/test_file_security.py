import io

import pytest
from fastapi import UploadFile

from app.application.errors.exceptions import BadRequestError
from app.application.services.file_service import FileService
from app.domain.models.file import File
from core.config import get_settings


class DummyFileRepository:
    async def get_by_id(self, file_id: str, owner_id: str | None = None) -> File | None:
        if file_id == "file-1" and owner_id == "user-1":
            return File(id="file-1", owner_id="user-1", filename="report.txt", key="k")
        return None


class DummyAuditRepository:
    async def save(self, audit_log):
        return None


class DummyUOW:
    def __init__(self):
        self.file = DummyFileRepository()
        self.audit = DummyAuditRepository()

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        return None


class DummyStorage:
    async def upload_file(self, upload_file: UploadFile, owner_id: str = "local-user") -> File:
        return File(id="file-1", owner_id=owner_id, filename=upload_file.filename or "", key="k")

    async def download_file(self, file_id: str, owner_id: str | None = None):
        return io.BytesIO(b"ok"), File(id=file_id, owner_id=owner_id or "", filename="report.txt", key="k", size=2)


@pytest.fixture(autouse=True)
def clear_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def make_service() -> FileService:
    return FileService(uow_factory=DummyUOW, file_storage=DummyStorage())


def make_upload(filename: str, content: bytes) -> UploadFile:
    return UploadFile(file=io.BytesIO(content), filename=filename, size=len(content))


@pytest.mark.anyio
async def test_upload_rejects_disallowed_extension(monkeypatch) -> None:
    monkeypatch.setenv("ALLOWED_UPLOAD_EXTENSIONS", ".txt,.md")
    service = make_service()

    with pytest.raises(BadRequestError):
        await service.upload_file(make_upload("payload.exe", b"x"), owner_id="user-1")


@pytest.mark.anyio
async def test_upload_rejects_large_file(monkeypatch) -> None:
    monkeypatch.setenv("MAX_UPLOAD_FILE_SIZE", "2")
    service = make_service()

    with pytest.raises(BadRequestError):
        await service.upload_file(make_upload("report.txt", b"abc"), owner_id="user-1")


@pytest.mark.anyio
async def test_download_token_round_trip(monkeypatch) -> None:
    monkeypatch.setenv("FILE_DOWNLOAD_TOKEN_SECRET", "test-secret")
    monkeypatch.setenv("DOWNLOAD_TOKEN_TTL_SECONDS", "60")
    service = make_service()

    token_data = await service.create_download_token("file-1", owner_id="user-1")
    owner_id = await service.verify_download_token("file-1", token_data["token"])

    assert owner_id == "user-1"


@pytest.mark.anyio
async def test_download_token_rejects_wrong_file(monkeypatch) -> None:
    monkeypatch.setenv("FILE_DOWNLOAD_TOKEN_SECRET", "test-secret")
    service = make_service()

    token_data = await service.create_download_token("file-1", owner_id="user-1")

    with pytest.raises(BadRequestError):
        await service.verify_download_token("file-2", token_data["token"])
