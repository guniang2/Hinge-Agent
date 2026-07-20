import base64
import hashlib
import hmac
import json
import logging
import os
import time
from typing import Optional, Tuple, BinaryIO, Callable, Dict, Any

from fastapi import UploadFile

from app.application.errors.exceptions import BadRequestError, NotFoundError
from app.application.services.knowledge_service import KnowledgeService
from app.domain.external.file_storage import FileStorage
from app.domain.models.audit_log import AuditLog
from app.domain.models.file import File
from app.domain.repositories.uow import IUnitOfWork
from core.config import get_settings

logger = logging.getLogger(__name__)


class FileService:
    """Hinge-Agent文件系统服务"""

    def __init__(
            self,
            uow_factory: Callable[[], IUnitOfWork],
            file_storage: FileStorage,
            knowledge_service: Optional[KnowledgeService] = None,
    ) -> None:
        """构造函数，完成文件服务的初始化"""
        self.file_storage = file_storage
        self.knowledge_service = knowledge_service
        self._uow_factory = uow_factory
        self._uow = uow_factory()

    async def _audit(
            self,
            owner_id: str,
            action: str,
            resource_id: str | None = None,
            status: str = "success",
            detail: Dict[str, Any] | None = None,
    ) -> None:
        """Write an audit log record and never fail the user operation."""
        try:
            uow = self._uow_factory()
            async with uow:
                await uow.audit.save(AuditLog(
                    owner_id=owner_id,
                    action=action,
                    resource_type="file",
                    resource_id=resource_id,
                    status=status,
                    detail=detail or {},
                ))
        except Exception:
            # 审计失败不能影响主链路，日志系统会记录数据库异常。
            pass

    @classmethod
    def _get_upload_size(cls, upload_file: UploadFile) -> int:
        """Return upload file size without consuming the stream."""
        if upload_file.size is not None:
            return int(upload_file.size)

        current_pos = upload_file.file.tell()
        upload_file.file.seek(0, 2)
        size = upload_file.file.tell()
        upload_file.file.seek(current_pos)
        return size

    @classmethod
    def _allowed_extensions(cls) -> set[str]:
        settings = get_settings()
        return {
            item.strip().lower()
            for item in settings.allowed_upload_extensions.split(",")
            if item.strip()
        }

    async def _validate_upload_file(self, upload_file: UploadFile) -> int:
        """Validate upload size and extension."""
        settings = get_settings()
        size = self._get_upload_size(upload_file)
        if settings.max_upload_file_size > 0 and size > settings.max_upload_file_size:
            raise BadRequestError(
                f"上传文件超过大小限制: {size} > {settings.max_upload_file_size} bytes"
            )

        _, extension = os.path.splitext(upload_file.filename or "")
        allowed_extensions = self._allowed_extensions()
        if allowed_extensions and extension.lower() not in allowed_extensions:
            raise BadRequestError(
                f"不允许上传该文件类型: {extension or '(no extension)'}"
            )
        return size

    @classmethod
    def _auto_index_extensions(cls) -> set[str]:
        settings = get_settings()
        return {
            item.strip().lower()
            for item in settings.rag_auto_index_extensions.split(",")
            if item.strip()
        }

    async def _read_upload_text_for_indexing(self, upload_file: UploadFile, size: int) -> Optional[str]:
        """Read a text copy for RAG indexing without consuming upload stream."""
        settings = get_settings()
        if not settings.rag_auto_index_uploads:
            return None
        if settings.rag_auto_index_max_file_size > 0 and size > settings.rag_auto_index_max_file_size:
            return None

        _, extension = os.path.splitext(upload_file.filename or "")
        extension = extension.lower()
        allowed_extensions = self._auto_index_extensions()
        if allowed_extensions and extension not in allowed_extensions:
            return None

        content_type = (upload_file.content_type or "").lower()
        if not content_type.startswith("text/") and extension not in allowed_extensions:
            return None

        current_pos = upload_file.file.tell()
        try:
            raw = upload_file.file.read(settings.rag_auto_index_max_file_size + 1)
            for encoding in ["utf-8", "utf-8-sig", "gb18030"]:
                try:
                    text = raw.decode(encoding).strip()
                    return text or None
                except UnicodeDecodeError:
                    continue
            return raw.decode("utf-8", errors="ignore").strip() or None
        finally:
            upload_file.file.seek(current_pos)

    async def _auto_index_uploaded_file(
            self,
            file: File,
            content: Optional[str],
            owner_id: str,
    ) -> None:
        """Index uploaded text file into the default file knowledge base."""
        if not content or not self.knowledge_service:
            return
        settings = get_settings()
        try:
            await self.knowledge_service.ingest_text(
                owner_id=owner_id,
                title=file.filename,
                content=content,
                knowledge_base_id=settings.rag_file_knowledge_base_id,
                source_uri=f"file://{file.id}",
                metadata={
                    "source": "uploaded_file",
                    "file_id": file.id,
                    "filename": file.filename,
                    "extension": file.extension,
                    "mime_type": file.mime_type,
                    "size": file.size,
                    "version": 1,
                },
            )
            await self._audit(
                owner_id=owner_id,
                action="file.auto_index_knowledge",
                resource_id=file.id,
                detail={"filename": file.filename, "knowledge_base_id": settings.rag_file_knowledge_base_id},
            )
        except Exception as e:
            logger.warning(f"文件[{file.id}]自动写入知识库失败: {str(e)}")
            await self._audit(
                owner_id=owner_id,
                action="file.auto_index_knowledge",
                resource_id=file.id,
                status="failed",
                detail={"filename": file.filename, "error": str(e)},
            )

    @classmethod
    def _b64encode(cls, data: bytes) -> str:
        return base64.urlsafe_b64encode(data).decode("utf-8").rstrip("=")

    @classmethod
    def _b64decode(cls, data: str) -> bytes:
        padding = "=" * (-len(data) % 4)
        return base64.urlsafe_b64decode(data + padding)

    @classmethod
    def _token_secret(cls) -> bytes:
        return get_settings().file_download_token_secret.encode("utf-8")

    async def upload_file(self, upload_file: UploadFile, owner_id: str = "local-user") -> File:
        """将传递的文件上传到腾讯云cos并记录上传数据"""
        size = await self._validate_upload_file(upload_file)
        indexable_text = await self._read_upload_text_for_indexing(upload_file, size)
        try:
            file = await self.file_storage.upload_file(upload_file=upload_file, owner_id=owner_id)
            await self._auto_index_uploaded_file(file, indexable_text, owner_id)
            await self._audit(
                owner_id=owner_id,
                action="file.upload",
                resource_id=file.id,
                detail={"filename": file.filename, "size": size, "extension": file.extension},
            )
            return file
        except Exception as e:
            await self._audit(
                owner_id=owner_id,
                action="file.upload",
                status="failed",
                detail={"filename": upload_file.filename, "size": size, "error": str(e)},
            )
            raise

    async def get_file_info(self, file_id: str, owner_id: str = "local-user") -> File:
        """根据传递的文件id获取文件信息"""
        async with self._uow:
            file = await self._uow.file.get_by_id(file_id, owner_id=owner_id)
        if not file:
            raise NotFoundError(f"该文件[{file_id}]不存在")
        return file

    async def download_file(self, file_id: str, owner_id: str = "local-user") -> Tuple[BinaryIO, File]:
        """根据传递的文件id下载文件"""
        try:
            result = await self.file_storage.download_file(file_id, owner_id=owner_id)
            await self._audit(owner_id=owner_id, action="file.download", resource_id=file_id)
            return result
        except Exception as e:
            await self._audit(
                owner_id=owner_id,
                action="file.download",
                resource_id=file_id,
                status="failed",
                detail={"error": str(e)},
            )
            raise

    async def create_download_token(self, file_id: str, owner_id: str = "local-user") -> Dict[str, Any]:
        """Create a short-lived signed download token."""
        file = await self.get_file_info(file_id, owner_id=owner_id)
        expires_at = int(time.time()) + get_settings().download_token_ttl_seconds
        payload = {
            "file_id": file.id,
            "owner_id": owner_id,
            "exp": expires_at,
        }
        payload_bytes = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        payload_part = self._b64encode(payload_bytes)
        signature = hmac.new(self._token_secret(), payload_part.encode("utf-8"), hashlib.sha256).digest()
        token = f"{payload_part}.{self._b64encode(signature)}"
        await self._audit(owner_id=owner_id, action="file.download_token", resource_id=file_id)
        return {
            "token": token,
            "expires_at": expires_at,
            "ttl_seconds": get_settings().download_token_ttl_seconds,
        }

    async def verify_download_token(self, file_id: str, token: str) -> str:
        """Verify signed download token and return owner_id."""
        try:
            payload_part, signature_part = token.split(".", 1)
            expected_signature = hmac.new(
                self._token_secret(),
                payload_part.encode("utf-8"),
                hashlib.sha256,
            ).digest()
            provided_signature = self._b64decode(signature_part)
            if not hmac.compare_digest(expected_signature, provided_signature):
                raise BadRequestError("下载链接签名无效")

            payload = json.loads(self._b64decode(payload_part).decode("utf-8"))
            if payload.get("file_id") != file_id:
                raise BadRequestError("下载链接文件不匹配")
            if int(payload.get("exp", 0)) < int(time.time()):
                raise BadRequestError("下载链接已过期")

            owner_id = str(payload.get("owner_id") or "")
            if not owner_id:
                raise BadRequestError("下载链接缺少资源归属信息")
            return owner_id
        except BadRequestError:
            raise
        except Exception:
            raise BadRequestError("下载链接无效")

    async def download_file_by_token(self, file_id: str, token: str) -> Tuple[BinaryIO, File]:
        """Download file using a short-lived signed token."""
        owner_id = await self.verify_download_token(file_id, token)
        try:
            result = await self.file_storage.download_file(file_id, owner_id=owner_id)
            await self._audit(owner_id=owner_id, action="file.signed_download", resource_id=file_id)
            return result
        except Exception as e:
            await self._audit(
                owner_id=owner_id,
                action="file.signed_download",
                resource_id=file_id,
                status="failed",
                detail={"error": str(e)},
            )
            raise
