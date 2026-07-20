from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from app.domain.models.knowledge import KnowledgeChunk, KnowledgeDocument, KnowledgeIndexTask, KnowledgeSearchResult


class KnowledgeIngestTextRequest(BaseModel):
    """Text ingestion request."""

    title: str = Field(..., min_length=1, max_length=255)
    content: str = Field(..., min_length=1)
    knowledge_base_id: str = Field(default="default", min_length=1, max_length=255)
    chunking_rule: Optional[str] = Field(default="structure", max_length=32)
    session_id: Optional[str] = None
    source_uri: Optional[str] = Field(default=None, max_length=1024)
    metadata: Dict[str, Any] = Field(default_factory=dict)


class KnowledgeIngestTextResponse(BaseModel):
    """Text ingestion response."""

    document: KnowledgeDocument
    chunk_count: int
    vector_indexed: bool = False


class KnowledgeSearchRequest(BaseModel):
    """Knowledge search request."""

    query: str = Field(..., min_length=1)
    knowledge_base_id: Optional[str] = Field(default="default", max_length=255)
    session_id: Optional[str] = None
    include_session: bool = True
    top_k: Optional[int] = Field(default=None, ge=1)


class KnowledgeEvalCase(BaseModel):
    """One RAG eval case."""

    id: Optional[str] = None
    query: str = Field(..., min_length=1)
    knowledge_base_id: Optional[str] = Field(default=None, max_length=255)
    session_id: Optional[str] = None
    expected_document_ids: List[str] = Field(default_factory=list)
    expected_chunk_ids: List[str] = Field(default_factory=list)
    answer_keywords: List[str] = Field(default_factory=list)
    generated_answer: Optional[str] = None
    generated_citations: List[str] = Field(default_factory=list)
    must_have_citations: bool = True


class KnowledgeEvalRequest(BaseModel):
    """RAG eval request."""

    cases: List[KnowledgeEvalCase] = Field(..., min_length=1)
    knowledge_base_id: Optional[str] = Field(default="default", max_length=255)
    session_id: Optional[str] = None
    include_session: bool = True
    top_k: Optional[int] = Field(default=None, ge=1)


class KnowledgeEvalResponse(BaseModel):
    """RAG eval response."""

    summary: Dict[str, Any]
    items: List[Dict[str, Any]]


class KnowledgeCitation(BaseModel):
    """Citation metadata for retrieved chunks."""

    id: str
    document_id: str
    chunk_id: str
    title: str
    source_uri: Optional[str] = None
    score: float


class KnowledgeSearchResponse(BaseModel):
    """Knowledge search response."""

    results: List[KnowledgeSearchResult]
    citations: List[KnowledgeCitation]
    answering_guidance: str


class KnowledgeDocumentResponse(BaseModel):
    """Knowledge document operation response."""

    document: KnowledgeDocument


class KnowledgeDocumentListResponse(BaseModel):
    """Knowledge document list response."""

    documents: List[KnowledgeDocument]
    total: int
    limit: int
    offset: int


class KnowledgeDocumentDetailResponse(BaseModel):
    """Knowledge document detail response."""

    document: KnowledgeDocument
    chunks: List[KnowledgeChunk]
    index_tasks: List[KnowledgeIndexTask]


class KnowledgeIndexTaskListResponse(BaseModel):
    """Knowledge index task list response."""

    tasks: List[KnowledgeIndexTask]
    total: int
    limit: int
    offset: int


class KnowledgeReindexResponse(BaseModel):
    """Knowledge vector reindex response."""

    document: KnowledgeDocument
    chunk_count: int
    vector_indexed: bool = False
