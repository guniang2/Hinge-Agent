import base64
import hashlib
import hmac
import json
import logging
import time
import uuid
from typing import List, Callable, Type, Optional, Dict, Any, Tuple

from app.application.errors.exceptions import BadRequestError, NotFoundError, ServerRequestsError
from app.domain.external.sandbox import Sandbox
from app.domain.models.audit_log import AuditLog
from app.domain.models.event import BaseEvent
from app.domain.models.file import File
from app.domain.models.session import Session
from app.domain.repositories.uow import IUnitOfWork
from app.infrastructure.storage.redis import get_redis
from app.interfaces.schemas.session import FileReadResponse, ShellReadResponse
from core.config import get_settings

logger = logging.getLogger(__name__)


class SessionService:
    """会话服务"""

    def __init__(
            self,
            uow_factory: Callable[[], IUnitOfWork],
            sandbox_cls: Type[Sandbox],
    ) -> None:
        """构造函数，完成会话服务初始化"""
        self._uow_factory = uow_factory
        self._uow = uow_factory()
        self._sandbox_cls = sandbox_cls

    async def _audit(
            self,
            owner_id: str,
            action: str,
            session_id: str | None = None,
            status: str = "success",
            detail: Dict[str, Any] | None = None,
    ) -> None:
        """Write an audit log record without impacting the main request."""
        try:
            uow = self._uow_factory()
            async with uow:
                await uow.audit.save(AuditLog(
                    owner_id=owner_id,
                    session_id=session_id,
                    action=action,
                    resource_type="session",
                    resource_id=session_id,
                    status=status,
                    detail=detail or {},
                ))
        except Exception:
            pass

    @classmethod
    def _b64encode(cls, data: bytes) -> str:
        return base64.urlsafe_b64encode(data).decode("utf-8").rstrip("=")

    @classmethod
    def _b64decode(cls, data: str) -> bytes:
        padding = "=" * (-len(data) % 4)
        return base64.urlsafe_b64decode(data + padding)

    @classmethod
    def _vnc_token_secret(cls) -> bytes:
        return get_settings().vnc_token_secret.encode("utf-8")

    @classmethod
    def _vnc_token_key(cls, jti: str) -> str:
        return f"vnc:token:{jti}"

    async def _store_vnc_token_jti(self, jti: str, session_id: str, owner_id: str, ttl_seconds: int) -> None:
        """Store token id in Redis so VNC tokens can be consumed once."""
        if not get_settings().vnc_one_time_token_enabled:
            return

        value = json.dumps(
            {"session_id": session_id, "owner_id": owner_id},
            sort_keys=True,
            separators=(",", ":"),
        )
        stored = await get_redis().client.set(
            self._vnc_token_key(jti),
            value,
            ex=ttl_seconds,
            nx=True,
        )
        if not stored:
            raise BadRequestError("VNC访问令牌创建失败，请重试")

    async def _consume_vnc_token_jti(self, jti: str, session_id: str, owner_id: str) -> None:
        """Consume token id once from Redis and validate owner/session binding."""
        if not get_settings().vnc_one_time_token_enabled:
            return

        value = await get_redis().client.getdel(self._vnc_token_key(jti))
        if not value:
            raise BadRequestError("VNC访问令牌已使用或不存在")

        try:
            data = json.loads(value)
        except Exception:
            raise BadRequestError("VNC访问令牌状态无效")
        if data.get("session_id") != session_id or data.get("owner_id") != owner_id:
            raise BadRequestError("VNC访问令牌状态不匹配")

    async def create_session(self, owner_id: str = "local-user") -> Session:
        """创建一个空白的新任务会话"""
        logger.info(f"创建一个空白新任务会话")
        session = Session(title="新对话", owner_id=owner_id)
        async with self._uow:
            await self._uow.session.save(session)
        logger.info(f"成功创建一个新任务会话: {session.id}")
        return session

    async def get_all_sessions(self, owner_id: str = "local-user") -> List[Session]:
        """获取项目所有任务会话列表"""
        async with self._uow:
            return await self._uow.session.get_all(owner_id=owner_id)

    async def clear_unread_message_count(self, session_id: str, owner_id: str = "local-user") -> None:
        """清空指定会话未读消息数"""
        logger.info(f"清除会话[{session_id}]未读消息数")
        session = await self.get_session(session_id, owner_id)
        if not session:
            raise NotFoundError(f"会话[{session_id}]不存在, 清除未读消息数失败")
        async with self._uow:
            await self._uow.session.update_unread_message_count(session_id, 0)

    async def delete_session(self, session_id: str, owner_id: str = "local-user") -> None:
        """根据传递的会话id删除任务会话"""
        # 1.先检查会话是否存在
        logger.info(f"正在删除会话, 会话id: {session_id}")
        async with self._uow:
            session = await self._uow.session.get_by_id(session_id, owner_id=owner_id)
        if not session:
            logger.error(f"会话[{session_id}]不存在, 删除失败")
            raise NotFoundError(f"会话[{session_id}]不存在, 删除失败")

        # 2.根据传递的会话id删除会话
        async with self._uow:
            await self._uow.session.delete_by_id(session_id)
        logger.info(f"删除会话[{session_id}]成功")

    async def get_session(self, session_id: str, owner_id: str = "local-user") -> Optional[Session]:
        """获取指定会话详情信息"""
        async with self._uow:
            return await self._uow.session.get_by_id(session_id, owner_id=owner_id)

    async def get_session_events(
            self,
            session_id: str,
            owner_id: str = "local-user",
            cursor: Optional[int] = None,
            limit: Optional[int] = None,
    ) -> Tuple[List[BaseEvent], Optional[int]]:
        """分页获取指定会话事件。"""
        settings = get_settings()
        page_limit = limit or settings.session_event_page_default_limit
        page_limit = max(1, min(page_limit, settings.session_event_page_max_limit))
        async with self._uow:
            return await self._uow.session.get_events_page(
                session_id,
                owner_id=owner_id,
                cursor=cursor,
                limit=page_limit,
            )

    async def get_session_files(self, session_id: str, owner_id: str = "local-user") -> List[File]:
        """根据传递的会话id获取指定会话的文件列表信息"""
        logger.info(f"获取指定会话[{session_id}]下的文件列表信息")
        async with self._uow:
            session = await self._uow.session.get_by_id(session_id, owner_id=owner_id)
        if not session:
            raise RuntimeError(f"当前会话不存在[{session_id}], 请核实后重试")
        return session.files

    async def read_file(self, session_id: str, filepath: str, owner_id: str = "local-user") -> FileReadResponse:
        """根据传递的信息查看会话中指定文件的内容"""
        # 1.检查会话是否存在
        logger.info(f"获取会话[{session_id}]中的文件内容, 文件路径: {filepath}")
        async with self._uow:
            session = await self._uow.session.get_by_id(session_id, owner_id=owner_id)
        if not session:
            raise RuntimeError(f"当前会话不存在[{session_id}], 请核实后重试")

        # 2.根据沙箱id获取沙箱并判断是否存在
        if not session.sandbox_id:
            raise NotFoundError("当前会话无沙箱环境")
        sandbox = await self._sandbox_cls.get(session.sandbox_id)
        if not sandbox:
            raise NotFoundError("当前会话沙箱不存在或已销毁")

        # 3.调用沙箱读取文件内容
        result = await sandbox.read_file(filepath)
        if result.success:
            return FileReadResponse(**result.data)

        raise ServerRequestsError(result.message)

    async def read_shell_output(
            self,
            session_id: str,
            shell_session_id: str,
            owner_id: str = "local-user",
    ) -> ShellReadResponse:
        """根据传递的任务会话id+Shell会话id获取Shell执行结果"""
        # 1.检查会话是否存在
        logger.info(f"获取会话[{session_id}]中的Shell内容输出, Shell标识符: {shell_session_id}")
        async with self._uow:
            session = await self._uow.session.get_by_id(session_id, owner_id=owner_id)
        if not session:
            raise RuntimeError(f"当前会话不存在[{session_id}], 请核实后重试")

        # 2.根据沙箱id获取沙箱并判断是否存在
        if not session.sandbox_id:
            raise NotFoundError("当前会话无沙箱环境")
        sandbox = await self._sandbox_cls.get(session.sandbox_id)
        if not sandbox:
            raise NotFoundError("当前会话沙箱不存在或已销毁")

        # 3.调用沙箱查看shell内容
        result = await sandbox.read_shell_output(session_id=shell_session_id, console=True)
        if result.success:
            return ShellReadResponse(**result.data)

        raise ServerRequestsError(result.message)

    async def get_vnc_url(self, session_id: str, owner_id: str = "local-user") -> str:
        """获取指定会话的vnc链接"""
        # 1.检查会话是否存在
        logger.info(f"获取会话[{session_id}]的VNC链接")
        async with self._uow:
            session = await self._uow.session.get_by_id(session_id, owner_id=owner_id)
        if not session:
            raise RuntimeError(f"当前会话不存在[{session_id}], 请核实后重试")

        # 2.根据沙箱id获取沙箱并判断是否存在
        if not session.sandbox_id:
            raise NotFoundError("当前会话无沙箱环境")
        sandbox = await self._sandbox_cls.get(session.sandbox_id)
        if not sandbox:
            raise NotFoundError("当前会话沙箱不存在或已销毁")

        return sandbox.vnc_url

    async def create_vnc_token(self, session_id: str, owner_id: str = "local-user") -> Dict[str, Any]:
        """Create a short-lived signed token for VNC WebSocket access."""
        await self.get_vnc_url(session_id, owner_id=owner_id)
        settings = get_settings()
        expires_at = int(time.time()) + settings.vnc_token_ttl_seconds
        jti = str(uuid.uuid4())
        payload = {
            "session_id": session_id,
            "owner_id": owner_id,
            "exp": expires_at,
            "jti": jti,
        }
        payload_bytes = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        payload_part = self._b64encode(payload_bytes)
        signature = hmac.new(self._vnc_token_secret(), payload_part.encode("utf-8"), hashlib.sha256).digest()
        token = f"{payload_part}.{self._b64encode(signature)}"
        await self._store_vnc_token_jti(jti, session_id, owner_id, settings.vnc_token_ttl_seconds)
        await self._audit(
            owner_id=owner_id,
            action="vnc.token",
            session_id=session_id,
            detail={"ttl_seconds": settings.vnc_token_ttl_seconds},
        )
        return {
            "token": token,
            "expires_at": expires_at,
            "ttl_seconds": settings.vnc_token_ttl_seconds,
        }

    async def verify_vnc_token(self, session_id: str, token: str) -> str:
        """Verify VNC token and return the owner_id embedded in it."""
        try:
            payload_part, signature_part = token.split(".", 1)
            expected_signature = hmac.new(
                self._vnc_token_secret(),
                payload_part.encode("utf-8"),
                hashlib.sha256,
            ).digest()
            provided_signature = self._b64decode(signature_part)
            if not hmac.compare_digest(expected_signature, provided_signature):
                raise BadRequestError("VNC访问令牌签名无效")

            payload = json.loads(self._b64decode(payload_part).decode("utf-8"))
            if payload.get("session_id") != session_id:
                raise BadRequestError("VNC访问令牌会话不匹配")
            if int(payload.get("exp", 0)) < int(time.time()):
                raise BadRequestError("VNC访问令牌已过期")

            owner_id = str(payload.get("owner_id") or "")
            if not owner_id:
                raise BadRequestError("VNC访问令牌缺少资源归属信息")
            jti = str(payload.get("jti") or "")
            if not jti:
                raise BadRequestError("VNC访问令牌缺少一次性标识")
            await self._consume_vnc_token_jti(jti, session_id, owner_id)
            return owner_id
        except BadRequestError:
            raise
        except Exception:
            raise BadRequestError("VNC访问令牌无效")

    async def audit_vnc_connection(
            self,
            session_id: str,
            owner_id: str,
            status: str,
            detail: Dict[str, Any] | None = None,
    ) -> None:
        """Persist VNC connection audit events."""
        await self._audit(
            owner_id=owner_id,
            action="vnc.connect",
            session_id=session_id,
            status=status,
            detail=detail,
        )
