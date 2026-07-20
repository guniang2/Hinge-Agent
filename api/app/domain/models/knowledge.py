import uuid
from datetime import datetime
from enum import Enum
from typing import Any, Dict, Optional

from pydantic import BaseModel, Field


class KnowledgeDocumentStatus(str, Enum):
    """Lifecycle status for a knowledge document index."""

    PENDING = "pending"
    INDEXING = "indexing"
    INDEXED = "indexed"
    FAILED = "failed"
    DELETED = "deleted"


class KnowledgeIndexTaskStatus(str, Enum):
    """Lifecycle status for a knowledge index task."""

    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class KnowledgeIndexTaskType(str, Enum):
    """Knowledge indexing task type."""

    PARSE = "parse"
    INDEX = "index"
    REINDEX = "reindex"
    DELETE = "delete"


class KnowledgeDocument(BaseModel):
    """A user-owned document registered in the knowledge base."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    owner_id: str = "local-user"
    session_id: Optional[str] = None
    knowledge_base_id: str = "default"
    title: str = ""
    source_uri: Optional[str] = None
    version: int = 1
    status: KnowledgeDocumentStatus = KnowledgeDocumentStatus.PENDING
    index_task_id: Optional[str] = None
    parser_status: str = "pending"
    vector_status: str = "pending"
    indexed_at: Optional[datetime] = None
    last_error: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)


class KnowledgeChunk(BaseModel):
    """A searchable text chunk belonging to a knowledge document."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    document_id: str
    owner_id: str = "local-user"
    session_id: Optional[str] = None
    knowledge_base_id: str = "default"
    chunk_index: int = 0
    content: str
    token_count: int = 0
    version: int = 1
    embedding_model: Optional[str] = None
    embedding_dimension: Optional[int] = None
    vector_status: str = "pending"
    metadata: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=datetime.now)


class KnowledgeSearchResult(BaseModel):
    """A retrieved chunk with citation metadata."""

    document_id: str
    chunk_id: str
    title: str
    content: str
    score: float
    chunk_index: int
    source_uri: Optional[str] = None
    knowledge_base_id: str = "default"
    metadata: Dict[str, Any] = Field(default_factory=dict)


class QueryRewriteResult(BaseModel):
    """Structured query rewrite plan for RAG retrieval."""

    original_query: str
    semantic_queries: list[str] = Field(default_factory=list)
    keyword_queries: list[str] = Field(default_factory=list)
    must_terms: list[str] = Field(default_factory=list)
    rewrite_reason: str = ""

    def all_semantic_queries(self, max_queries: int = 4) -> list[str]:
        """Return original query plus deduplicated semantic rewrites."""
        queries: list[str] = []
        seen = set()
        for query in [self.original_query, *self.semantic_queries]:
            normalized = (query or "").strip()
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            queries.append(normalized)
            if len(queries) >= max_queries:
                break
        return queries

    def all_keyword_queries(self, max_queries: int = 6) -> list[str]:
        """Return original query plus deduplicated keyword rewrites."""
        queries: list[str] = []
        seen = set()
        for query in [self.original_query, *self.keyword_queries, *self.must_terms]:
            normalized = (query or "").strip()
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            queries.append(normalized)
            if len(queries) >= max_queries:
                break
        return queries


class KnowledgeIndexTask(BaseModel):
    """An index/reindex/delete task for a knowledge document."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    document_id: str
    owner_id: str = "local-user"
    task_type: KnowledgeIndexTaskType = KnowledgeIndexTaskType.INDEX
    status: KnowledgeIndexTaskStatus = KnowledgeIndexTaskStatus.PENDING
    attempt: int = 1
    error: Optional[str] = None
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)
