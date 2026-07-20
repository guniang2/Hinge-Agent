from typing import List, Protocol


class EmbeddingProvider(Protocol):
    """Text embedding provider."""

    @property
    def dimension(self) -> int:
        """Embedding vector dimension."""
        ...

    async def embed_texts(self, texts: List[str]) -> List[List[float]]:
        """Embed text batch."""
        ...
