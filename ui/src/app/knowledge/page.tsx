'use client'

import { useEffect, useMemo, useRef, useState } from 'react'
import { FileText, FileUp, RefreshCcw, RotateCcw, Search, Trash2, Upload } from 'lucide-react'
import { toast } from 'sonner'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { knowledgeApi } from '@/lib/api/knowledge'
import type {
  KnowledgeDocument,
  KnowledgeDocumentDetail,
  KnowledgeEvalData,
  KnowledgeIndexTask,
  KnowledgeSearchData,
} from '@/lib/api/types'

const statusClass: Record<string, string> = {
  indexed: 'border-emerald-200 bg-emerald-50 text-emerald-700',
  indexing: 'border-blue-200 bg-blue-50 text-blue-700',
  pending: 'border-zinc-200 bg-zinc-50 text-zinc-700',
  failed: 'border-red-200 bg-red-50 text-red-700',
  deleted: 'border-zinc-300 bg-zinc-100 text-zinc-500',
  succeeded: 'border-emerald-200 bg-emerald-50 text-emerald-700',
  running: 'border-blue-200 bg-blue-50 text-blue-700',
}

function StatusBadge({ status }: { status: string }) {
  return (
    <Badge variant="outline" className={statusClass[status] || 'border-zinc-200 bg-white text-zinc-600'}>
      {status}
    </Badge>
  )
}

function formatTime(value?: string | null) {
  if (!value) return '-'
  return new Date(value).toLocaleString()
}

const defaultEvalCases = JSON.stringify(
  [
    {
      id: 'rag_eval_001',
      query: '上下文压缩失败后系统怎么处理？',
      expected_document_ids: [],
      expected_chunk_ids: [],
      answer_keywords: ['重试', 'ErrorEvent', '压缩'],
      generated_answer: '',
      generated_citations: [],
      must_have_citations: true,
    },
  ],
  null,
  2,
)

const chunkingRuleOptions = [
  { value: 'fixed', label: '固定长度 / Token 切分（配置量）' },
  { value: 'recursive', label: '递归字符分层切分' },
  { value: 'structure', label: '文档结构切分（标题 / 页面 / 表格）' },
]

export default function KnowledgePage() {
  const [documents, setDocuments] = useState<KnowledgeDocument[]>([])
  const [tasks, setTasks] = useState<KnowledgeIndexTask[]>([])
  const [selectedId, setSelectedId] = useState<string>('')
  const [detail, setDetail] = useState<KnowledgeDocumentDetail | null>(null)
  const [loading, setLoading] = useState(false)
  const [query, setQuery] = useState('')
  const [knowledgeBaseId, setKnowledgeBaseId] = useState('default')
  const [searchData, setSearchData] = useState<KnowledgeSearchData | null>(null)
  const [evalText, setEvalText] = useState(defaultEvalCases)
  const [evalData, setEvalData] = useState<KnowledgeEvalData | null>(null)
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [fileTitle, setFileTitle] = useState('')
  const [fileChunkingRule, setFileChunkingRule] = useState('structure')
  const [textTitle, setTextTitle] = useState('')
  const [textContent, setTextContent] = useState('')
  const [textChunkingRule, setTextChunkingRule] = useState('recursive')
  const [ingesting, setIngesting] = useState(false)
  const fileInputRef = useRef<HTMLInputElement | null>(null)

  const selectedDocument = useMemo(
    () => documents.find((document) => document.id === selectedId) || null,
    [documents, selectedId],
  )

  const activeKnowledgeBaseId = knowledgeBaseId.trim() || 'default'

  const refresh = async () => {
    setLoading(true)
    try {
      const [docsData, taskData] = await Promise.all([
        knowledgeApi.listDocuments({ knowledge_base_id: activeKnowledgeBaseId, limit: 100 }),
        knowledgeApi.listIndexTasks({ limit: 100 }),
      ])
      setDocuments(docsData.documents)
      setTasks(taskData.tasks)
      const nextSelectedId = docsData.documents.some((document) => document.id === selectedId)
        ? selectedId
        : docsData.documents[0]?.id || ''
      if (nextSelectedId !== selectedId) {
        setSelectedId(nextSelectedId)
      }
      if (!nextSelectedId) {
        setDetail(null)
      }
    } catch (error) {
      toast.error(error instanceof Error ? error.message : '加载知识库失败')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    refresh()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    if (!selectedId) {
      setDetail(null)
      return
    }
    knowledgeApi
      .getDocument(selectedId)
      .then(setDetail)
      .catch((error) => toast.error(error instanceof Error ? error.message : '加载文档详情失败'))
  }, [selectedId])

  const selectImportedDocument = async (documentId: string) => {
    await refresh()
    setSelectedId(documentId)
    setDetail(await knowledgeApi.getDocument(documentId))
  }

  const handleFileImport = async () => {
    if (!selectedFile) {
      toast.error('请选择要导入的文件')
      return
    }
    setIngesting(true)
    try {
      const result = await knowledgeApi.ingestFile({
        file: selectedFile,
        title: fileTitle.trim() || undefined,
        knowledge_base_id: activeKnowledgeBaseId,
        chunking_rule: fileChunkingRule,
      })
      toast.success(`已导入 ${result.chunk_count} 个知识片段`)
      setSelectedFile(null)
      setFileTitle('')
      setFileChunkingRule('structure')
      if (fileInputRef.current) {
        fileInputRef.current.value = ''
      }
      await selectImportedDocument(result.document.id)
    } catch (error) {
      toast.error(error instanceof Error ? error.message : '文件导入失败')
    } finally {
      setIngesting(false)
    }
  }

  const handleTextImport = async () => {
    if (!textTitle.trim() || !textContent.trim()) {
      toast.error('请输入标题和文本内容')
      return
    }
    setIngesting(true)
    try {
      const result = await knowledgeApi.ingestText({
        title: textTitle.trim(),
        content: textContent.trim(),
        knowledge_base_id: activeKnowledgeBaseId,
        chunking_rule: textChunkingRule,
        metadata: {
          source: 'manual_text',
        },
      })
      toast.success(`已导入 ${result.chunk_count} 个知识片段`)
      setTextTitle('')
      setTextContent('')
      setTextChunkingRule('recursive')
      await selectImportedDocument(result.document.id)
    } catch (error) {
      toast.error(error instanceof Error ? error.message : '文本导入失败')
    } finally {
      setIngesting(false)
    }
  }

  const handleSearch = async () => {
    if (!query.trim()) return
    try {
      const result = await knowledgeApi.search({
        query,
        knowledge_base_id: activeKnowledgeBaseId,
        top_k: 8,
      })
      setSearchData(result)
    } catch (error) {
      toast.error(error instanceof Error ? error.message : '搜索失败')
    }
  }

  const handleEval = async () => {
    try {
      const cases = JSON.parse(evalText)
      if (!Array.isArray(cases)) {
        throw new Error('评测集必须是 JSON 数组')
      }
      const result = await knowledgeApi.evaluate({
        cases,
        knowledge_base_id: activeKnowledgeBaseId,
        top_k: 8,
      })
      setEvalData(result)
    } catch (error) {
      toast.error(error instanceof Error ? error.message : 'RAG eval 执行失败')
    }
  }

  const handleReindex = async (documentId: string) => {
    try {
      await knowledgeApi.reindexDocument(documentId)
      toast.success('已触发重建索引')
      await refresh()
      if (selectedId === documentId) {
        setDetail(await knowledgeApi.getDocument(documentId))
      }
    } catch (error) {
      toast.error(error instanceof Error ? error.message : '重建索引失败')
    }
  }

  const handleDelete = async (documentId: string) => {
    try {
      await knowledgeApi.deleteDocument(documentId)
      toast.success('知识文档已删除')
      setSelectedId('')
      setDetail(null)
      await refresh()
    } catch (error) {
      toast.error(error instanceof Error ? error.message : '删除失败')
    }
  }

  return (
    <main className="h-full overflow-y-auto bg-[#f8f8f7]">
      <div className="mx-auto flex w-full max-w-7xl flex-col gap-4 px-6 py-5">
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-zinc-200 pb-4">
          <div>
            <h1 className="text-2xl font-semibold text-zinc-900">知识库管理</h1>
            <p className="mt-1 text-sm text-zinc-500">文档索引、检索调试、引用预览和 RAG eval</p>
          </div>
          <div className="flex items-center gap-2">
            <Input
              value={knowledgeBaseId}
              onChange={(event) => setKnowledgeBaseId(event.target.value)}
              className="h-9 w-44 bg-white"
              placeholder="knowledge_base_id"
            />
            <Button variant="outline" size="sm" onClick={refresh} disabled={loading}>
              <RefreshCcw className="h-4 w-4" />
              刷新
            </Button>
          </div>
        </header>

        <section className="grid gap-4 lg:grid-cols-[minmax(360px,0.9fr)_minmax(520px,1.4fr)]">
          <div className="rounded-md border border-zinc-200 bg-white">
            <div className="flex items-center gap-2 border-b border-zinc-200 px-4 py-3 text-sm font-medium text-zinc-900">
              <FileUp className="h-4 w-4" />
              文件导入
            </div>
            <div className="space-y-3 p-4">
              <Input
                value={fileTitle}
                onChange={(event) => setFileTitle(event.target.value)}
                placeholder="文档标题，默认使用文件名"
                className="bg-white"
              />
              <Input
                ref={fileInputRef}
                type="file"
                onChange={(event) => {
                  setSelectedFile(event.target.files?.[0] || null)
                  setFileChunkingRule('structure')
                }}
                className="bg-white"
              />
              <select
                value={fileChunkingRule}
                onChange={(event) => setFileChunkingRule(event.target.value)}
                className="h-9 w-full rounded-md border border-zinc-200 bg-white px-3 text-sm text-zinc-800 outline-none focus:border-zinc-400"
              >
                {chunkingRuleOptions.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
              <div className="flex items-center justify-between gap-3">
                <div className="min-w-0 truncate text-xs text-zinc-500">
                  {selectedFile ? `${selectedFile.name} · ${Math.ceil(selectedFile.size / 1024)} KB` : '未选择文件'}
                </div>
                <Button size="sm" onClick={handleFileImport} disabled={ingesting || !selectedFile}>
                  <Upload className="h-4 w-4" />
                  导入
                </Button>
              </div>
            </div>
          </div>

          <div className="rounded-md border border-zinc-200 bg-white">
            <div className="flex items-center gap-2 border-b border-zinc-200 px-4 py-3 text-sm font-medium text-zinc-900">
              <FileText className="h-4 w-4" />
              文本导入
            </div>
            <div className="grid gap-3 p-4 md:grid-cols-[200px_170px_1fr_auto]">
              <Input
                value={textTitle}
                onChange={(event) => setTextTitle(event.target.value)}
                placeholder="文档标题"
                className="bg-white"
              />
              <select
                value={textChunkingRule}
                onChange={(event) => setTextChunkingRule(event.target.value)}
                className="h-9 w-full rounded-md border border-zinc-200 bg-white px-3 text-sm text-zinc-800 outline-none focus:border-zinc-400"
              >
                {chunkingRuleOptions.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
              <Textarea
                value={textContent}
                onChange={(event) => setTextContent(event.target.value)}
                placeholder="粘贴要入库的文本"
                className="min-h-24 bg-white"
              />
              <Button className="self-start" onClick={handleTextImport} disabled={ingesting || !textTitle.trim() || !textContent.trim()}>
                <Upload className="h-4 w-4" />
                导入
              </Button>
            </div>
          </div>
        </section>

        <section className="grid gap-4 lg:grid-cols-[minmax(360px,0.9fr)_minmax(520px,1.4fr)]">
          <div className="rounded-md border border-zinc-200 bg-white">
            <div className="flex items-center justify-between border-b border-zinc-200 px-4 py-3">
              <div className="text-sm font-medium text-zinc-900">文档列表</div>
              <div className="text-xs text-zinc-500">{documents.length} 条</div>
            </div>
            <div className="max-h-[560px] overflow-y-auto">
              {documents.length === 0 ? (
                <div className="px-4 py-10 text-center text-sm text-zinc-500">暂无知识文档</div>
              ) : (
                documents.map((document) => (
                  <button
                    key={document.id}
                    type="button"
                    onClick={() => setSelectedId(document.id)}
                    className={`w-full border-b border-zinc-100 px-4 py-3 text-left hover:bg-zinc-50 ${
                      selectedId === document.id ? 'bg-zinc-50' : ''
                    }`}
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <div className="truncate text-sm font-medium text-zinc-900">{document.title}</div>
                        <div className="mt-1 truncate text-xs text-zinc-500">{document.id}</div>
                      </div>
                      <StatusBadge status={document.status} />
                    </div>
                    <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-zinc-500">
                      <span>{document.knowledge_base_id}</span>
                      <span>v{document.version}</span>
                      <span>vector: {document.vector_status}</span>
                    </div>
                  </button>
                ))
              )}
            </div>
          </div>

          <div className="flex flex-col gap-4">
            <section className="rounded-md border border-zinc-200 bg-white">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-zinc-200 px-4 py-3">
                <div>
                  <div className="text-sm font-medium text-zinc-900">文档详情</div>
                  <div className="text-xs text-zinc-500">{selectedDocument?.source_uri || selectedDocument?.id || '-'}</div>
                </div>
                {selectedDocument && (
                  <div className="flex gap-2">
                    <Button variant="outline" size="sm" onClick={() => handleReindex(selectedDocument.id)}>
                      <RotateCcw className="h-4 w-4" />
                      重建
                    </Button>
                    <Button variant="outline" size="sm" onClick={() => handleDelete(selectedDocument.id)}>
                      <Trash2 className="h-4 w-4" />
                      删除
                    </Button>
                  </div>
                )}
              </div>
              {detail ? (
                <div className="grid gap-4 p-4 xl:grid-cols-[1fr_1fr]">
                  <div className="space-y-2 text-sm">
                    <div className="flex justify-between gap-3">
                      <span className="text-zinc-500">状态</span>
                      <StatusBadge status={detail.document.status} />
                    </div>
                    <div className="flex justify-between gap-3">
                      <span className="text-zinc-500">parser</span>
                      <span>{detail.document.parser_status}</span>
                    </div>
                    <div className="flex justify-between gap-3">
                      <span className="text-zinc-500">vector</span>
                      <span>{detail.document.vector_status}</span>
                    </div>
                    <div className="flex justify-between gap-3">
                      <span className="text-zinc-500">indexed_at</span>
                      <span className="text-right">{formatTime(detail.document.indexed_at)}</span>
                    </div>
                    {detail.document.last_error && (
                      <div className="rounded-md border border-red-100 bg-red-50 p-3 text-xs text-red-700">
                        {detail.document.last_error}
                      </div>
                    )}
                  </div>
                  <div className="max-h-72 overflow-y-auto rounded-md border border-zinc-100">
                    {detail.chunks.map((chunk) => (
                      <div key={chunk.id} className="border-b border-zinc-100 p-3 last:border-b-0">
                        <div className="mb-2 flex items-center justify-between gap-2 text-xs text-zinc-500">
                          <span>chunk #{chunk.chunk_index}</span>
                          <span>{chunk.token_count} tokens</span>
                        </div>
                        <p className="line-clamp-4 text-sm leading-6 text-zinc-700">{chunk.content}</p>
                      </div>
                    ))}
                  </div>
                </div>
              ) : (
                <div className="px-4 py-10 text-center text-sm text-zinc-500">选择一个知识文档查看详情</div>
              )}
            </section>

            <section className="rounded-md border border-zinc-200 bg-white">
              <div className="border-b border-zinc-200 px-4 py-3 text-sm font-medium text-zinc-900">搜索调试</div>
              <div className="space-y-3 p-4">
                <div className="flex gap-2">
                  <Input
                    value={query}
                    onChange={(event) => setQuery(event.target.value)}
                    placeholder="输入 query 检查关键词、向量、RRF 和 reranker 结果"
                    className="bg-white"
                  />
                  <Button onClick={handleSearch}>
                    <Search className="h-4 w-4" />
                    搜索
                  </Button>
                </div>
                {searchData && (
                  <div className="space-y-2">
                    {searchData.results.map((result) => (
                      <div key={result.chunk_id} className="rounded-md border border-zinc-100 p-3">
                        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-zinc-500">
                          <span>{result.title} · chunk #{result.chunk_index}</span>
                          <span>score {result.score}</span>
                        </div>
                        <p className="mt-2 line-clamp-3 text-sm leading-6 text-zinc-700">{result.content}</p>
                        <div className="mt-2 text-xs text-zinc-500">
                          {String(result.metadata.retrieval_mode || 'lexical')} · matched {String(result.metadata.matched_query || '-')} · reranker {String(result.metadata.reranker || '-')}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </section>
          </div>
        </section>

        <section className="grid gap-4 lg:grid-cols-2">
          <div className="rounded-md border border-zinc-200 bg-white">
            <div className="border-b border-zinc-200 px-4 py-3 text-sm font-medium text-zinc-900">索引任务</div>
            <div className="max-h-80 overflow-y-auto">
              {tasks.length === 0 ? (
                <div className="px-4 py-10 text-center text-sm text-zinc-500">暂无索引任务</div>
              ) : (
                tasks.map((task) => (
                  <div key={task.id} className="border-b border-zinc-100 px-4 py-3 text-sm last:border-b-0">
                    <div className="flex items-center justify-between gap-3">
                      <span className="truncate font-medium text-zinc-800">{task.task_type}</span>
                      <StatusBadge status={task.status} />
                    </div>
                    <div className="mt-1 truncate text-xs text-zinc-500">{task.document_id}</div>
                    <div className="mt-1 text-xs text-zinc-500">attempt {task.attempt} · {formatTime(task.created_at)}</div>
                    {task.error && <div className="mt-2 rounded-md bg-red-50 p-2 text-xs text-red-700">{task.error}</div>}
                  </div>
                ))
              )}
            </div>
          </div>

          <div className="rounded-md border border-zinc-200 bg-white">
            <div className="flex items-center justify-between border-b border-zinc-200 px-4 py-3">
              <div className="text-sm font-medium text-zinc-900">RAG Eval</div>
              <Button variant="outline" size="sm" onClick={handleEval}>运行</Button>
            </div>
            <div className="space-y-3 p-4">
              <Textarea
                value={evalText}
                onChange={(event) => setEvalText(event.target.value)}
                className="min-h-44 font-mono text-xs"
              />
              {evalData && (
                <div className="rounded-md border border-zinc-100 p-3">
                  <div className="mb-2 text-sm font-medium text-zinc-900">评测摘要</div>
                  <pre className="max-h-64 overflow-auto whitespace-pre-wrap text-xs text-zinc-700">
                    {JSON.stringify(evalData.summary, null, 2)}
                  </pre>
                </div>
              )}
            </div>
          </div>
        </section>
      </div>
    </main>
  )
}
