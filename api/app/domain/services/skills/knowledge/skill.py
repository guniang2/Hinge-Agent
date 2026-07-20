import asyncio
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from app.domain.external.embedding import EmbeddingProvider
from app.domain.external.query_rewriter import QueryRewriter
from app.domain.external.reranker import Reranker
from app.domain.external.vector_store import VectorStore
from app.domain.models.knowledge import (
    KnowledgeChunk,
    KnowledgeDocument,
    KnowledgeDocumentStatus,
    KnowledgeIndexTask,
    KnowledgeIndexTaskStatus,
    KnowledgeIndexTaskType,
    KnowledgeSearchResult,
    QueryRewriteResult,
)
from app.domain.repositories.uow import IUnitOfWork
from core.config import get_settings
from .chunking import ChunkingPolicy, ChunkPiece

logger = logging.getLogger(__name__)


class KnowledgeSkill:
    """Reusable RAG skill for ingestion, chunking, retrieval and citations."""

    def __init__(
            self,
            uow_factory: Callable[[], IUnitOfWork],
            embedding_provider: Optional[EmbeddingProvider] = None,
            vector_store: Optional[VectorStore] = None,
            reranker: Optional[Reranker] = None,
            query_rewriter: Optional[QueryRewriter] = None,
    ) -> None:
        self._uow_factory = uow_factory
        self._embedding_provider = embedding_provider
        self._vector_store = vector_store
        self._reranker = reranker
        self._query_rewriter = query_rewriter
        self._chunking_policy = ChunkingPolicy()
        self._skill_document = self.load_skill_document()

    @classmethod
    def load_skill_document(cls) -> str:
        """Load the markdown skill spec colocated with this package."""
        skill_path = Path(__file__).with_name("SKILL.md")
        try:
            return skill_path.read_text(encoding="utf-8")
        except OSError as e:
            logger.warning(f"读取Knowledge SKILL.md失败: {str(e)}")
            return ""

    def runtime_guidance(self) -> str:
        """Return the compact runtime guidance section for tool descriptions."""
        marker = "## Runtime Guidance"
        if marker not in self._skill_document:
            return ""
        section = self._skill_document.split(marker, 1)[1]
        section = section.split("\n## ", 1)[0]
        return " ".join(line.strip() for line in section.splitlines() if line.strip())[:1200]

    @classmethod
    def _estimate_tokens(cls, text: str) -> int:
        """Estimate tokens without adding tokenizer dependencies."""
        return max(1, len(text) // 4)

    @classmethod
    def chunk_text(
            cls,
            content: str,
            max_chars: Optional[int] = None,
            overlap_chars: Optional[int] = None,
    ) -> List[str]:
        """Split plain text into overlapping chunks suitable for retrieval.

        Kept for backwards compatibility. New ingestion uses chunk_content() to
        preserve document type and chunking metadata.
        """
        settings = get_settings()
        max_chars = max_chars or settings.rag_chunk_max_chars
        overlap_chars = overlap_chars if overlap_chars is not None else settings.rag_chunk_overlap_chars
        return [
            chunk.content
            for chunk in ChunkingPolicy()._window_chunks(
                content,
                max_chars=max_chars,
                overlap_chars=overlap_chars,
                strategy="recursive_text",
            )
        ]

    def chunk_content(
            self,
            content: str,
            title: str = "",
            source_uri: Optional[str] = None,
            metadata: Optional[Dict[str, Any]] = None,
    ) -> List[ChunkPiece]:
        """Split content with the document-aware policy and keep metadata."""
        return self._chunking_policy.split(
            content=content,
            title=title,
            source_uri=source_uri,
            metadata=metadata,
        )

    @classmethod
    def format_search_payload(cls, results: List[KnowledgeSearchResult]) -> Dict[str, Any]:
        """Format retrieval results for ToolResult and API responses."""
        citations = [
            {
                "id": f"{result.document_id}#chunk-{result.chunk_index}",
                "document_id": result.document_id,
                "chunk_id": result.chunk_id,
                "title": result.title,
                "source_uri": result.source_uri,
                "score": result.score,
            }
            for result in results
        ]
        return {
            "results": [result.model_dump(mode="json") for result in results],
            "citations": citations,
            "answering_guidance": (
                "回答时优先使用 results 中的事实，并用 citations 的 id 标注来源；"
                "metadata.retrieval_sources 表示命中来自 lexical、vector 或 hybrid；"
                "如果 results 为空，要明确说明内部知识库没有命中，不要编造。"
            ),
        }

    @classmethod
    def _merge_metadata(
            cls,
            result: KnowledgeSearchResult,
            source: str,
            score_field: str,
            score: float,
    ) -> None:
        sources = list(result.metadata.get("retrieval_sources") or [])
        if source not in sources:
            sources.append(source)
        result.metadata["retrieval_sources"] = sources
        result.metadata[score_field] = round(score, 4)

    @classmethod
    def _hybrid_fuse(
            cls,
            lexical_results: List[KnowledgeSearchResult],
            vector_results: List[KnowledgeSearchResult],
            top_k: int,
    ) -> List[KnowledgeSearchResult]:
        """Fuse lexical and vector rankings with weighted RRF."""
        settings = get_settings()
        rrf_k = max(1, settings.rag_hybrid_rrf_k)
        weights = {
            "lexical": settings.rag_hybrid_lexical_weight,
            "vector": settings.rag_hybrid_vector_weight,
        }
        by_chunk_id: Dict[str, KnowledgeSearchResult] = {}
        fused_scores: Dict[str, float] = {}

        for source, results in [("lexical", lexical_results), ("vector", vector_results)]:
            for rank, result in enumerate(results, start=1):
                chunk_id = result.chunk_id
                if chunk_id not in by_chunk_id:
                    by_chunk_id[chunk_id] = result.model_copy(deep=True)
                else:
                    existing = by_chunk_id[chunk_id]
                    if not existing.content and result.content:
                        existing.content = result.content
                    existing.metadata.update({
                        key: value
                        for key, value in result.metadata.items()
                        if key != "retrieval_sources"
                    })
                score_field = "lexical_score" if source == "lexical" else "vector_score"
                cls._merge_metadata(by_chunk_id[chunk_id], source, score_field, result.score)
                fused_scores[chunk_id] = fused_scores.get(chunk_id, 0.0) + weights[source] / (rrf_k + rank)

        fused: List[KnowledgeSearchResult] = []
        for chunk_id, result in by_chunk_id.items():
            sources = result.metadata.get("retrieval_sources") or []
            result.metadata["retrieval_mode"] = "hybrid" if len(sources) > 1 else sources[0]
            result.score = round(fused_scores.get(chunk_id, result.score), 6)
            fused.append(result)

        fused.sort(key=lambda item: item.score, reverse=True)
        return fused[:top_k]

    async def _rerank(
            self,
            query: str,
            candidates: List[KnowledgeSearchResult],
            top_k: int,
    ) -> List[KnowledgeSearchResult]:
        """Apply optional second-stage reranking after hybrid retrieval."""
        if not candidates:
            return []
        if not self._reranker:
            return candidates[:top_k]
        try:
            return await self._reranker.rerank(query, candidates, top_k=top_k)
        except Exception as e:
            logger.warning(f"RAG reranker执行失败，保留RRF排序: {str(e)}")
            return candidates[:top_k]

    async def _rewrite_query(self, query: str) -> QueryRewriteResult:
        """Rewrite query before retrieval, falling back to the original query."""
        if not self._query_rewriter:
            return QueryRewriteResult(original_query=query)
        try:
            rewrite = await self._query_rewriter.rewrite(query)
            if not rewrite.original_query.strip():
                rewrite.original_query = query
            return rewrite
        except Exception as e:
            logger.warning(f"RAG query rewrite失败，使用原始query: {str(e)}")
            return QueryRewriteResult(
                original_query=query,
                rewrite_reason=f"fallback: {str(e)[:200]}",
            )

    @classmethod
    def _annotate_rewrite_metadata(
            cls,
            results: List[KnowledgeSearchResult],
            rewrite: QueryRewriteResult,
            matched_query: str,
            source: str,
    ) -> None:
        """Attach rewrite metadata for search debug, eval and frontend inspection."""
        rewrite_payload = rewrite.model_dump(mode="json")
        for result in results:
            result.metadata["matched_query"] = matched_query
            result.metadata["matched_query_source"] = source
            result.metadata["query_rewrite"] = rewrite_payload

    async def _get_session_owner(self, session_id: str) -> Tuple[str, bool]:
        """Return session owner and whether the session exists."""
        uow = self._uow_factory()
        async with uow:
            session = await uow.session.get_by_id(session_id)
        if session is None:
            return "local-user", False
        return session.owner_id, True

    async def _save_index_task(self, task: KnowledgeIndexTask) -> None:
        uow = self._uow_factory()
        async with uow:
            await uow.knowledge.save_index_task(task)

    async def _start_index_task(
            self,
            document_id: str,
            owner_id: str,
            task_type: KnowledgeIndexTaskType,
            attempt: int = 1,
    ) -> KnowledgeIndexTask:
        task = KnowledgeIndexTask(
            document_id=document_id,
            owner_id=owner_id,
            task_type=task_type,
            status=KnowledgeIndexTaskStatus.RUNNING,
            attempt=max(1, attempt),
            started_at=datetime.now(),
        )
        await self._save_index_task(task)
        return task

    async def _finish_index_task(
            self,
            task: KnowledgeIndexTask,
            status: KnowledgeIndexTaskStatus,
            error: Optional[str] = None,
    ) -> None:
        task.status = status
        task.error = error[:2000] if error else None
        task.finished_at = datetime.now()
        task.updated_at = datetime.now()
        await self._save_index_task(task)

    async def ingest_text(
            self,
            owner_id: str,
            title: str,
            content: str,
            knowledge_base_id: str = "default",
            session_id: Optional[str] = None,
            source_uri: Optional[str] = None,
            metadata: Optional[Dict[str, Any]] = None,
    ) -> Tuple[KnowledgeDocument, int, bool]:
        """Ingest raw text into the knowledge base."""
        title = (title or "").strip()
        content = (content or "").strip()
        knowledge_base_id = (knowledge_base_id or "default").strip()
        if not title:
            raise ValueError("知识文档标题不能为空")
        if not content:
            raise ValueError("知识文档内容不能为空")
        if not knowledge_base_id:
            raise ValueError("知识库标识不能为空")

        chunk_pieces = self.chunk_content(
            content=content,
            title=title,
            source_uri=source_uri,
            metadata=metadata,
        )
        if not chunk_pieces:
            raise ValueError("知识文档没有可索引内容")

        version = int((metadata or {}).get("version", 1))
        document_types = sorted({
            str(chunk.metadata.get("document_type"))
            for chunk in chunk_pieces
            if chunk.metadata.get("document_type")
        })
        chunking_strategies = sorted({
            str(chunk.metadata.get("chunking_strategy") or chunk.metadata.get("strategy"))
            for chunk in chunk_pieces
            if chunk.metadata.get("chunking_strategy") or chunk.metadata.get("strategy")
        })
        document = KnowledgeDocument(
            owner_id=owner_id,
            session_id=session_id,
            knowledge_base_id=knowledge_base_id,
            title=title,
            source_uri=source_uri,
            version=version,
            status=KnowledgeDocumentStatus.INDEXING,
            parser_status="parsed",
            vector_status="pending" if self._vector_store else "disabled",
            metadata={
                **(metadata or {}),
                "version": version,
                "vector_status": "pending" if self._vector_store else "disabled",
                "document_types": document_types,
                "chunking_strategies": chunking_strategies,
                "chunk_count": len(chunk_pieces),
            },
        )
        index_task = await self._start_index_task(
            document_id=document.id,
            owner_id=owner_id,
            task_type=KnowledgeIndexTaskType.INDEX,
        )
        document.index_task_id = index_task.id
        chunks = [
            KnowledgeChunk(
                document_id=document.id,
                owner_id=owner_id,
                session_id=session_id,
                knowledge_base_id=knowledge_base_id,
                chunk_index=index,
                content=chunk.content,
                token_count=self._estimate_tokens(chunk.content),
                version=version,
                embedding_model=get_settings().rag_embedding_model if self._embedding_provider else None,
                embedding_dimension=get_settings().rag_embedding_dimension if self._embedding_provider else None,
                vector_status="pending" if self._vector_store else "disabled",
                metadata={
                    "title": title,
                    **chunk.metadata,
                },
            )
            for index, chunk in enumerate(chunk_pieces)
        ]

        uow = self._uow_factory()
        async with uow:
            await uow.knowledge.save_document(document)
            await uow.knowledge.save_chunks(chunks)

        vector_indexed = await self._index_vectors(document, chunks, index_task)
        return document, len(chunks), vector_indexed

    async def _index_vectors(
            self,
            document: KnowledgeDocument,
            chunks: List[KnowledgeChunk],
            index_task: Optional[KnowledgeIndexTask] = None,
    ) -> bool:
        """Index chunks into the vector store without breaking the main DB path."""
        if not self._embedding_provider or not self._vector_store:
            now = datetime.now()
            document.status = KnowledgeDocumentStatus.INDEXED
            document.vector_status = "disabled"
            document.indexed_at = now
            document.metadata["vector_status"] = "disabled"
            for chunk in chunks:
                chunk.vector_status = "disabled"
            uow = self._uow_factory()
            async with uow:
                await uow.knowledge.save_document(document)
                await uow.knowledge.save_chunks(chunks)
            if index_task:
                await self._finish_index_task(index_task, KnowledgeIndexTaskStatus.SUCCEEDED)
            return False
        try:
            embeddings = await self._embedding_provider.embed_texts([chunk.content for chunk in chunks])
            await self._vector_store.upsert_chunks(document, chunks, embeddings)
            now = datetime.now()
            document.status = KnowledgeDocumentStatus.INDEXED
            document.vector_status = "indexed"
            document.indexed_at = now
            document.last_error = None
            document.metadata["vector_status"] = "indexed"
            document.metadata["vector_chunk_count"] = len(chunks)
            settings = get_settings()
            for chunk in chunks:
                chunk.vector_status = "indexed"
                chunk.embedding_model = settings.rag_embedding_model
                chunk.embedding_dimension = self._embedding_provider.dimension
            uow = self._uow_factory()
            async with uow:
                await uow.knowledge.save_document(document)
                await uow.knowledge.save_chunks(chunks)
            if index_task:
                await self._finish_index_task(index_task, KnowledgeIndexTaskStatus.SUCCEEDED)
            return True
        except Exception as e:
            error = str(e)
            logger.warning(f"知识文档[{document.id}]写入Milvus失败，降级为关键词检索: {error}")
            document.status = KnowledgeDocumentStatus.FAILED
            document.vector_status = "failed"
            document.last_error = error[:2000]
            document.metadata["vector_status"] = "failed"
            document.metadata["vector_error"] = error[:512]
            for chunk in chunks:
                chunk.vector_status = "failed"
            uow = self._uow_factory()
            async with uow:
                await uow.knowledge.save_document(document)
                await uow.knowledge.save_chunks(chunks)
            if index_task:
                await self._finish_index_task(index_task, KnowledgeIndexTaskStatus.FAILED, error=error)
            return False

    async def reindex_document_vectors(
            self,
            document_id: str,
            owner_id: str,
    ) -> Tuple[KnowledgeDocument, int, bool]:
        """Rebuild vectors for an existing document."""
        uow = self._uow_factory()
        async with uow:
            document = await uow.knowledge.get_document(document_id, owner_id=owner_id)
            chunks = await uow.knowledge.get_chunks_by_document_id(document_id, owner_id=owner_id)
        if document is None:
            raise ValueError("知识文档不存在")
        if not chunks:
            raise ValueError("知识文档没有可重建的分块")
        index_task = await self._start_index_task(
            document_id=document.id,
            owner_id=owner_id,
            task_type=KnowledgeIndexTaskType.REINDEX,
            attempt=1,
        )
        document.index_task_id = index_task.id
        document.status = KnowledgeDocumentStatus.INDEXING
        document.vector_status = "pending" if self._vector_store else "disabled"
        document.last_error = None
        uow = self._uow_factory()
        async with uow:
            await uow.knowledge.save_document(document)
        vector_indexed = await self._index_vectors(document, chunks, index_task)
        return document, len(chunks), vector_indexed

    async def delete_document(self, document_id: str, owner_id: str) -> KnowledgeDocument:
        """Delete a knowledge document from PostgreSQL and Milvus."""
        if self._vector_store:
            try:
                await self._vector_store.delete_document(document_id, owner_id=owner_id)
            except Exception as e:
                logger.warning(f"删除知识文档[{document_id}]Milvus向量失败，将继续删除DB记录: {str(e)}")

        uow = self._uow_factory()
        async with uow:
            document = await uow.knowledge.delete_document(document_id, owner_id=owner_id)
        if document is None:
            raise ValueError("知识文档不存在")
        return document

    async def _vector_search(
            self,
            query: str,
            owner_id: str,
            knowledge_base_id: Optional[str],
            session_id: Optional[str],
            include_session: bool,
            top_k: int,
    ) -> List[KnowledgeSearchResult]:
        if not self._embedding_provider or not self._vector_store:
            return []
        query_vector = (await self._embedding_provider.embed_texts([query]))[0]
        return await self._vector_store.search(
            query_vector=query_vector,
            owner_id=owner_id,
            knowledge_base_id=knowledge_base_id,
            session_id=session_id,
            include_session=include_session,
            top_k=top_k,
        )

    async def search(
            self,
            query: str,
            owner_id: str,
            knowledge_base_id: Optional[str] = "default",
            session_id: Optional[str] = None,
            include_session: bool = True,
            top_k: Optional[int] = None,
    ) -> List[KnowledgeSearchResult]:
        """Search visible knowledge for a user/session."""
        query = (query or "").strip()
        if not query:
            return []
        settings = get_settings()
        top_k = top_k or settings.rag_default_top_k
        top_k = max(1, min(int(top_k), settings.rag_max_top_k))
        candidate_top_k = top_k
        if self._reranker and settings.rag_reranker_enabled:
            candidate_top_k = max(top_k, min(settings.rag_rerank_top_n, settings.rag_max_top_k * 5))
        rewrite = await self._rewrite_query(query)
        semantic_queries = rewrite.all_semantic_queries(
            max_queries=settings.rag_query_rewrite_max_semantic_queries + 1,
        )
        keyword_queries = rewrite.all_keyword_queries(
            max_queries=settings.rag_query_rewrite_max_keyword_queries + 1,
        )

        uow = self._uow_factory()
        lexical_results: List[KnowledgeSearchResult] = []
        async with uow:
            for keyword_query in keyword_queries:
                results = await uow.knowledge.search(
                    query=keyword_query,
                    owner_id=owner_id,
                    knowledge_base_id=knowledge_base_id,
                    session_id=session_id,
                    include_session=include_session,
                    top_k=max(candidate_top_k, settings.rag_hybrid_lexical_top_k),
                )
                self._annotate_rewrite_metadata(results, rewrite, keyword_query, "lexical")
                lexical_results.extend(results)

        vector_results: List[KnowledgeSearchResult] = []
        if self._embedding_provider and self._vector_store:
            for semantic_query in semantic_queries:
                try:
                    results = await self._vector_search(
                        query=semantic_query,
                        owner_id=owner_id,
                        knowledge_base_id=knowledge_base_id,
                        session_id=session_id,
                        include_session=include_session,
                        top_k=max(candidate_top_k, settings.rag_hybrid_vector_top_k),
                    )
                    self._annotate_rewrite_metadata(results, rewrite, semantic_query, "vector")
                    vector_results.extend(results)
                except Exception as e:
                    logger.warning(f"Milvus向量检索失败，降级为关键词检索: {str(e)}")

        if vector_results:
            fused = self._hybrid_fuse(lexical_results, vector_results, candidate_top_k)
            return await self._rerank(query, fused, top_k)
        fused = self._hybrid_fuse(lexical_results, [], candidate_top_k)
        return await self._rerank(query, fused, top_k)

    async def search_for_session(
            self,
            session_id: str,
            query: str,
            knowledge_base_id: Optional[str] = "default",
            include_session: bool = True,
            top_k: Optional[int] = None,
    ) -> List[KnowledgeSearchResult]:
        """Search knowledge using the current session owner as isolation boundary."""
        owner_id, session_exists = await self._get_session_owner(session_id)
        if not session_exists:
            return []
        return await self.search(
            query=query,
            owner_id=owner_id,
            knowledge_base_id=knowledge_base_id,
            session_id=session_id,
            include_session=include_session,
            top_k=top_k,
        )

    async def evaluate(
            self,
            owner_id: str,
            cases: List[Dict[str, Any]],
            knowledge_base_id: Optional[str] = "default",
            session_id: Optional[str] = None,
            include_session: bool = True,
            top_k: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Evaluate retrieval and optional citation/answer quality for fixed cases."""
        settings = get_settings()
        effective_top_k = top_k or settings.rag_default_top_k
        effective_top_k = max(1, min(int(effective_top_k), settings.rag_max_top_k))
        items: List[Dict[str, Any]] = []

        for case in cases:
            query = (case.get("query") or "").strip()
            if not query:
                continue
            expected_document_ids = set(case.get("expected_document_ids") or [])
            expected_chunk_ids = set(case.get("expected_chunk_ids") or [])
            answer_keywords = [str(item) for item in (case.get("answer_keywords") or []) if str(item)]
            generated_answer = str(case.get("generated_answer") or "")
            generated_citations = set(case.get("generated_citations") or [])

            results = await self.search(
                query=query,
                owner_id=owner_id,
                knowledge_base_id=case.get("knowledge_base_id", knowledge_base_id),
                session_id=case.get("session_id", session_id),
                include_session=include_session,
                top_k=effective_top_k,
            )
            result_document_ids = [result.document_id for result in results]
            result_chunk_ids = [result.chunk_id for result in results]
            result_citation_ids = {f"{result.document_id}#chunk-{result.chunk_index}" for result in results}

            doc_hit = not expected_document_ids or bool(expected_document_ids.intersection(result_document_ids))
            chunk_hit = not expected_chunk_ids or bool(expected_chunk_ids.intersection(result_chunk_ids))
            first_rank = None
            for index, result in enumerate(results, start=1):
                if (
                        (expected_chunk_ids and result.chunk_id in expected_chunk_ids)
                        or (not expected_chunk_ids and expected_document_ids and result.document_id in expected_document_ids)
                ):
                    first_rank = index
                    break
            mrr = 1.0 / first_rank if first_rank else 0.0

            keyword_hits = [keyword for keyword in answer_keywords if keyword in generated_answer]
            keyword_coverage = len(keyword_hits) / len(answer_keywords) if answer_keywords else None
            citation_expected = expected_chunk_ids or expected_document_ids
            citation_hit = None
            if generated_citations:
                expected_citations = {
                    citation
                    for citation in result_citation_ids
                    if (
                        citation.split("#chunk-")[0] in expected_document_ids
                        or any(chunk_id in citation for chunk_id in expected_chunk_ids)
                    )
                }
                citation_hit = not expected_citations or bool(generated_citations.intersection(expected_citations))

            hallucination_risk = "unknown"
            if generated_answer and case.get("must_have_citations", True):
                hallucination_risk = "low" if generated_citations and citation_hit is not False else "high"
            elif generated_answer:
                hallucination_risk = "medium"

            items.append({
                "id": case.get("id") or query,
                "query": query,
                "doc_hit": doc_hit,
                "chunk_hit": chunk_hit,
                "first_relevant_rank": first_rank,
                "mrr": round(mrr, 4),
                "keyword_coverage": round(keyword_coverage, 4) if keyword_coverage is not None else None,
                "citation_hit": citation_hit,
                "hallucination_risk": hallucination_risk,
                "result_document_ids": result_document_ids,
                "result_chunk_ids": result_chunk_ids,
                "top_results": [result.model_dump(mode="json") for result in results],
                "keyword_hits": keyword_hits,
                "expected_document_ids": list(expected_document_ids),
                "expected_chunk_ids": list(expected_chunk_ids),
                "citation_expected": bool(citation_expected),
            })

        total = len(items)
        summary = {
            "case_count": total,
            "recall_document_at_k": round(sum(1 for item in items if item["doc_hit"]) / total, 4) if total else 0.0,
            "recall_chunk_at_k": round(sum(1 for item in items if item["chunk_hit"]) / total, 4) if total else 0.0,
            "mrr": round(sum(item["mrr"] for item in items) / total, 4) if total else 0.0,
            "citation_hit_rate": None,
            "high_hallucination_risk_count": sum(1 for item in items if item["hallucination_risk"] == "high"),
            "top_k": effective_top_k,
        }
        citation_items = [item for item in items if item["citation_hit"] is not None]
        if citation_items:
            summary["citation_hit_rate"] = round(
                sum(1 for item in citation_items if item["citation_hit"]) / len(citation_items),
                4,
            )

        return {"summary": summary, "items": items}
