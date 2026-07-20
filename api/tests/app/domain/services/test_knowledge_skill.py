import pytest

from app.domain.models.knowledge import KnowledgeSearchResult
from app.domain.models.event import Event, KnowledgeToolContent, ToolEvent, ToolEventStatus
from app.infrastructure.external.embedding.hash_embedding import HashEmbeddingProvider
from app.infrastructure.external.query_rewriter.rule_query_rewriter import RuleQueryRewriter
from app.infrastructure.external.reranker.heuristic_reranker import HeuristicReranker
from app.domain.services.skills.knowledge import KnowledgeSkill
from pydantic import TypeAdapter


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def test_chunk_text_uses_overlap_and_respects_max_chars() -> None:
    text = "A" * 240 + " " + "B" * 240

    chunks = KnowledgeSkill.chunk_text(text, max_chars=220, overlap_chars=20)

    assert len(chunks) >= 2
    assert all(len(chunk) <= 220 for chunk in chunks)
    assert chunks[0][-20:] in chunks[1]


def test_format_search_payload_adds_citations_and_guidance() -> None:
    result = KnowledgeSearchResult(
        document_id="doc-1",
        chunk_id="chunk-1",
        title="项目说明",
        content="RAG 作为 KnowledgeTool 暴露给 Agent。",
        score=3.2,
        chunk_index=0,
        source_uri="kb://project",
    )

    payload = KnowledgeSkill.format_search_payload([result])

    assert payload["results"][0]["document_id"] == "doc-1"
    assert payload["citations"][0]["id"] == "doc-1#chunk-0"
    assert "不要编造" in payload["answering_guidance"]


def test_knowledge_tool_content_round_trips_as_knowledge_content() -> None:
    event = ToolEvent(
        tool_call_id="call-1",
        tool_name="knowledge",
        function_name="knowledge_search",
        function_args={"query": "RAG"},
        tool_content=KnowledgeToolContent(
            knowledge_results=[{"document_id": "doc-1", "content": "RAG"}],
            citations=[{"id": "doc-1#chunk-0"}],
        ),
        status=ToolEventStatus.CALLED,
    )

    parsed = TypeAdapter(Event).validate_json(event.model_dump_json())

    assert isinstance(parsed.tool_content, KnowledgeToolContent)
    assert parsed.tool_content.knowledge_results[0]["document_id"] == "doc-1"


def test_hybrid_fuse_combines_lexical_and_vector_rankings() -> None:
    lexical = [
        KnowledgeSearchResult(
            document_id="doc-1",
            chunk_id="chunk-1",
            title="lexical",
            content="keyword hit",
            score=5.0,
            chunk_index=0,
            metadata={"retrieval_sources": ["lexical"], "lexical_score": 5.0},
        )
    ]
    vector = [
        KnowledgeSearchResult(
            document_id="doc-1",
            chunk_id="chunk-1",
            title="vector",
            content="semantic hit",
            score=0.8,
            chunk_index=0,
            metadata={"retrieval_sources": ["vector"], "vector_score": 0.8},
        ),
        KnowledgeSearchResult(
            document_id="doc-2",
            chunk_id="chunk-2",
            title="vector-only",
            content="semantic only",
            score=0.7,
            chunk_index=0,
            metadata={"retrieval_sources": ["vector"], "vector_score": 0.7},
        ),
    ]

    fused = KnowledgeSkill._hybrid_fuse(lexical, vector, top_k=2)

    assert fused[0].chunk_id == "chunk-1"
    assert fused[0].metadata["retrieval_mode"] == "hybrid"
    assert set(fused[0].metadata["retrieval_sources"]) == {"lexical", "vector"}


@pytest.mark.anyio
async def test_rule_query_rewriter_extracts_symbols_and_synonyms() -> None:
    rewriter = RuleQueryRewriter(max_semantic_queries=3, max_keyword_queries=8)

    rewrite = await rewriter.rewrite("AgentTaskRunner 上下文压缩失败会不会生成 ErrorEvent，max_retries 怎么处理？")

    assert rewrite.original_query.startswith("AgentTaskRunner")
    assert "AgentTaskRunner" in rewrite.keyword_queries
    assert "ErrorEvent" in rewrite.keyword_queries
    assert any(item in rewrite.keyword_queries for item in ["max_retries", "重试"])
    assert rewrite.all_semantic_queries()[0] == rewrite.original_query
    assert rewrite.rewrite_reason.startswith("rule:")


@pytest.mark.anyio
async def test_heuristic_reranker_promotes_query_matching_chunk() -> None:
    reranker = HeuristicReranker()
    candidates = [
        KnowledgeSearchResult(
            document_id="doc-1",
            chunk_id="chunk-1",
            title="普通说明",
            content="这里介绍登录流程。",
            score=2.0,
            chunk_index=0,
        ),
        KnowledgeSearchResult(
            document_id="doc-2",
            chunk_id="chunk-2",
            title="RAG eval",
            content="RAG eval 用固定问题集检查召回命中率和引用完整性。",
            score=1.0,
            chunk_index=0,
        ),
    ]

    ranked = await reranker.rerank("RAG eval 引用完整性", candidates, top_k=2)

    assert ranked[0].chunk_id == "chunk-2"
    assert ranked[0].metadata["reranker"] == "heuristic"


@pytest.mark.anyio
async def test_hash_embedding_provider_returns_fixed_dimension() -> None:
    provider = HashEmbeddingProvider(dimension=64)

    vectors = await provider.embed_texts(["RAG Milvus 混合检索"])

    assert len(vectors) == 1
    assert len(vectors[0]) == 64
    assert any(value != 0 for value in vectors[0])
