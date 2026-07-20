from typing import Protocol

from app.domain.models.knowledge import QueryRewriteResult


class QueryRewriter(Protocol):
    """Rewrite natural-language user query into retrieval-oriented queries."""

    async def rewrite(self, query: str) -> QueryRewriteResult:
        """Rewrite a user query for lexical/vector retrieval."""
        ...
