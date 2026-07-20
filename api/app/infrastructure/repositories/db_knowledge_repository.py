import re
from typing import List, Optional, Tuple

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models.knowledge import KnowledgeChunk, KnowledgeDocument, KnowledgeIndexTask, KnowledgeSearchResult
from app.domain.repositories.knowledge_repository import KnowledgeRepository
from app.infrastructure.models import KnowledgeChunkModel, KnowledgeDocumentModel, KnowledgeIndexTaskModel


class DBKnowledgeRepository(KnowledgeRepository):
    """Database implementation of the knowledge repository."""

    _STOP_WORDS = {
        "的", "了", "是", "和", "与", "或", "在", "中", "有", "无",
        "吗", "呢", "吧", "我", "你", "他", "她", "它", "这", "那",
        "一", "个", "上", "下",
    }

    def __init__(self, db_session: AsyncSession) -> None:
        self.db_session = db_session

    @classmethod
    def _tokenize(cls, query: str) -> List[str]:
        """Tokenize mixed Chinese/English text for lightweight lexical retrieval."""
        tokens = re.findall(r"[a-zA-Z0-9_]{2,}|[\u4e00-\u9fff]", (query or "").lower())
        terms: List[str] = []
        seen = set()
        for token in tokens:
            if token in cls._STOP_WORDS or token in seen:
                continue
            seen.add(token)
            terms.append(token)
        return terms[:24]

    @classmethod
    def _score(cls, query: str, terms: List[str], title: str, content: str) -> float:
        """Score a candidate chunk with exact-query and token frequency signals."""
        query_norm = (query or "").strip().lower()
        title_norm = (title or "").lower()
        content_norm = (content or "").lower()
        score = 0.0

        if query_norm and query_norm in content_norm:
            score += 8.0
        if query_norm and query_norm in title_norm:
            score += 4.0

        for term in terms:
            score += min(content_norm.count(term), 8) * 1.0
            score += min(title_norm.count(term), 4) * 2.0

        return score / max(len(terms), 1)

    async def save_document(self, document: KnowledgeDocument) -> None:
        stmt = select(KnowledgeDocumentModel).where(KnowledgeDocumentModel.id == document.id)
        result = await self.db_session.execute(stmt)
        record = result.scalar_one_or_none()
        if record is None:
            self.db_session.add(KnowledgeDocumentModel.from_domain(document))
            return
        record.update_from_domain(document)

    async def save_chunks(self, chunks: List[KnowledgeChunk]) -> None:
        for chunk in chunks:
            stmt = select(KnowledgeChunkModel).where(KnowledgeChunkModel.id == chunk.id)
            result = await self.db_session.execute(stmt)
            record = result.scalar_one_or_none()
            if record is None:
                self.db_session.add(KnowledgeChunkModel.from_domain(chunk))
            else:
                record.update_from_domain(chunk)

    async def save_index_task(self, task: KnowledgeIndexTask) -> None:
        stmt = select(KnowledgeIndexTaskModel).where(KnowledgeIndexTaskModel.id == task.id)
        result = await self.db_session.execute(stmt)
        record = result.scalar_one_or_none()
        if record is None:
            self.db_session.add(KnowledgeIndexTaskModel.from_domain(task))
        else:
            record.update_from_domain(task)

    async def list_index_tasks(
            self,
            owner_id: str,
            document_id: Optional[str] = None,
            limit: int = 50,
            offset: int = 0,
    ) -> Tuple[List[KnowledgeIndexTask], int]:
        stmt = select(KnowledgeIndexTaskModel).where(KnowledgeIndexTaskModel.owner_id == owner_id)
        count_stmt = select(func.count()).select_from(KnowledgeIndexTaskModel).where(
            KnowledgeIndexTaskModel.owner_id == owner_id
        )
        if document_id:
            stmt = stmt.where(KnowledgeIndexTaskModel.document_id == document_id)
            count_stmt = count_stmt.where(KnowledgeIndexTaskModel.document_id == document_id)

        total = (await self.db_session.execute(count_stmt)).scalar_one()
        result = await self.db_session.execute(
            stmt.order_by(KnowledgeIndexTaskModel.created_at.desc())
            .offset(max(offset, 0))
            .limit(max(1, min(limit, 200)))
        )
        return [record.to_domain() for record in result.scalars().all()], total

    async def list_documents(
            self,
            owner_id: str,
            knowledge_base_id: Optional[str] = None,
            status: Optional[str] = None,
            limit: int = 50,
            offset: int = 0,
    ) -> Tuple[List[KnowledgeDocument], int]:
        stmt = select(KnowledgeDocumentModel).where(KnowledgeDocumentModel.owner_id == owner_id)
        count_stmt = select(func.count()).select_from(KnowledgeDocumentModel).where(
            KnowledgeDocumentModel.owner_id == owner_id
        )
        if knowledge_base_id:
            stmt = stmt.where(KnowledgeDocumentModel.knowledge_base_id == knowledge_base_id)
            count_stmt = count_stmt.where(KnowledgeDocumentModel.knowledge_base_id == knowledge_base_id)
        if status:
            stmt = stmt.where(KnowledgeDocumentModel.status == status)
            count_stmt = count_stmt.where(KnowledgeDocumentModel.status == status)

        total = (await self.db_session.execute(count_stmt)).scalar_one()
        result = await self.db_session.execute(
            stmt.order_by(KnowledgeDocumentModel.updated_at.desc())
            .offset(max(offset, 0))
            .limit(max(1, min(limit, 200)))
        )
        return [record.to_domain() for record in result.scalars().all()], total

    async def get_document(
            self,
            document_id: str,
            owner_id: Optional[str] = None,
    ) -> Optional[KnowledgeDocument]:
        stmt = select(KnowledgeDocumentModel).where(KnowledgeDocumentModel.id == document_id)
        if owner_id is not None:
            stmt = stmt.where(KnowledgeDocumentModel.owner_id == owner_id)
        result = await self.db_session.execute(stmt)
        record = result.scalar_one_or_none()
        return record.to_domain() if record is not None else None

    async def get_chunks_by_document_id(
            self,
            document_id: str,
            owner_id: Optional[str] = None,
    ) -> List[KnowledgeChunk]:
        stmt = (
            select(KnowledgeChunkModel)
            .where(KnowledgeChunkModel.document_id == document_id)
            .order_by(KnowledgeChunkModel.chunk_index.asc())
        )
        if owner_id is not None:
            stmt = stmt.where(KnowledgeChunkModel.owner_id == owner_id)
        result = await self.db_session.execute(stmt)
        return [record.to_domain() for record in result.scalars().all()]

    async def delete_document(
            self,
            document_id: str,
            owner_id: Optional[str] = None,
    ) -> Optional[KnowledgeDocument]:
        document = await self.get_document(document_id, owner_id=owner_id)
        if document is None:
            return None

        chunks_stmt = delete(KnowledgeChunkModel).where(KnowledgeChunkModel.document_id == document_id)
        document_stmt = delete(KnowledgeDocumentModel).where(KnowledgeDocumentModel.id == document_id)
        if owner_id is not None:
            chunks_stmt = chunks_stmt.where(KnowledgeChunkModel.owner_id == owner_id)
            document_stmt = document_stmt.where(KnowledgeDocumentModel.owner_id == owner_id)
        await self.db_session.execute(chunks_stmt)
        await self.db_session.execute(document_stmt)
        return document

    async def search(
            self,
            query: str,
            owner_id: str,
            knowledge_base_id: Optional[str] = None,
            session_id: Optional[str] = None,
            include_session: bool = True,
            top_k: int = 5,
    ) -> List[KnowledgeSearchResult]:
        terms = self._tokenize(query)
        if not terms:
            return []

        stmt = (
            select(KnowledgeChunkModel, KnowledgeDocumentModel)
            .join(
                KnowledgeDocumentModel,
                KnowledgeDocumentModel.id == KnowledgeChunkModel.document_id,
            )
            .where(KnowledgeChunkModel.owner_id == owner_id)
        )
        if knowledge_base_id:
            stmt = stmt.where(KnowledgeChunkModel.knowledge_base_id == knowledge_base_id)
        if session_id is not None:
            if include_session:
                stmt = stmt.where(or_(
                    KnowledgeChunkModel.session_id.is_(None),
                    KnowledgeChunkModel.session_id == session_id,
                ))
            else:
                stmt = stmt.where(KnowledgeChunkModel.session_id == session_id)
        else:
            stmt = stmt.where(KnowledgeChunkModel.session_id.is_(None))

        like_filters = []
        for term in terms[:12]:
            pattern = f"%{term}%"
            like_filters.extend([
                KnowledgeChunkModel.content.ilike(pattern),
                KnowledgeDocumentModel.title.ilike(pattern),
            ])
        stmt = stmt.where(or_(*like_filters)).limit(max(top_k * 30, 100))

        result = await self.db_session.execute(stmt)
        scored_results: List[KnowledgeSearchResult] = []
        for chunk, document in result.all():
            score = self._score(query, terms, document.title, chunk.content)
            if score <= 0:
                continue
            scored_results.append(KnowledgeSearchResult(
                document_id=document.id,
                chunk_id=chunk.id,
                title=document.title,
                content=chunk.content,
                score=round(score, 4),
                chunk_index=chunk.chunk_index,
                source_uri=document.source_uri,
                knowledge_base_id=chunk.knowledge_base_id,
                metadata={
                    **(document.metadata_json or {}),
                    **(chunk.metadata_json or {}),
                    "retrieval_sources": ["lexical"],
                    "lexical_score": score,
                },
            ))

        scored_results.sort(key=lambda item: item.score, reverse=True)
        return scored_results[:top_k]
