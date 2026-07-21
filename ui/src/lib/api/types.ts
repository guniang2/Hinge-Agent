/**
 * API 统一响应格式
 */
export type ApiResponse<T = unknown> = {
  code: number;
  msg: string;
  data: T | null;
};

/**
 * 会话状态
 */
export type SessionStatus = "pending" | "running" | "waiting" | "completed";

/**
 * 执行状态
 */
export type ExecutionStatus = "pending" | "running" | "completed" | "failed";

/**
 * 工具事件状态
 */
export type ToolEventStatus = "calling" | "called";

/**
 * MCP 传输类型
 */
export type MCPTransport = "stdio" | "sse" | "streamable_http";

// ==================== 配置模块类型 ====================

/**
 * LLM 配置
 */
export type LLMConfig = {
  base_url?: string;
  api_key?: string;
  model_name?: string;
  temperature?: number;
  max_tokens?: number;
  [key: string]: unknown;
};

/**
 * Agent 通用配置
 */
export type AgentConfig = {
  max_iterations?: number;
  max_retries?: number;
  max_search_results?: number;
  max_context_tokens?: number;
  compact_trigger_tokens?: number;
  compact_recent_messages?: number;
  max_step_tool_calls?: number;
  max_task_tool_calls?: number;
  repeated_tool_call_threshold?: number;
  tool_history_window?: number;
  max_tool_cycle_length?: number;
  tool_cycle_repeat_threshold?: number;
  repeated_tool_result_threshold?: number;
  max_consecutive_tool_failures?: number;
  max_tool_result_chars?: number;
  structured_output_repeat_threshold?: number;
  max_task_seconds?: number;
  max_task_llm_tokens?: number;
  [key: string]: unknown;
};

/**
 * MCP 服务器列表项（GET 响应）
 */
export type ListMCPServerItem = {
  server_name: string;
  enabled: boolean;
  transport: MCPTransport;
  tools: string[];
};

/**
 * MCP 服务器列表响应
 */
export type MCPServersData = {
  mcp_servers: ListMCPServerItem[];
};

/**
 * MCP 服务器配置（POST 请求体中单个服务器的配置）
 */
export type MCPServerConfig = {
  transport?: MCPTransport;
  enabled?: boolean;
  description?: string | null;
  env?: Record<string, unknown> | null;
  command?: string | null;
  args?: string[] | null;
  url?: string | null;
  headers?: Record<string, unknown> | null;
  timeout_seconds?: number;
  max_retries?: number;
  circuit_breaker_failures?: number;
  circuit_breaker_reset_seconds?: number;
  [key: string]: unknown;
};

/**
 * MCP 配置（POST 新增 MCP 服务的请求体）
 */
export type MCPConfig = {
  mcpServers: Record<string, MCPServerConfig>;
  [key: string]: unknown;
};

/**
 * A2A 服务器列表项（GET 响应）
 */
export type ListA2AServerItem = {
  id: string;
  name: string;
  description: string;
  input_modes: string[];
  output_modes: string[];
  streaming: boolean;
  push_notifications: boolean;
  enabled: boolean;
};

/**
 * A2A 服务器列表响应
 */
export type A2AServersData = {
  a2a_servers: ListA2AServerItem[];
};

/**
 * 新增 A2A 服务器请求参数
 */
export type CreateA2AServerParams = {
  base_url: string;
  headers?: Record<string, unknown> | null;
  timeout_seconds?: number;
  max_retries?: number;
  circuit_breaker_failures?: number;
  circuit_breaker_reset_seconds?: number;
};

// ==================== 文件模块类型 ====================

/**
 * 文件信息
 */
export type FileInfo = {
  id: string;
  owner_id?: string;
  filename: string;
  filepath: string;
  key: string;
  extension: string;
  content_type: string;
  size: number;
  [key: string]: unknown;
};

/**
 * 文件上传请求参数
 */
export type FileUploadParams = {
  file: File;
  session_id?: string;
};

// ==================== 会话模块类型 ====================

/**
 * 会话信息
 */
export type Session = {
  session_id: string;
  title: string;
  latest_message: string;
  latest_message_at: string;
  status: SessionStatus;
  unread_message_count: number;
  [key: string]: unknown;
};

/**
 * 会话列表响应
 */
export type SessionsData = {
  sessions: Session[];
};

/**
 * 创建会话请求参数
 */
export type CreateSessionParams = {
  title?: string;
  [key: string]: unknown;
};

/**
 * 聊天消息
 */
export type ChatMessage = {
  role: "user" | "assistant" | "system";
  message: string;
  attachments?: Array<{
    file_id: string;
    filename: string;
    [key: string]: unknown;
  }>;
  [key: string]: unknown;
};

/**
 * 聊天请求参数
 * message 为空时用于流式拉取未完成任务的事件列表
 */
export type ChatParams = {
  message?: string;
  attachments?: string[];
  [key: string]: unknown;
};

/**
 * 会话详情（含事件列表，与 chat 流式响应格式一致）
 */
export type SessionDetail = Session & {
  events?: SSEEventData[];
};

/**
 * 计划步骤
 */
export type PlanStep = {
  id: string;
  description: string;
  status: ExecutionStatus;
  [key: string]: unknown;
};

/**
 * 计划事件
 */
export type PlanEvent = {
  steps: PlanStep[];
  [key: string]: unknown;
};

/**
 * 步骤事件
 */
export type StepEvent = {
  id: string;
  status: ExecutionStatus;
  description: string;
  [key: string]: unknown;
};

/**
 * 工具调用事件
 */
export type ToolEvent = {
  name: string;
  function: string;
  args: Record<string, unknown>;
  content?: unknown;
  status?: ToolEventStatus;
  [key: string]: unknown;
};

/**
 * SSE 事件类型
 */
export type SSEEventType =
  | "message"
  | "title"
  | "plan"
  | "step"
  | "tool"
  | "wait"
  | "cancelled"
  | "done"
  | "error";

/**
 * SSE 事件数据
 */
export type SSEEventData =
  | { type: "message"; data: ChatMessage }
  | { type: "title"; data: { title: string } }
  | { type: "plan"; data: PlanEvent }
  | { type: "step"; data: StepEvent }
  | { type: "tool"; data: ToolEvent }
  | { type: "wait"; data: Record<string, unknown> }
  | { type: "cancelled"; data: { reason?: string; [key: string]: unknown } }
  | { type: "done"; data: Record<string, unknown> }
  | {
      type: "error";
      data: {
        error: string;
        code?: string;
        details?: Record<string, unknown>;
      };
    };

/**
 * SSE 事件处理器
 */
export type SSEEventHandler = (event: SSEEventData) => void;

/**
 * 会话文件信息
 */
export type SessionFile = {
  id: string;
  filename: string;
  filepath: string;
  key: string;
  extension: string;
  content_type: string;
  size: number;
  [key: string]: unknown;
};

/**
 * 查看文件内容请求参数
 */
export type ViewFileParams = {
  filepath: string;
  [key: string]: unknown;
};

/**
 * 查看 Shell 输出请求参数
 */
export type ViewShellParams = {
  shell_session_id: string;
  [key: string]: unknown;
};

// ==================== 知识库模块类型 ====================

export type KnowledgeDocumentStatus =
  | "pending"
  | "indexing"
  | "indexed"
  | "failed"
  | "deleted";

export type KnowledgeDocument = {
  id: string;
  owner_id: string;
  session_id?: string | null;
  knowledge_base_id: string;
  title: string;
  source_uri?: string | null;
  version: number;
  status: KnowledgeDocumentStatus;
  index_task_id?: string | null;
  parser_status: string;
  vector_status: string;
  indexed_at?: string | null;
  last_error?: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
};

export type KnowledgeChunk = {
  id: string;
  document_id: string;
  owner_id: string;
  session_id?: string | null;
  knowledge_base_id: string;
  chunk_index: number;
  content: string;
  token_count: number;
  version: number;
  embedding_model?: string | null;
  embedding_dimension?: number | null;
  vector_status: string;
  metadata: Record<string, unknown>;
  created_at: string;
};

export type KnowledgeIndexTask = {
  id: string;
  document_id: string;
  owner_id: string;
  task_type: "parse" | "index" | "reindex" | "delete";
  status: "pending" | "running" | "succeeded" | "failed";
  attempt: number;
  error?: string | null;
  started_at?: string | null;
  finished_at?: string | null;
  created_at: string;
  updated_at: string;
};

export type KnowledgeSearchResult = {
  document_id: string;
  chunk_id: string;
  title: string;
  content: string;
  score: number;
  chunk_index: number;
  source_uri?: string | null;
  knowledge_base_id: string;
  metadata: Record<string, unknown>;
};

export type KnowledgeDocumentsData = {
  documents: KnowledgeDocument[];
  total: number;
  limit: number;
  offset: number;
};

export type KnowledgeDocumentDetail = {
  document: KnowledgeDocument;
  chunks: KnowledgeChunk[];
  index_tasks: KnowledgeIndexTask[];
};

export type KnowledgeIngestData = {
  document: KnowledgeDocument;
  chunk_count: number;
  vector_indexed: boolean;
};

export type KnowledgeIndexTasksData = {
  tasks: KnowledgeIndexTask[];
  total: number;
  limit: number;
  offset: number;
};

export type KnowledgeSearchData = {
  results: KnowledgeSearchResult[];
  citations: Array<{
    id: string;
    document_id: string;
    chunk_id: string;
    title: string;
    source_uri?: string | null;
    score: number;
  }>;
  answering_guidance: string;
};

export type KnowledgeEvalCase = {
  id?: string;
  query: string;
  knowledge_base_id?: string | null;
  session_id?: string | null;
  expected_document_ids?: string[];
  expected_chunk_ids?: string[];
  answer_keywords?: string[];
  generated_answer?: string | null;
  generated_citations?: string[];
  must_have_citations?: boolean;
};

export type KnowledgeEvalData = {
  summary: Record<string, unknown>;
  items: Array<Record<string, unknown>>;
};
