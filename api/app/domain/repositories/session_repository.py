from datetime import datetime
from typing import Protocol, List, Optional, Dict, Any, Tuple

from app.domain.models.event import BaseEvent
from app.domain.models.file import File
from app.domain.models.memory import Memory
from app.domain.models.session import Session, SessionStatus


class SessionRepository(Protocol):
    """会话仓库协议定义"""

    async def save(self, session: Session) -> None:
        """存储或更新传递进来的会话"""
        ...

    async def get_all(self, owner_id: Optional[str] = None) -> List[Session]:
        """获取所有会话列表信息"""
        ...

    async def get_by_id(self, session_id: str, owner_id: Optional[str] = None) -> Optional[Session]:
        """根据传递的会话id查询会话"""
        ...

    async def get_events_page(
            self,
            session_id: str,
            owner_id: Optional[str] = None,
            cursor: Optional[int] = None,
            limit: int = 100,
    ) -> Tuple[List[BaseEvent], Optional[int]]:
        """分页获取会话事件"""
        ...

    async def delete_by_id(self, session_id: str) -> None:
        """根据传递的会话id删除会话"""
        ...

    async def update_title(self, session_id: str, title: str) -> None:
        """根据传递的会话id+标题更新会话信息"""
        ...

    async def update_latest_message(self, session_id: str, message: str, timestamp: datetime) -> None:
        """根据传递的信息更新最新消息"""
        ...

    async def update_unread_message_count(self, session_id: str, count: int) -> None:
        """根据传递的信息更新未读消息数"""
        ...

    async def increment_unread_message_count(self, session_id: str) -> None:
        """根据传递的会话id新增未读消息数"""
        ...

    async def decrement_unread_message_count(self, session_id: str) -> None:
        """根据传递的会话id减少未读消息数"""
        ...

    async def update_status(self, session_id: str, status: SessionStatus) -> None:
        """根据传递的会话id更新会话状态"""
        ...

    async def add_event(self, session_id: str, event: BaseEvent) -> None:
        """往会话中新增事件"""
        ...

    async def add_event_outbox(self, session_id: str, event: BaseEvent) -> None:
        """往会话中新增待投递事件"""
        ...

    async def mark_event_published(self, session_id: str, event_id: str, redis_event_id: str) -> None:
        """标记会话事件已成功投递到Redis Stream"""
        ...

    async def mark_event_delivery_failed(
            self,
            session_id: str,
            event_id: str,
            error: str,
            next_retry_at: Optional[datetime] = None,
    ) -> None:
        """标记会话事件投递到Redis Stream失败"""
        ...

    async def mark_event_dead_lettered(
            self,
            session_id: str,
            event_id: str,
            task_id: Optional[str],
            error: str,
            retry_count: Optional[int] = None,
    ) -> None:
        """将超过最大重试次数的会话事件转入死信表"""
        ...

    async def get_unpublished_events(
            self,
            limit: int = 100,
            now: Optional[datetime] = None,
    ) -> List[Dict[str, Any]]:
        """获取待补偿投递的会话事件"""
        ...

    async def get_outbox_stats(self, now: Optional[datetime] = None) -> Dict[str, Any]:
        """获取outbox监控统计数据"""
        ...

    async def add_file(self, session_id: str, file: File) -> None:
        """往会话中新增文件"""
        ...

    async def remove_file(self, session_id: str, file_id: str) -> None:
        """根据传递的会话id+文件id移除文件"""
        ...

    async def get_file_by_path(self, session_id: str, filepath: str) -> Optional[File]:
        """查询会话中的文件信息"""
        ...

    async def save_memory(self, session_id: str, agent_name: str, memory: Memory) -> None:
        """更新or创建会话中指定Agent的记忆"""
        ...

    async def get_memory(self, session_id: str, agent_name: str) -> Memory:
        """根据传递的会话id+Agent名字获取记忆"""
        ...
