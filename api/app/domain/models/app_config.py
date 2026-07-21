import uuid
from enum import Enum
from typing import Dict, Optional, List, Any

from pydantic import BaseModel, HttpUrl, Field, ConfigDict, model_validator


class LLMConfig(BaseModel):
    """LLM提供商配置"""
    base_url: HttpUrl = "https://api.deepseek.com"  # 模型基础URL地址
    api_key: str = ""  # 模型API秘钥
    model_name: str = "deepseek-reasoner"  # 模型名字，默认使用deepseek-reasoner带推理的模型，传递tools会自动切换到deepseek-chat
    temperature: float = Field(0.7)  # 温度，默认设置为0.7
    max_tokens: int = Field(8192, ge=0)  # 最大输出token数，默认设置为deepseek-chat模型的最大输出限制


class AgentConfig(BaseModel):
    """Agent通用配置"""
    max_iterations: int = Field(default=100, gt=0, lt=1000)  # Agent最大迭代次数
    max_retries: int = Field(default=3, gt=1, lt=10)  # 最大重试次数
    max_search_results: int = Field(default=10, gt=1, lt=30)  # 最大搜索结果条数
    max_context_tokens: int = Field(default=64000, gt=4096)  # Agent记忆允许保留的最大上下文token估算值
    compact_trigger_tokens: int = Field(default=48000, gt=2048)  # 触发摘要式压缩的上下文token估算阈值
    compact_recent_messages: int = Field(default=12, gt=0, lt=100)  # 压缩后保留的最近消息数量
    max_step_tool_calls: int = Field(default=30, gt=0, lt=500)  # 单次Agent invoke允许的最大工具调用数
    max_task_tool_calls: int = Field(default=100, gt=0, lt=5000)  # 单个任务累计允许的最大工具调用数
    repeated_tool_call_threshold: int = Field(default=3, gt=1, lt=20)  # 同一工具+参数连续重复调用阈值
    tool_history_window: int = Field(default=24, gt=3, lt=500)  # 用于检测工具调用周期的历史窗口
    max_tool_cycle_length: int = Field(default=4, gt=1, lt=20)  # 能识别的最大工具调用周期长度
    tool_cycle_repeat_threshold: int = Field(default=2, gt=1, lt=10)  # 工具调用周期重复阈值
    repeated_tool_result_threshold: int = Field(default=3, gt=1, lt=20)  # 相同工具结果连续重复阈值
    max_consecutive_tool_failures: int = Field(default=3, gt=1, lt=20)  # 连续工具执行失败上限
    max_tool_result_chars: int = Field(default=100000, ge=1024, le=2000000)  # 发送给LLM的工具结果字符上限
    structured_output_repeat_threshold: int = Field(default=2, gt=1, lt=10)  # 相同无效结构化输出重试阈值
    max_task_seconds: int = Field(default=1800, ge=0, le=86400)  # 单任务运行时间预算，0表示不限制
    max_task_llm_tokens: int = Field(default=0, ge=0)  # 单个任务累计LLM token预算，0表示不限制


class MCPTransport(str, Enum):
    """MCP传输类型枚举"""
    STDIO = "stdio"  # 本地输入输出
    SSE = "sse"  # 流式事件
    STREAMABLE_HTTP = "streamable_http"  # 流式HTTP


class MCPServerConfig(BaseModel):
    """MCP服务配置"""
    # 通用配置字段
    transport: MCPTransport = MCPTransport.STREAMABLE_HTTP  # 传输协议
    enabled: bool = True  # 是否开启，默认为True
    description: Optional[str] = None  # 服务器描述
    env: Optional[Dict[str, Any]] = None  # 环境变量配置

    # stdio配置
    command: Optional[str] = None  # 启用命令
    args: Optional[List[str]] = None  # 命令参数

    # streamable_http&sse配置
    url: Optional[str] = None  # MCP服务URL地址
    headers: Optional[Dict[str, Any]] = None  # MCP服务请求头
    timeout_seconds: float = Field(default=30.0, gt=0)  # 单次连接/调用超时时间
    max_retries: int = Field(default=2, ge=0, le=10)  # MCP连接/调用最大重试次数
    circuit_breaker_failures: int = Field(default=3, ge=1, le=100)  # 连续失败熔断阈值
    circuit_breaker_reset_seconds: int = Field(default=60, ge=1)  # 熔断恢复探测时间

    model_config = ConfigDict(extra="allow")

    @model_validator(mode="after")
    def validate_mcp_server_config(self):
        """校验mcp_server_config的相关信息，包含url+command"""
        # 1.判断transport是否为sse/streamable_http
        if self.transport in [MCPTransport.SSE, MCPTransport.STREAMABLE_HTTP]:
            # 2.这两种模式需要传递url
            if not self.url:
                raise ValueError("在sse或streamable_http模式下必须传递url")

        # 3.判断transport是否为stdio类型
        if self.transport == MCPTransport.STDIO:
            # 4.stdio类型必须传递command
            if not self.command:
                raise ValueError("在stdio模式下必须传递command")

        return self


class MCPConfig(BaseModel):
    """应用MCP配置"""
    mcpServers: Dict[str, MCPServerConfig] = Field(default_factory=dict)

    model_config = ConfigDict(extra="allow", arbitrary_types_allowed=True)


class A2AServerConfig(BaseModel):
    """A2A服务配置"""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))  # 唯一标识
    base_url: str  # 服务基础URL
    enabled: bool = True  # 服务是否开启
    headers: Optional[Dict[str, Any]] = None  # 可选鉴权请求头，支持env://或secret://引用
    timeout_seconds: float = Field(default=30.0, gt=0)  # 单次调用超时时间
    max_retries: int = Field(default=2, ge=0, le=10)  # 调用最大重试次数
    circuit_breaker_failures: int = Field(default=3, ge=1, le=100)  # 连续失败熔断阈值
    circuit_breaker_reset_seconds: int = Field(default=60, ge=1)  # 熔断恢复探测时间


class A2AConfig(BaseModel):
    """A2A配置"""
    a2a_servers: List[A2AServerConfig] = Field(default_factory=list)


class AppConfig(BaseModel):
    """应用配置信息，包含Agent配置、LLM提供商配置、MCP配置、A2A配置"""
    config_version: int = 1  # 配置版本，每次通过接口修改配置时递增
    prompt_version: str = "default-v1"  # Prompt版本标识，用于灰度和回滚
    llm_config: LLMConfig  # 语言模型配置
    agent_config: AgentConfig  # Agent通用配置
    mcp_config: MCPConfig  # MCP服务配置
    a2a_config: A2AConfig  # A2A服务配置

    # Pydantic配置，允许传递额外的字段初始化
    model_config = ConfigDict(extra="allow")
