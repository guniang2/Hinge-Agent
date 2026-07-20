from typing import Protocol, List

from app.domain.models.knowledge import KnowledgeSearchResult


class Reranker(Protocol):
    """Second-stage ranker for query/chunk candidates."""

    async def rerank(
            self,
            query: str,
            candidates: List[KnowledgeSearchResult],
            top_k: int,
    ) -> List[KnowledgeSearchResult]:
        """Rerank retrieval candidates and return the final top_k."""
        ...
