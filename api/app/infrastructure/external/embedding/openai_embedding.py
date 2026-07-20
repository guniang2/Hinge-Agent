from typing import List

from openai import AsyncOpenAI

from app.domain.external.embedding import EmbeddingProvider
from core.secrets import resolve_secret_value


class OpenAIEmbeddingProvider(EmbeddingProvider):
    """Embedding provider backed by OpenAI-compatible APIs."""

    def __init__(
            self,
            base_url: str,
            api_key: str,
            model_name: str,
            dimension: int,
    ) -> None:
        self._client = AsyncOpenAI(
            base_url=base_url,
            api_key=resolve_secret_value(api_key),
        )
        self._model_name = model_name
        self._dimension = int(dimension)

    @property
    def dimension(self) -> int:
        return self._dimension

    async def embed_texts(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        response = await self._client.embeddings.create(
            model=self._model_name,
            input=texts,
        )
        items = sorted(response.data, key=lambda item: item.index)
        return [list(item.embedding) for item in items]
