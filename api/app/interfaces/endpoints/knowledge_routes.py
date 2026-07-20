import json
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile

from app.application.errors.exceptions import BadRequestError
from app.application.services.knowledge_service import KnowledgeService
from app.interfaces.auth import CurrentUser, get_current_user
from app.interfaces.schemas import Response
from app.interfaces.schemas.knowledge import (
    KnowledgeIngestTextRequest,
    KnowledgeIngestTextResponse,
    KnowledgeDocumentDetailResponse,
    KnowledgeDocumentListResponse,
    KnowledgeDocumentResponse,
    KnowledgeEvalRequest,
    KnowledgeEvalResponse,
    KnowledgeIndexTaskListResponse,
    KnowledgeReindexResponse,
    KnowledgeSearchRequest,
    KnowledgeSearchResponse,
)
from app.interfaces.service_dependencies import get_knowledge_service

router = APIRouter(prefix="/knowledge", tags=["知识库模块"])


@router.post(
    path="/documents/text",
    response_model=Response[KnowledgeIngestTextResponse],
    summary="录入文本知识文档",
    description="将文本切分成知识块并写入内部知识库，供Agent通过RAG工具检索。",
)
async def ingest_text_document(
        request: KnowledgeIngestTextRequest,
        knowledge_service: KnowledgeService = Depends(get_knowledge_service),
        current_user: CurrentUser = Depends(get_current_user),
) -> Response[KnowledgeIngestTextResponse]:
    """Ingest text into the knowledge base."""
    result = await knowledge_service.ingest_text(
        owner_id=current_user.user_id,
        title=request.title,
        content=request.content,
        knowledge_base_id=request.knowledge_base_id,
        chunking_rule=request.chunking_rule,
        session_id=request.session_id,
        source_uri=request.source_uri,
        metadata=request.metadata,
    )
    return Response.success(
        msg="知识文档录入成功",
        data=KnowledgeIngestTextResponse(**result),
    )


@router.post(
    path="/documents/file",
    response_model=Response[KnowledgeIngestTextResponse],
    summary="上传文件到知识库",
    description="将文本类文件导入指定知识库，完成文档切分、索引任务记录和向量写入。",
)
async def ingest_file_document(
        file: UploadFile = File(...),
        knowledge_base_id: str = Form(default="default"),
        chunking_rule: str = Form(default="structure"),
        title: Optional[str] = Form(default=None),
        session_id: Optional[str] = Form(default=None),
        source_uri: Optional[str] = Form(default=None),
        metadata_json: Optional[str] = Form(default=None),
        knowledge_service: KnowledgeService = Depends(get_knowledge_service),
        current_user: CurrentUser = Depends(get_current_user),
) -> Response[KnowledgeIngestTextResponse]:
    """Ingest an uploaded file into the knowledge base."""
    metadata = {}
    if metadata_json:
        try:
            parsed = json.loads(metadata_json)
        except json.JSONDecodeError as e:
            raise BadRequestError(f"metadata_json不是合法JSON: {str(e)}") from e
        if not isinstance(parsed, dict):
            raise BadRequestError("metadata_json必须是JSON对象")
        metadata = parsed

    result = await knowledge_service.ingest_file(
        owner_id=current_user.user_id,
        upload_file=file,
        knowledge_base_id=knowledge_base_id,
        title=title,
        chunking_rule=chunking_rule,
        session_id=session_id,
        source_uri=source_uri,
        metadata=metadata,
    )
    return Response.success(
        msg="知识库文件导入成功",
        data=KnowledgeIngestTextResponse(**result),
    )


@router.get(
    path="/documents",
    response_model=Response[KnowledgeDocumentListResponse],
    summary="获取知识文档列表",
    description="分页获取当前用户的知识文档，用于知识库管理页展示索引状态和版本信息。",
)
async def list_knowledge_documents(
        knowledge_base_id: Optional[str] = Query(default=None),
        status: Optional[str] = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        knowledge_service: KnowledgeService = Depends(get_knowledge_service),
        current_user: CurrentUser = Depends(get_current_user),
) -> Response[KnowledgeDocumentListResponse]:
    """List knowledge documents."""
    result = await knowledge_service.list_documents(
        owner_id=current_user.user_id,
        knowledge_base_id=knowledge_base_id,
        status=status,
        limit=limit,
        offset=offset,
    )
    return Response.success(
        msg="获取知识文档列表成功",
        data=KnowledgeDocumentListResponse(**result),
    )


@router.get(
    path="/documents/{document_id}",
    response_model=Response[KnowledgeDocumentDetailResponse],
    summary="获取知识文档详情",
    description="获取文档、chunk和最近索引任务信息，用于引用预览和索引排障。",
)
async def get_knowledge_document_detail(
        document_id: str,
        knowledge_service: KnowledgeService = Depends(get_knowledge_service),
        current_user: CurrentUser = Depends(get_current_user),
) -> Response[KnowledgeDocumentDetailResponse]:
    """Get a knowledge document detail."""
    result = await knowledge_service.get_document_detail(
        owner_id=current_user.user_id,
        document_id=document_id,
    )
    return Response.success(
        msg="获取知识文档详情成功",
        data=KnowledgeDocumentDetailResponse(**result),
    )


@router.get(
    path="/index-tasks",
    response_model=Response[KnowledgeIndexTaskListResponse],
    summary="获取知识索引任务列表",
    description="分页获取知识索引任务，用于展示失败原因和重试状态。",
)
async def list_knowledge_index_tasks(
        document_id: Optional[str] = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        knowledge_service: KnowledgeService = Depends(get_knowledge_service),
        current_user: CurrentUser = Depends(get_current_user),
) -> Response[KnowledgeIndexTaskListResponse]:
    """List knowledge index tasks."""
    result = await knowledge_service.list_index_tasks(
        owner_id=current_user.user_id,
        document_id=document_id,
        limit=limit,
        offset=offset,
    )
    return Response.success(
        msg="获取知识索引任务成功",
        data=KnowledgeIndexTaskListResponse(**result),
    )


@router.post(
    path="/search",
    response_model=Response[KnowledgeSearchResponse],
    summary="检索内部知识库",
    description="按用户和会话权限检索内部知识库片段。",
)
async def search_knowledge(
        request: KnowledgeSearchRequest,
        knowledge_service: KnowledgeService = Depends(get_knowledge_service),
        current_user: CurrentUser = Depends(get_current_user),
) -> Response[KnowledgeSearchResponse]:
    """Search the knowledge base."""
    result = await knowledge_service.search(
        owner_id=current_user.user_id,
        query=request.query,
        knowledge_base_id=request.knowledge_base_id,
        session_id=request.session_id,
        include_session=request.include_session,
        top_k=request.top_k,
    )
    return Response.success(
        msg="知识库检索成功",
        data=KnowledgeSearchResponse(**result),
    )


@router.post(
    path="/eval",
    response_model=Response[KnowledgeEvalResponse],
    summary="运行RAG评测",
    description="用固定问题集评测当前知识库检索命中率、排序质量、引用完整性和幻觉风险。",
)
async def evaluate_knowledge(
        request: KnowledgeEvalRequest,
        knowledge_service: KnowledgeService = Depends(get_knowledge_service),
        current_user: CurrentUser = Depends(get_current_user),
) -> Response[KnowledgeEvalResponse]:
    """Run RAG eval cases."""
    result = await knowledge_service.evaluate(
        owner_id=current_user.user_id,
        cases=[case.model_dump(mode="json") for case in request.cases],
        knowledge_base_id=request.knowledge_base_id,
        session_id=request.session_id,
        include_session=request.include_session,
        top_k=request.top_k,
    )
    return Response.success(
        msg="RAG评测完成",
        data=KnowledgeEvalResponse(**result),
    )


@router.delete(
    path="/documents/{document_id}",
    response_model=Response[KnowledgeDocumentResponse],
    summary="删除知识文档",
    description="删除PostgreSQL中的知识文档/分块，并同步删除Milvus向量。",
)
async def delete_knowledge_document(
        document_id: str,
        knowledge_service: KnowledgeService = Depends(get_knowledge_service),
        current_user: CurrentUser = Depends(get_current_user),
) -> Response[KnowledgeDocumentResponse]:
    """Delete a knowledge document."""
    result = await knowledge_service.delete_document(
        owner_id=current_user.user_id,
        document_id=document_id,
    )
    return Response.success(
        msg="知识文档删除成功",
        data=KnowledgeDocumentResponse(**result),
    )


@router.post(
    path="/documents/{document_id}/reindex-vectors",
    response_model=Response[KnowledgeReindexResponse],
    summary="重建知识文档向量索引",
    description="读取PostgreSQL中的知识分块，重新生成Embedding并写入Milvus。",
)
async def reindex_knowledge_document_vectors(
        document_id: str,
        knowledge_service: KnowledgeService = Depends(get_knowledge_service),
        current_user: CurrentUser = Depends(get_current_user),
) -> Response[KnowledgeReindexResponse]:
    """Rebuild vector index for a knowledge document."""
    result = await knowledge_service.reindex_document_vectors(
        owner_id=current_user.user_id,
        document_id=document_id,
    )
    return Response.success(
        msg="知识文档向量索引重建完成",
        data=KnowledgeReindexResponse(**result),
    )
