import logging
import urllib.parse
from typing import Dict, Any

from fastapi import APIRouter, UploadFile, File, Depends, Request
from starlette.responses import StreamingResponse

from app.application.services.file_service import FileService
from app.domain.models.file import File as FileInfo
from app.interfaces.auth import CurrentUser, get_current_user
from app.interfaces.schemas import Response
from app.interfaces.service_dependencies import get_file_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/files", tags=["文件模块"])


@router.post(
    path="",
    response_model=Response[FileInfo],
    summary="对话文件上传接口",
    description="在对话接口中，将文件上传到cos对象存储和沙箱中"
)
async def upload_file(
        file: UploadFile = File(...),
        file_service: FileService = Depends(get_file_service),
        current_user: CurrentUser = Depends(get_current_user),
) -> Response[FileInfo]:
    """文件上传接口，传递文件返回文件的File信息"""
    fileinfo = await file_service.upload_file(upload_file=file, owner_id=current_user.user_id)
    return Response.success(
        msg="上传文件成功",
        data=fileinfo,
    )


@router.get(
    path="/{file_id}",
    response_model=Response[FileInfo],
    summary="获取文件信息接口",
    description="获取指定会话中对应文件的基础信息",
)
async def get_file_info(
        file_id: str,
        file_service: FileService = Depends(get_file_service),
        current_user: CurrentUser = Depends(get_current_user),
) -> Response[FileInfo]:
    """获取指定会话中对应文件的基础信息"""
    fileinfo = await file_service.get_file_info(file_id, owner_id=current_user.user_id)
    return Response.success(
        msg="获取文件信息成功",
        data=fileinfo,
    )


@router.get(
    path="/{file_id}/download-token",
    response_model=Response[Dict[str, Any]],
    summary="创建短期文件下载签名",
    description="为指定文件创建短期有效的签名下载链接",
)
async def create_download_token(
        file_id: str,
        request: Request,
        file_service: FileService = Depends(get_file_service),
        current_user: CurrentUser = Depends(get_current_user),
) -> Response[Dict[str, Any]]:
    """创建短期下载token"""
    token_data = await file_service.create_download_token(file_id, owner_id=current_user.user_id)
    token_data["download_url"] = str(
        request.url_for("signed_download_file", file_id=file_id)
    ) + f"?token={urllib.parse.quote(token_data['token'])}"
    return Response.success(msg="创建文件下载签名成功", data=token_data)


@router.get(
    path="/{file_id}/download",
    summary="文件下载接口",
    description="从沙箱or对象存储中下载指定的文件到本地",
)
async def download_file(
        file_id: str,
        file_service: FileService = Depends(get_file_service),
        current_user: CurrentUser = Depends(get_current_user),
) -> StreamingResponse:
    """下载指定会话中的指定文件"""
    # 1.调用服务获取文件源数据
    file_data, fileinfo = await file_service.download_file(file_id, owner_id=current_user.user_id)

    # 2.对文件中的中文名字进行url编码
    encoded_filename = urllib.parse.quote(fileinfo.filename)

    # 3.返回文件流数据
    return StreamingResponse(
        content=file_data,
        media_type=fileinfo.mime_type,
        headers={
            "Content-Disposition": f"attachment; filename*=utf-8''{encoded_filename}",
            "Content-Length": str(fileinfo.size)
        }
    )


@router.get(
    path="/{file_id}/signed-download",
    name="signed_download_file",
    summary="签名文件下载接口",
    description="使用短期签名下载指定文件",
)
async def signed_download_file(
        file_id: str,
        token: str,
        file_service: FileService = Depends(get_file_service),
) -> StreamingResponse:
    """使用短期签名下载文件"""
    file_data, fileinfo = await file_service.download_file_by_token(file_id, token=token)
    encoded_filename = urllib.parse.quote(fileinfo.filename)
    return StreamingResponse(
        content=file_data,
        media_type=fileinfo.mime_type,
        headers={
            "Content-Disposition": f"attachment; filename*=utf-8''{encoded_filename}",
            "Content-Length": str(fileinfo.size)
        }
    )
