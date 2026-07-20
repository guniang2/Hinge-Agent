import logging
from functools import lru_cache

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.services.agent_service import AgentService
from app.application.services.app_config_service import AppConfigService
from app.application.services.file_service import FileService
from app.application.services.knowledge_service import KnowledgeService
from app.application.services.session_event_outbox_service import SessionEventOutboxService
from app.application.services.session_service import SessionService
from app.application.services.status_service import StatusService
from app.infrastructure.external.file_storage.cos_file_storage import CosFileStorage
from app.infrastructure.external.embedding.hash_embedding import HashEmbeddingProvider
from app.infrastructure.external.embedding.openai_embedding import OpenAIEmbeddingProvider
from app.infrastructure.external.health_checker.outbox_health_checker import OutboxHealthChecker
from app.infrastructure.external.health_checker.postgres_health_checker import PostgresHealthChecker
from app.infrastructure.external.health_checker.redis_health_checker import RedisHealthChecker
from app.infrastructure.external.json_parser.repair_json_parser import RepairJSONParser
from app.infrastructure.external.llm.openai_llm import OpenAILLM
from app.infrastructure.external.sandbox.docker_sandbox import DockerSandbox
from app.infrastructure.external.search.bing_search import BingSearchEngine
from app.infrastructure.external.task.redis_stream_task import RedisStreamTask
from app.infrastructure.repositories.file_app_config_repository import FileAppConfigRepository
from app.infrastructure.storage.cos import Cos, get_cos
from app.infrastructure.storage.postgres import get_db_session, get_uow
from app.infrastructure.storage.redis import RedisClient, get_redis
from core.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


def get_app_config_service() -> AppConfigService:
    """获取应用配置服务"""
    # 1.获取数据仓库并打印日志
    logger.info("加载获取AppConfigService")
    file_app_config_repository = FileAppConfigRepository(settings.app_config_filepath)

    # 2.实例化AppConfigService
    return AppConfigService(app_config_repository=file_app_config_repository)


def get_status_service(
        db_session: AsyncSession = Depends(get_db_session),
        redis_client: RedisClient = Depends(get_redis),
) -> StatusService:
    """获取状态服务"""
    # 1.初始化postgres和redis健康检查
    postgres_checker = PostgresHealthChecker(db_session)
    redis_checker = RedisHealthChecker(redis_client)
    outbox_checker = OutboxHealthChecker(get_session_event_outbox_service())

    # 2.创建服务并返回
    logger.info("加载获取StatusService")
    return StatusService(checkers=[postgres_checker, redis_checker, outbox_checker])


def get_file_service(
        cos: Cos = Depends(get_cos)
) -> FileService:
    # 1.初始化文件仓库和文件存储桶
    file_storage = CosFileStorage(
        bucket=settings.cos_bucket,
        cos=cos,
        uow_factory=get_uow,
    )

    # 2.构建服务并返回
    return FileService(
        uow_factory=get_uow,
        file_storage=file_storage,
        knowledge_service=get_knowledge_service(),
    )


def get_session_service() -> SessionService:
    return SessionService(uow_factory=get_uow, sandbox_cls=DockerSandbox)


@lru_cache()
def get_session_event_outbox_service() -> SessionEventOutboxService:
    return SessionEventOutboxService(uow_factory=get_uow)


def get_embedding_provider():
    """Create the configured embedding provider."""
    if settings.rag_embedding_provider.lower() == "openai":
        return OpenAIEmbeddingProvider(
            base_url=settings.rag_embedding_base_url,
            api_key=settings.rag_embedding_api_key,
            model_name=settings.rag_embedding_model,
            dimension=settings.rag_embedding_dimension,
        )
    return HashEmbeddingProvider(dimension=settings.rag_embedding_dimension)


def get_vector_store(embedding_dimension: int | None = None):
    """Create the configured vector store when Milvus is enabled."""
    if not settings.milvus_enabled:
        return None

    from app.infrastructure.external.vector_store.milvus_vector_store import MilvusVectorStore

    return MilvusVectorStore(
        uri=settings.milvus_uri,
        token=settings.milvus_token,
        db_name=settings.milvus_db_name,
        collection_name=settings.milvus_collection,
        dimension=embedding_dimension or settings.rag_embedding_dimension,
        metric_type=settings.milvus_metric_type,
    )


def get_reranker():
    """Create the configured second-stage RAG reranker."""
    if not settings.rag_reranker_enabled:
        return None
    if settings.rag_reranker_provider.lower() == "heuristic":
        from app.infrastructure.external.reranker.heuristic_reranker import HeuristicReranker

        return HeuristicReranker()
    logger.warning("未知RAG reranker provider: %s，已禁用reranker", settings.rag_reranker_provider)
    return None


def get_query_rewriter():
    """Create the configured RAG query rewriter."""
    if not settings.rag_query_rewrite_enabled:
        return None
    if settings.rag_query_rewrite_provider.lower() == "rule":
        from app.infrastructure.external.query_rewriter.rule_query_rewriter import RuleQueryRewriter

        return RuleQueryRewriter(
            max_semantic_queries=settings.rag_query_rewrite_max_semantic_queries,
            max_keyword_queries=settings.rag_query_rewrite_max_keyword_queries,
        )
    logger.warning("未知RAG query rewrite provider: %s，已禁用query rewrite", settings.rag_query_rewrite_provider)
    return None


def get_knowledge_service() -> KnowledgeService:
    embedding_provider = get_embedding_provider()
    vector_store = get_vector_store(embedding_provider.dimension)
    return KnowledgeService(
        uow_factory=get_uow,
        embedding_provider=embedding_provider,
        vector_store=vector_store,
        reranker=get_reranker(),
        query_rewriter=get_query_rewriter(),
    )


def get_agent_service(
        cos: Cos = Depends(get_cos),
) -> AgentService:
    # 1.获取应用配置信息(读取配置需要实时获取,所以不配置缓存)
    app_config_repository = FileAppConfigRepository(config_path=settings.app_config_filepath)
    app_config = app_config_repository.load()

    # 2.构建依赖实例
    llm = OpenAILLM(app_config.llm_config)
    file_storage = CosFileStorage(
        bucket=settings.cos_bucket,
        cos=cos,
        uow_factory=get_uow,
    )

    # 3.实例Agent服务并返回
    return AgentService(
        uow_factory=get_uow,
        llm=llm,
        agent_config=app_config.agent_config,
        mcp_config=app_config.mcp_config,
        a2a_config=app_config.a2a_config,
        sandbox_cls=DockerSandbox,
        task_cls=RedisStreamTask,
        json_parser=RepairJSONParser(),
        search_engine=BingSearchEngine(),
        file_storage=file_storage,
        embedding_provider=get_embedding_provider(),
        vector_store=get_vector_store(settings.rag_embedding_dimension),
        reranker=get_reranker(),
        query_rewriter=get_query_rewriter(),
    )
