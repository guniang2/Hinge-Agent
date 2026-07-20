import math
import re
from typing import List

from app.domain.models.knowledge import KnowledgeSearchResult


class HeuristicReranker:
    """A local reranker that scores query/chunk pairs without external services.

    It is intentionally deterministic and cheap. Production deployments can
    replace it with a cross-encoder or LLM reranker behind the same protocol.
    """

    _STOP_WORDS = {
        "的", "了", "是", "和", "与", "或", "在", "中", "有", "无",
        "吗", "呢", "吧", "我", "你", "他", "她", "它", "这", "那",
        "一", "个", "上", "下",
    }

    @classmethod
    def _tokenize(cls, text: str) -> List[str]:
        tokens = re.findall(r"[a-zA-Z0-9_]{2,}|[\u4e00-\u9fff]", (text or "").lower())
        terms: List[str] = []
        seen = set()
        for token in tokens:
            if token in cls._STOP_WORDS or token in seen:
                continue
            seen.add(token)
            terms.append(token)
        return terms[:32]

    @classmethod
    def _pair_score(cls, query: str, result: KnowledgeSearchResult) -> float:
        terms = cls._tokenize(query)
        if not terms:
            return result.score

        title = (result.title or "").lower()
        content = (result.content or "").lower()
        query_norm = (query or "").strip().lower()

        matched = sum(1 for term in terms if term in content or term in title)
        coverage = matched / len(terms)
        phrase_bonus = 1.0 if query_norm and query_norm in content else 0.0
        title_bonus = sum(1 for term in terms if term in title) / len(terms)
        source_bonus = 0.15 if result.metadata.get("retrieval_mode") == "hybrid" else 0.0

        lexical_score = float(result.metadata.get("lexical_score") or 0.0)
        vector_score = float(result.metadata.get("vector_score") or 0.0)
        normalized_prior = math.log1p(max(result.score, lexical_score, vector_score, 0.0))

        return (
            normalized_prior * 0.25
            + coverage * 2.0
            + phrase_bonus * 1.5
            + title_bonus * 0.8
            + source_bonus
        )

    async def rerank(
            self,
            query: str,
            candidates: List[KnowledgeSearchResult],
            top_k: int,
    ) -> List[KnowledgeSearchResult]:
        """Rerank candidates with deterministic query/chunk matching signals."""
        ranked: List[KnowledgeSearchResult] = []
        for result in candidates:
            updated = result.model_copy(deep=True)
            rerank_score = self._pair_score(query, updated)
            updated.metadata["reranker"] = "heuristic"
            updated.metadata["pre_rerank_score"] = updated.score
            updated.metadata["rerank_score"] = round(rerank_score, 6)
            updated.score = round(rerank_score, 6)
            ranked.append(updated)

        ranked.sort(key=lambda item: item.score, reverse=True)
        return ranked[:top_k]
