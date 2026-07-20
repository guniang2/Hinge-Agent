from typing import List, Optional, Protocol, Tuple

from app.domain.models.knowledge import KnowledgeChunk, KnowledgeDocument, KnowledgeIndexTask, KnowledgeSearchResult


class KnowledgeRepository(Protocol):
    """Knowledge base repository."""

    async def save_document(self, document: KnowledgeDocument) -> None:
        """Create or update a knowledge document."""
        ...

    async def save_chunks(self, chunks: List[KnowledgeChunk]) -> None:
        """Persist document chunks."""
        ...

    async def save_index_task(self, task: KnowledgeIndexTask) -> None:
        """Create or update a knowledge indexing task."""
        ...

    async def list_index_tasks(
            self,
            owner_id: str,
            document_id: Optional[str] = None,
            limit: int = 50,
            offset: int = 0,
    ) -> Tuple[List[KnowledgeIndexTask], int]:
        """List indexing tasks visible to an owner."""
        ...

    async def list_documents(
            self,
            owner_id: str,
            knowledge_base_id: Optional[str] = None,
            status: Optional[str] = None,
            limit: int = 50,
            offset: int = 0,
    ) -> Tuple[List[KnowledgeDocument], int]:
        """List knowledge documents visible to an owner."""
        ...

    async def get_document(
            self,
            document_id: str,
            owner_id: Optional[str] = None,
    ) -> Optional[KnowledgeDocument]:
        """Fetch a knowledge document."""
        ...

    async def get_chunks_by_document_id(
            self,
            document_id: str,
            owner_id: Optional[str] = None,
    ) -> List[KnowledgeChunk]:
        """Fetch chunks by document id."""
        ...

    async def delete_document(
            self,
            document_id: str,
            owner_id: Optional[str] = None,
    ) -> Optional[KnowledgeDocument]:
        """Delete a document and its chunks."""
        ...

    async def search(
            self,
            query: str,
            owner_id: str,
            knowledge_base_id: Optional[str] = None,
            session_id: Optional[str] = None,
            include_session: bool = True,
            top_k: int = 5,
    ) -> List[KnowledgeSearchResult]:
        """Search knowledge chunks visible to the current user/session."""
        ...
