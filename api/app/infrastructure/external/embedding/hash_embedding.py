import hashlib
import math
import re
from typing import List

from app.domain.external.embedding import EmbeddingProvider


class HashEmbeddingProvider(EmbeddingProvider):
    """A dependency-free hashing vectorizer.

    This is not a semantic embedding model. It keeps the RAG pipeline runnable in
    local/private environments and can be replaced with OpenAI-compatible
    embeddings through configuration.
    """

    def __init__(self, dimension: int = 384) -> None:
        self._dimension = max(32, int(dimension))

    @property
    def dimension(self) -> int:
        return self._dimension

    @classmethod
    def _tokens(cls, text: str) -> List[str]:
        return re.findall(r"[a-zA-Z0-9_]{2,}|[\u4e00-\u9fff]", (text or "").lower())

    def _embed_one(self, text: str) -> List[float]:
        vector = [0.0] * self._dimension
        for token in self._tokens(text):
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            bucket = int.from_bytes(digest[:4], "big") % self._dimension
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vector[bucket] += sign

        norm = math.sqrt(sum(value * value for value in vector))
        if norm <= 0:
            return vector
        return [value / norm for value in vector]

    async def embed_texts(self, texts: List[str]) -> List[List[float]]:
        return [self._embed_one(text) for text in texts]
