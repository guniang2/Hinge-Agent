from typing import List, Optional, Protocol

from app.domain.models.knowledge import KnowledgeChunk, KnowledgeDocument, KnowledgeSearchResult


class VectorStore(Protocol):
    """Vector database abstraction."""

    async def upsert_chunks(
            self,
            document: KnowledgeDocument,
            chunks: List[KnowledgeChunk],
            embeddings: List[List[float]],
    ) -> None:
        """Upsert chunk embeddings."""
        ...

    async def search(
            self,
            query_vector: List[float],
            owner_id: str,
            knowledge_base_id: Optional[str] = None,
            session_id: Optional[str] = None,
            include_session: bool = True,
            top_k: int = 5,
    ) -> List[KnowledgeSearchResult]:
        """Search similar chunks."""
        ...

    async def delete_document(self, document_id: str, owner_id: Optional[str] = None) -> None:
        """Delete vectors for a document."""
        ...
