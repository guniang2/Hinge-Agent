import { del, get, post } from "./fetch";
import type {
  KnowledgeDocumentDetail,
  KnowledgeDocumentsData,
  KnowledgeEvalCase,
  KnowledgeEvalData,
  KnowledgeIngestData,
  KnowledgeIndexTasksData,
  KnowledgeSearchData,
} from "./types";

type ListDocumentsParams = {
  knowledge_base_id?: string;
  status?: string;
  limit?: number;
  offset?: number;
};

type SearchParams = {
  query: string;
  knowledge_base_id?: string | null;
  session_id?: string | null;
  include_session?: boolean;
  top_k?: number;
};

type IngestTextParams = {
  title: string;
  content: string;
  knowledge_base_id?: string;
  chunking_rule?: string;
  session_id?: string | null;
  source_uri?: string | null;
  metadata?: Record<string, unknown>;
};

type IngestFileParams = {
  file: File;
  knowledge_base_id?: string;
  title?: string;
  chunking_rule?: string;
  session_id?: string | null;
  source_uri?: string | null;
  metadata?: Record<string, unknown>;
};

function cleanParams(params?: Record<string, string | number | boolean | undefined | null>) {
  const cleaned: Record<string, string | number | boolean> = {};
  Object.entries(params || {}).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== "") {
      cleaned[key] = value;
    }
  });
  return cleaned;
}

export const knowledgeApi = {
  ingestText: (params: IngestTextParams): Promise<KnowledgeIngestData> => {
    return post<KnowledgeIngestData>("/knowledge/documents/text", {
      knowledge_base_id: "default",
      chunking_rule: "recursive",
      metadata: {},
      ...params,
    });
  },

  ingestFile: (params: IngestFileParams): Promise<KnowledgeIngestData> => {
    const formData = new FormData();
    formData.append("file", params.file);
    formData.append("knowledge_base_id", params.knowledge_base_id || "default");
    formData.append("chunking_rule", params.chunking_rule || "structure");
    if (params.title) {
      formData.append("title", params.title);
    }
    if (params.session_id) {
      formData.append("session_id", params.session_id);
    }
    if (params.source_uri) {
      formData.append("source_uri", params.source_uri);
    }
    if (params.metadata && Object.keys(params.metadata).length > 0) {
      formData.append("metadata_json", JSON.stringify(params.metadata));
    }
    return post<KnowledgeIngestData>("/knowledge/documents/file", formData, { timeout: 120000 });
  },

  listDocuments: (params?: ListDocumentsParams): Promise<KnowledgeDocumentsData> => {
    return get<KnowledgeDocumentsData>("/knowledge/documents", cleanParams(params));
  },

  getDocument: (documentId: string): Promise<KnowledgeDocumentDetail> => {
    return get<KnowledgeDocumentDetail>(`/knowledge/documents/${documentId}`);
  },

  deleteDocument: (documentId: string): Promise<{ document: unknown }> => {
    return del<{ document: unknown }>(`/knowledge/documents/${documentId}`);
  },

  reindexDocument: (documentId: string): Promise<{ document: unknown; chunk_count: number; vector_indexed: boolean }> => {
    return post(`/knowledge/documents/${documentId}/reindex-vectors`, {});
  },

  listIndexTasks: (params?: { document_id?: string; limit?: number; offset?: number }): Promise<KnowledgeIndexTasksData> => {
    return get<KnowledgeIndexTasksData>("/knowledge/index-tasks", cleanParams(params));
  },

  search: (params: SearchParams): Promise<KnowledgeSearchData> => {
    return post<KnowledgeSearchData>("/knowledge/search", {
      include_session: true,
      top_k: 5,
      ...params,
    });
  },

  evaluate: (params: {
    cases: KnowledgeEvalCase[];
    knowledge_base_id?: string | null;
    session_id?: string | null;
    include_session?: boolean;
    top_k?: number;
  }): Promise<KnowledgeEvalData> => {
    return post<KnowledgeEvalData>("/knowledge/eval", {
      include_session: true,
      top_k: 5,
      ...params,
    });
  },
};
