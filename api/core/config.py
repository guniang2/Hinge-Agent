from functools import lru_cache
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Hinge-Agent后端中控配置信息，从.env或者环境变量中加载数据"""

    # 项目基础配置
    env: str = "development"
    log_level: str = "INFO"
    app_config_filepath: str = "config.yaml"

    # 认证与多用户隔离配置
    auth_enabled: bool = False
    default_user_id: str = "local-user"
    # 格式: user1:token1,user2:token2；auth_enabled=true 时必填
    auth_api_keys: str = ""

    # OpenTelemetry开关；未安装opentelemetry依赖时会自动降级为无操作
    tracing_enabled: bool = False
    tracing_service_name: str = "hinge-agent-api"

    # 数据库相关配置
    sqlalchemy_database_uri: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/hinge-agent"

    # Redis缓存配置
    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_db: int = 0
    redis_password: str | None = None
    redis_stream_maxlen: int = 10000

    # Cos腾讯云对象存储配置
    cos_secret_id: str = ""
    cos_secret_key: str = ""
    cos_region: str = ""
    cos_scheme: str = "https"
    cos_bucket: str = ""
    cos_domain: str = ""

    # 文件安全配置
    max_upload_file_size: int = 50 * 1024 * 1024
    # 逗号分隔，例如 ".txt,.md,.pdf,.png"；为空表示允许所有扩展名
    allowed_upload_extensions: str = ""
    download_token_ttl_seconds: int = 600
    file_download_token_secret: str = "change-me-in-production"
    vnc_token_ttl_seconds: int = 300
    vnc_token_secret: str = "change-me-in-production"
    vnc_connection_ttl_seconds: int = 3600
    vnc_one_time_token_enabled: bool = True
    # 逗号分隔，例如 https://example.com；为空表示开发环境不限制 Origin
    vnc_allowed_origins: str = ""

    # Sandbox配置
    sandbox_address: Optional[str] = None
    sandbox_image: Optional[str] = None
    sandbox_name_prefix: Optional[str] = None
    sandbox_ttl_minutes: Optional[int] = 60
    sandbox_network: Optional[str] = None
    dynamic_sandbox_enabled: bool = False
    sandbox_allowed_images: str = ""
    sandbox_mem_limit: Optional[str] = None
    sandbox_nano_cpus: Optional[int] = None
    sandbox_pids_limit: Optional[int] = None
    sandbox_read_only: bool = False
    sandbox_cap_drop: str = ""
    sandbox_security_opt: str = ""
    sandbox_network_disabled: bool = False
    sandbox_egress_allowlist: str = ""
    sandbox_chrome_args: Optional[str] = ""
    sandbox_https_proxy: Optional[str] = None
    sandbox_http_proxy: Optional[str] = None
    sandbox_no_proxy: Optional[str] = None

    # 浏览器自动化安全与稳定性
    browser_no_progress_threshold: int = 3

    # 任务恢复配置
    task_lease_seconds: int = 120

    # Outbox Relay配置
    outbox_worker_enabled: bool = True
    outbox_worker_batch_size: int = 100
    outbox_worker_poll_interval_seconds: int = 5
    outbox_max_retries: int = 5
    outbox_retry_base_seconds: int = 1
    outbox_retry_max_seconds: int = 60
    outbox_pending_alert_threshold: int = 100
    outbox_oldest_pending_alert_seconds: int = 300
    outbox_dead_letter_alert_threshold: int = 0
    outbox_alert_log_interval_seconds: int = 60

    # 事件分页配置
    session_event_page_default_limit: int = 100
    session_event_page_max_limit: int = 500

    # RAG知识库配置
    rag_chunk_max_chars: int = 1200
    rag_chunk_overlap_chars: int = 150
    rag_markdown_chunk_max_chars: int = 1800
    rag_markdown_chunk_overlap_chars: int = 120
    rag_code_chunk_max_chars: int = 2200
    rag_code_chunk_overlap_chars: int = 80
    rag_structured_chunk_max_chars: int = 1600
    rag_table_chunk_max_rows: int = 50
    rag_log_chunk_max_chars: int = 2400
    rag_default_top_k: int = 5
    rag_max_top_k: int = 10
    rag_embedding_provider: str = "hash"
    rag_embedding_base_url: str = "https://api.openai.com/v1"
    rag_embedding_api_key: str = ""
    rag_embedding_model: str = "text-embedding-3-small"
    rag_embedding_dimension: int = 384
    rag_hybrid_lexical_top_k: int = 20
    rag_hybrid_vector_top_k: int = 20
    rag_hybrid_rrf_k: int = 60
    rag_hybrid_lexical_weight: float = 0.45
    rag_hybrid_vector_weight: float = 0.55
    rag_reranker_enabled: bool = True
    rag_reranker_provider: str = "heuristic"
    rag_rerank_top_n: int = 20
    rag_query_rewrite_enabled: bool = True
    rag_query_rewrite_provider: str = "rule"
    rag_query_rewrite_max_semantic_queries: int = 3
    rag_query_rewrite_max_keyword_queries: int = 8
    rag_knowledge_upload_extensions: str = ".txt,.md,.csv,.json,.yaml,.yml,.py,.js,.ts,.tsx,.html,.css,.sql,.log"
    rag_knowledge_upload_max_file_size: int = 5 * 1024 * 1024
    rag_auto_index_uploads: bool = False
    rag_auto_index_extensions: str = ".txt,.md,.csv,.json,.yaml,.yml,.py,.js,.ts,.tsx,.html,.css,.sql,.log"
    rag_auto_index_max_file_size: int = 2 * 1024 * 1024
    rag_file_knowledge_base_id: str = "uploaded-files"

    # Milvus向量数据库配置
    milvus_enabled: bool = False
    milvus_uri: str = "http://localhost:19530"
    milvus_token: str = ""
    milvus_db_name: str = ""
    milvus_collection: str = "hinge_agent_knowledge"
    milvus_metric_type: str = "COSINE"

    # 使用pydantic v2的写法来完成环境变量信息的告知
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache()
def get_settings() -> Settings:
    """获取当前Hinge-Agent项目的配置信息，并对内容进行缓存，避免重复读取"""
    settings = Settings()
    return settings
