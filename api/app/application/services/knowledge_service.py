import os
from typing import Any, Callable, Dict, List, Optional

from fastapi import UploadFile

from app.application.errors.exceptions import BadRequestError, NotFoundError
from app.domain.external.embedding import EmbeddingProvider
from app.domain.external.query_rewriter import QueryRewriter
from app.domain.external.reranker import Reranker
from app.domain.external.vector_store import VectorStore
from app.domain.models.knowledge import KnowledgeSearchResult
from app.domain.repositories.uow import IUnitOfWork
from app.domain.services.skills.knowledge import KnowledgeSkill
from app.domain.services.skills.knowledge.chunking import ChunkingPolicy
from core.config import get_settings


class KnowledgeService:
    """Coordinates authenticated knowledge base operations."""

    _CHUNKING_RULES = {"fixed", "recursive", "structure"}

    def __init__(
            self,
            uow_factory: Callable[[], IUnitOfWork],
            embedding_provider: Optional[EmbeddingProvider] = None,
            vector_store: Optional[VectorStore] = None,
            reranker: Optional[Reranker] = None,
            query_rewriter: Optional[QueryRewriter] = None,
    ) -> None:
        self._uow_factory = uow_factory
        self._skill = KnowledgeSkill(
            uow_factory,
            embedding_provider=embedding_provider,
            vector_store=vector_store,
            reranker=reranker,
            query_rewriter=query_rewriter,
        )

    async def _assert_session_owner(self, session_id: Optional[str], owner_id: str) -> None:
        if not session_id:
            return
        uow = self._uow_factory()
        async with uow:
            session = await uow.session.get_by_id(session_id, owner_id=owner_id)
        if session is None:
            raise NotFoundError("会话不存在或无权访问该会话")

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
    def _knowledge_upload_extensions(cls) -> set[str]:
        settings = get_settings()
        return {
            item.strip().lower()
            for item in settings.rag_knowledge_upload_extensions.split(",")
            if item.strip()
        }

    @classmethod
    def _normalize_chunking_rule(cls, chunking_rule: Optional[str]) -> str:
        normalized = ChunkingPolicy.normalize_chunking_rule(chunking_rule)
        if normalized not in cls._CHUNKING_RULES:
            raise BadRequestError(f"不支持的切分规则: {chunking_rule}")
        return normalized

    @classmethod
    def _with_chunking_rule(
            cls,
            metadata: Optional[Dict[str, Any]],
            chunking_rule: Optional[str],
    ) -> tuple[Dict[str, Any], str]:
        normalized_rule = cls._normalize_chunking_rule(chunking_rule)
        merged_metadata = dict(metadata or {})
        merged_metadata["chunking_rule"] = normalized_rule
        return merged_metadata, normalized_rule

    async def _read_upload_text(self, upload_file: UploadFile, size: int) -> tuple[str, str]:
        """Validate and decode a knowledge upload as text."""
        settings = get_settings()
        filename = upload_file.filename or ""
        _, extension = os.path.splitext(filename)
        extension = extension.lower()
        allowed_extensions = self._knowledge_upload_extensions()
        content_type = (upload_file.content_type or "").lower()

        if settings.rag_knowledge_upload_max_file_size > 0 and size > settings.rag_knowledge_upload_max_file_size:
            raise BadRequestError(
                f"知识库文件超过大小限制: {size} > {settings.rag_knowledge_upload_max_file_size} bytes"
            )
        if allowed_extensions and extension not in allowed_extensions and not content_type.startswith("text/"):
            raise BadRequestError(f"不支持导入该知识库文件类型: {extension or content_type or '(unknown)'}")

        await upload_file.seek(0)
        raw = await upload_file.read(settings.rag_knowledge_upload_max_file_size + 1)
        await upload_file.seek(0)
        if settings.rag_knowledge_upload_max_file_size > 0 and len(raw) > settings.rag_knowledge_upload_max_file_size:
            raise BadRequestError("知识库文件超过大小限制")

        for encoding in ["utf-8", "utf-8-sig", "gb18030"]:
            try:
                text = raw.decode(encoding).strip()
                if text:
                    return text, encoding
                break
            except UnicodeDecodeError:
                continue

        fallback = raw.decode("utf-8", errors="ignore").strip()
        if not fallback:
            raise BadRequestError("知识库文件没有可索引文本内容")
        return fallback, "utf-8-ignore"

    async def ingest_text(
            self,
            owner_id: str,
            title: str,
            content: str,
            knowledge_base_id: str = "default",
            chunking_rule: Optional[str] = "structure",
            session_id: Optional[str] = None,
            source_uri: Optional[str] = None,
            metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Ingest a text document into the knowledge base."""
        await self._assert_session_owner(session_id, owner_id)
        metadata, _ = self._with_chunking_rule(metadata, chunking_rule)
        try:
            document, chunk_count, vector_indexed = await self._skill.ingest_text(
                owner_id=owner_id,
                title=title,
                content=content,
                knowledge_base_id=knowledge_base_id,
                session_id=session_id,
                source_uri=source_uri,
                metadata=metadata,
            )
        except ValueError as e:
            raise BadRequestError(str(e))

        return {
            "document": document,
            "chunk_count": chunk_count,
            "vector_indexed": vector_indexed,
        }

    async def ingest_file(
            self,
            owner_id: str,
            upload_file: UploadFile,
            knowledge_base_id: str = "default",
            title: Optional[str] = None,
            chunking_rule: Optional[str] = "structure",
            session_id: Optional[str] = None,
            source_uri: Optional[str] = None,
            metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Ingest an uploaded text-like file into the knowledge base."""
        filename = (upload_file.filename or "untitled").strip() or "untitled"
        _, extension = os.path.splitext(filename)
        size = self._get_upload_size(upload_file)
        content, encoding = await self._read_upload_text(upload_file, size)
        normalized_session_id = (session_id or "").strip() or None
        normalized_source_uri = (source_uri or "").strip() or f"knowledge-upload://{filename}"
        metadata_with_rule, normalized_rule = self._with_chunking_rule(metadata, chunking_rule)
        file_metadata = {
            **metadata_with_rule,
            "source": "knowledge_upload",
            "filename": filename,
            "extension": extension.lower(),
            "mime_type": upload_file.content_type,
            "size": size,
            "encoding": encoding,
        }
        return await self.ingest_text(
            owner_id=owner_id,
            title=(title or filename).strip() or filename,
            content=content,
            knowledge_base_id=knowledge_base_id,
            chunking_rule=normalized_rule,
            session_id=normalized_session_id,
            source_uri=normalized_source_uri,
            metadata=file_metadata,
        )

    async def list_documents(
            self,
            owner_id: str,
            knowledge_base_id: Optional[str] = None,
            status: Optional[str] = None,
            limit: int = 50,
            offset: int = 0,
    ) -> Dict[str, Any]:
        """List knowledge documents for management UI."""
        uow = self._uow_factory()
        async with uow:
            documents, total = await uow.knowledge.list_documents(
                owner_id=owner_id,
                knowledge_base_id=knowledge_base_id,
                status=status,
                limit=limit,
                offset=offset,
            )
        return {"documents": documents, "total": total, "limit": limit, "offset": offset}

    async def get_document_detail(self, owner_id: str, document_id: str) -> Dict[str, Any]:
        """Fetch a document with its chunks and recent index tasks."""
        uow = self._uow_factory()
        async with uow:
            document = await uow.knowledge.get_document(document_id, owner_id=owner_id)
            if document is None:
                raise NotFoundError("知识文档不存在")
            chunks = await uow.knowledge.get_chunks_by_document_id(document_id, owner_id=owner_id)
            index_tasks, _ = await uow.knowledge.list_index_tasks(
                owner_id=owner_id,
                document_id=document_id,
                limit=20,
                offset=0,
            )
        return {"document": document, "chunks": chunks, "index_tasks": index_tasks}

    async def list_index_tasks(
            self,
            owner_id: str,
            document_id: Optional[str] = None,
            limit: int = 50,
            offset: int = 0,
    ) -> Dict[str, Any]:
        """List recent knowledge index tasks."""
        uow = self._uow_factory()
        async with uow:
            tasks, total = await uow.knowledge.list_index_tasks(
                owner_id=owner_id,
                document_id=document_id,
                limit=limit,
                offset=offset,
            )
        return {"tasks": tasks, "total": total, "limit": limit, "offset": offset}

    async def search(
            self,
            owner_id: str,
            query: str,
            knowledge_base_id: Optional[str] = "default",
            session_id: Optional[str] = None,
            include_session: bool = True,
            top_k: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Search knowledge visible to the current user."""
        await self._assert_session_owner(session_id, owner_id)
        results: list[KnowledgeSearchResult] = await self._skill.search(
            query=query,
            owner_id=owner_id,
            knowledge_base_id=knowledge_base_id,
            session_id=session_id,
            include_session=include_session,
            top_k=top_k,
        )
        return self._skill.format_search_payload(results)

    async def evaluate(
            self,
            owner_id: str,
            cases: List[Dict[str, Any]],
            knowledge_base_id: Optional[str] = "default",
            session_id: Optional[str] = None,
            include_session: bool = True,
            top_k: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Run a retrieval/citation eval set against the current RAG pipeline."""
        await self._assert_session_owner(session_id, owner_id)
        return await self._skill.evaluate(
            owner_id=owner_id,
            cases=cases,
            knowledge_base_id=knowledge_base_id,
            session_id=session_id,
            include_session=include_session,
            top_k=top_k,
        )

    async def delete_document(self, owner_id: str, document_id: str) -> Dict[str, Any]:
        """Delete a knowledge document."""
        try:
            document = await self._skill.delete_document(document_id, owner_id=owner_id)
        except ValueError as e:
            raise NotFoundError(str(e))
        return {"document": document}

    async def reindex_document_vectors(self, owner_id: str, document_id: str) -> Dict[str, Any]:
        """Rebuild Milvus vectors for a knowledge document."""
        try:
            document, chunk_count, vector_indexed = await self._skill.reindex_document_vectors(
                document_id=document_id,
                owner_id=owner_id,
            )
        except ValueError as e:
            raise BadRequestError(str(e))
        return {
            "document": document,
            "chunk_count": chunk_count,
            "vector_indexed": vector_indexed,
        }
