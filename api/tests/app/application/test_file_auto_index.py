import io

import pytest
from fastapi import UploadFile

from app.application.services.file_service import FileService
from core.config import get_settings


class DummyStorage:
    pass


@pytest.fixture(autouse=True)
def clear_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.mark.anyio
async def test_read_upload_text_for_indexing_keeps_file_pointer(monkeypatch) -> None:
    monkeypatch.setenv("RAG_AUTO_INDEX_UPLOADS", "true")
    monkeypatch.setenv("RAG_AUTO_INDEX_EXTENSIONS", ".txt")
    service = FileService(
        uow_factory=lambda: None,
        file_storage=DummyStorage(),
        knowledge_service=None,
    )
    upload = UploadFile(
        file=io.BytesIO("用于 RAG 自动索引的文本".encode("utf-8")),
        filename="note.txt",
        size=128,
    )
    upload.headers = {"content-type": "text/plain"}

    text = await service._read_upload_text_for_indexing(upload, size=128)

    assert "RAG 自动索引" in text
    assert upload.file.tell() == 0


@pytest.mark.anyio
async def test_read_upload_text_for_indexing_skips_disallowed_extension(monkeypatch) -> None:
    monkeypatch.setenv("RAG_AUTO_INDEX_UPLOADS", "true")
    monkeypatch.setenv("RAG_AUTO_INDEX_EXTENSIONS", ".md")
    service = FileService(
        uow_factory=lambda: None,
        file_storage=DummyStorage(),
        knowledge_service=None,
    )
    upload = UploadFile(
        file=io.BytesIO(b"hello"),
        filename="note.bin",
        size=5,
    )
    upload.headers = {"content-type": "application/octet-stream"}

    assert await service._read_upload_text_for_indexing(upload, size=5) is None
