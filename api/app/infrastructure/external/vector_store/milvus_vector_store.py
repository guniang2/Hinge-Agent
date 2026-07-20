import logging
from typing import Any, Dict, List, Optional

from starlette.concurrency import run_in_threadpool

from app.domain.external.vector_store import VectorStore
from app.domain.models.knowledge import KnowledgeChunk, KnowledgeDocument, KnowledgeSearchResult

logger = logging.getLogger(__name__)


class MilvusVectorStore(VectorStore):
    """Vector store backed by Milvus."""

    def __init__(
            self,
            uri: str,
            collection_name: str,
            dimension: int,
            token: Optional[str] = None,
            db_name: Optional[str] = None,
            metric_type: str = "COSINE",
    ) -> None:
        self._uri = uri
        self._token = token or None
        self._db_name = db_name or None
        self._collection_name = collection_name
        self._dimension = int(dimension)
        self._metric_type = metric_type
        self._client = None
        self._collection_ready = False

    @staticmethod
    def _escape(value: str) -> str:
        return (value or "").replace("\\", "\\\\").replace('"', '\\"')

    def _get_client(self):
        if self._client is not None:
            return self._client
        try:
            from pymilvus import MilvusClient
        except Exception as e:
            raise RuntimeError("pymilvus未安装，无法启用Milvus向量检索") from e

        kwargs: Dict[str, Any] = {"uri": self._uri}
        if self._token:
            kwargs["token"] = self._token
        if self._db_name:
            kwargs["db_name"] = self._db_name
        self._client = MilvusClient(**kwargs)
        return self._client

    def _ensure_collection_sync(self) -> None:
        if self._collection_ready:
            return

        from pymilvus import DataType, MilvusClient

        client = self._get_client()
        if not client.has_collection(self._collection_name):
            schema = MilvusClient.create_schema(auto_id=False, enable_dynamic_field=False)
            schema.add_field("id", DataType.VARCHAR, is_primary=True, max_length=255)
            schema.add_field("document_id", DataType.VARCHAR, max_length=255)
            schema.add_field("owner_id", DataType.VARCHAR, max_length=255)
            schema.add_field("session_id", DataType.VARCHAR, max_length=255)
            schema.add_field("knowledge_base_id", DataType.VARCHAR, max_length=255)
            schema.add_field("title", DataType.VARCHAR, max_length=1024)
            schema.add_field("source_uri", DataType.VARCHAR, max_length=2048)
            schema.add_field("chunk_index", DataType.INT64)
            schema.add_field("content", DataType.VARCHAR, max_length=8192)
            schema.add_field("embedding", DataType.FLOAT_VECTOR, dim=self._dimension)

            index_params = MilvusClient.prepare_index_params()
            index_params.add_index(
                field_name="embedding",
                index_type="HNSW",
                metric_type=self._metric_type,
                params={"M": 16, "efConstruction": 128},
            )
            client.create_collection(
                collection_name=self._collection_name,
                schema=schema,
                index_params=index_params,
            )
            logger.info(f"Milvus知识库集合创建成功: {self._collection_name}")

        client.load_collection(self._collection_name)
        self._collection_ready = True

    async def _ensure_collection(self) -> None:
        await run_in_threadpool(self._ensure_collection_sync)

    async def upsert_chunks(
            self,
            document: KnowledgeDocument,
            chunks: List[KnowledgeChunk],
            embeddings: List[List[float]],
    ) -> None:
        if len(chunks) != len(embeddings):
            raise ValueError("知识块数量和向量数量不一致")
        await self._ensure_collection()

        rows = []
        for chunk, embedding in zip(chunks, embeddings):
            rows.append({
                "id": chunk.id,
                "document_id": document.id,
                "owner_id": chunk.owner_id,
                "session_id": chunk.session_id or "",
                "knowledge_base_id": chunk.knowledge_base_id,
                "title": document.title[:1024],
                "source_uri": (document.source_uri or "")[:2048],
                "chunk_index": int(chunk.chunk_index),
                "content": chunk.content[:8192],
                "embedding": embedding,
            })

        client = self._get_client()
        await run_in_threadpool(
            client.upsert,
            collection_name=self._collection_name,
            data=rows,
        )

    def _build_filter(
            self,
            owner_id: str,
            knowledge_base_id: Optional[str],
            session_id: Optional[str],
            include_session: bool,
    ) -> str:
        filters = [f'owner_id == "{self._escape(owner_id)}"']
        if knowledge_base_id:
            filters.append(f'knowledge_base_id == "{self._escape(knowledge_base_id)}"')
        if session_id is not None:
            escaped_session_id = self._escape(session_id)
            if include_session:
                filters.append(f'(session_id == "" or session_id == "{escaped_session_id}")')
            else:
                filters.append(f'session_id == "{escaped_session_id}"')
        else:
            filters.append('session_id == ""')
        return " and ".join(filters)

    @staticmethod
    def _distance(hit: Dict[str, Any]) -> float:
        value = hit.get("distance", hit.get("score", 0.0))
        try:
            return float(value)
        except Exception:
            return 0.0

    async def search(
            self,
            query_vector: List[float],
            owner_id: str,
            knowledge_base_id: Optional[str] = None,
            session_id: Optional[str] = None,
            include_session: bool = True,
            top_k: int = 5,
    ) -> List[KnowledgeSearchResult]:
        await self._ensure_collection()
        client = self._get_client()
        raw_results = await run_in_threadpool(
            client.search,
            collection_name=self._collection_name,
            data=[query_vector],
            anns_field="embedding",
            limit=top_k,
            filter=self._build_filter(owner_id, knowledge_base_id, session_id, include_session),
            output_fields=[
                "document_id",
                "owner_id",
                "session_id",
                "knowledge_base_id",
                "title",
                "source_uri",
                "chunk_index",
                "content",
            ],
            search_params={"metric_type": self._metric_type, "params": {"ef": 64}},
        )

        hits = raw_results[0] if raw_results else []
        results: List[KnowledgeSearchResult] = []
        for hit in hits:
            entity = hit.get("entity", {}) if isinstance(hit, dict) else {}
            chunk_id = str(hit.get("id") or entity.get("id") or "")
            results.append(KnowledgeSearchResult(
                document_id=str(entity.get("document_id") or ""),
                chunk_id=chunk_id,
                title=str(entity.get("title") or ""),
                content=str(entity.get("content") or ""),
                score=round(self._distance(hit), 4),
                chunk_index=int(entity.get("chunk_index") or 0),
                source_uri=entity.get("source_uri") or None,
                knowledge_base_id=str(entity.get("knowledge_base_id") or "default"),
                metadata={"retrieval_sources": ["vector"], "vector_score": self._distance(hit)},
            ))
        return results

    async def delete_document(self, document_id: str, owner_id: Optional[str] = None) -> None:
        await self._ensure_collection()
        filters = [f'document_id == "{self._escape(document_id)}"']
        if owner_id:
            filters.append(f'owner_id == "{self._escape(owner_id)}"')
        client = self._get_client()
        await run_in_threadpool(
            client.delete,
            collection_name=self._collection_name,
            filter=" and ".join(filters),
        )
