import re
from typing import Iterable, List

from app.domain.models.knowledge import QueryRewriteResult


class RuleQueryRewriter:
    """Deterministic query rewriter optimized for project/code documents.

    It does not call an LLM. It keeps exact symbols intact and expands common
    Chinese troubleshooting words into retrieval-friendly terms.
    """

    _STOP_WORDS = {
        "的", "了", "是", "和", "与", "或", "在", "中", "有", "无",
        "吗", "呢", "吧", "我", "你", "他", "她", "它", "这", "那",
        "一个", "这个", "那个", "怎么", "如何", "为什么", "什么",
    }
    _SYNONYMS = {
        "失败": ["error", "failed", "exception", "重试", "降级"],
        "错误": ["error", "exception", "failed"],
        "重试": ["retry", "max_retries", "attempt"],
        "压缩": ["compact", "compact_memory", "summary", "上下文压缩"],
        "上下文": ["memory", "context", "compact_memory"],
        "检索": ["search", "retrieval", "RAG"],
        "向量": ["embedding", "vector", "Milvus"],
        "知识库": ["knowledge", "RAG", "knowledge_search"],
        "文件": ["file", "files", "upload"],
        "任务": ["task", "TaskRun", "AgentTaskRunner"],
        "事件": ["event", "MessageEvent", "ToolEvent", "PlanEvent", "StepEvent"],
        "状态": ["status", "TaskRunStatus", "SessionStatus", "ExecutionStatus"],
        "权限": ["owner_id", "session_id", "auth"],
    }

    def __init__(
            self,
            max_semantic_queries: int = 3,
            max_keyword_queries: int = 8,
    ) -> None:
        self._max_semantic_queries = max(1, int(max_semantic_queries))
        self._max_keyword_queries = max(1, int(max_keyword_queries))

    @classmethod
    def _dedupe(cls, values: Iterable[str], limit: int) -> List[str]:
        items: List[str] = []
        seen = set()
        for value in values:
            normalized = (value or "").strip()
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            items.append(normalized)
            if len(items) >= limit:
                break
        return items

    @classmethod
    def _extract_symbols(cls, query: str) -> List[str]:
        """Extract exact symbols that should not be semantically rewritten."""
        text = query or ""
        patterns = [
            r"/[a-zA-Z0-9_./{}:-]+",
            r"\b[A-Z][A-Za-z0-9_]*(?:Agent|Tool|Skill|Event|Status|Service|Runner|Repository|Model|Flow)\b",
            r"\b[A-Z][A-Za-z0-9_]*_[A-Z0-9_]+\b",
            r"\b[A-Z]{2,}[A-Z0-9_]*\b",
            r"\b[a-zA-Z_][a-zA-Z0-9_]*\.[a-zA-Z_][a-zA-Z0-9_]*\b",
            r"\b[a-zA-Z_][a-zA-Z0-9_]*\(\)",
            r"\b[a-zA-Z_][a-zA-Z0-9_]{2,}\b",
        ]
        symbols: List[str] = []
        for pattern in patterns:
            symbols.extend(re.findall(pattern, text))
        return cls._dedupe(symbols, limit=24)

    @classmethod
    def _extract_terms(cls, query: str) -> List[str]:
        tokens = re.findall(r"[a-zA-Z0-9_]{2,}|[\u4e00-\u9fff]{1,4}", (query or "").lower())
        return cls._dedupe(
            (
                token
                for token in tokens
                if token not in cls._STOP_WORDS and len(token.strip()) > 0
            ),
            limit=24,
        )

    def _expand_synonyms(self, terms: List[str]) -> List[str]:
        expansions: List[str] = []
        for term in terms:
            for key, values in self._SYNONYMS.items():
                if key in term or term in key:
                    expansions.extend(values)
        return self._dedupe(expansions, limit=self._max_keyword_queries)

    async def rewrite(self, query: str) -> QueryRewriteResult:
        original = (query or "").strip()
        if not original:
            return QueryRewriteResult(original_query="")

        symbols = self._extract_symbols(original)
        terms = self._extract_terms(original)
        synonym_terms = self._expand_synonyms(terms)

        keyword_queries = self._dedupe(
            [*symbols, *terms, *synonym_terms],
            limit=self._max_keyword_queries,
        )
        semantic_candidates = [
            original,
            " ".join(self._dedupe([*terms, *synonym_terms], limit=10)),
            " ".join(self._dedupe([*symbols, *terms], limit=10)),
        ]
        semantic_queries = [
            value for value in self._dedupe(semantic_candidates, self._max_semantic_queries)
            if value != original
        ]
        must_terms = self._dedupe([*symbols[:4], *terms[:6]], limit=8)

        return QueryRewriteResult(
            original_query=original,
            semantic_queries=semantic_queries,
            keyword_queries=keyword_queries,
            must_terms=must_terms,
            rewrite_reason="rule: extracted exact symbols, keywords and project/RAG synonyms",
        )
