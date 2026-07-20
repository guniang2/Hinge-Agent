from datetime import datetime
from typing import List, Optional, Dict, Any, Tuple

from sqlalchemy import select, delete, update, func, cast, or_
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models.event import BaseEvent
from app.domain.models.file import File
from app.domain.models.memory import Memory
from app.domain.models.session import Session, SessionStatus
from app.domain.repositories.session_repository import SessionRepository
from app.infrastructure.models import SessionModel, SessionEventModel, SessionEventDeadLetterModel


class DBSessionRepository(SessionRepository):
    """基于Postgres数据库的会话仓库"""

    def __init__(self, db_session: AsyncSession) -> None:
        """构造函数，完成数据仓库的初始化"""
        self.db_session = db_session

    async def save(self, session: Session) -> None:
        """根据传递的领域模型更新或者新增会话"""
        # 1.根据id查询会话是否存在
        stmt = select(SessionModel).where(SessionModel.id == session.id)
        result = await self.db_session.execute(stmt)
        record = result.scalar_one_or_none()

        # 2.如果会话不存在则新建会话
        if not record:
            record = SessionModel.from_domain(session)
            self.db_session.add(record)
            return

        # 3.会话存在则更新会话
        record.update_from_domain(session)

    async def get_all(self, owner_id: Optional[str] = None) -> List[Session]:
        """获取所有会话列表"""
        # 1.构建sql查询所有记录
        stmt = select(SessionModel).order_by(SessionModel.latest_message_at.desc())
        if owner_id is not None:
            stmt = stmt.where(SessionModel.owner_id == owner_id)
        result = await self.db_session.execute(stmt)
        records = result.scalars().all()

        # 2.将数据循环遍历成Session
        return [record.to_domain() for record in records]

    async def get_by_id(self, session_id: str, owner_id: Optional[str] = None) -> Optional[Session]:
        """根据id查询会话"""
        # 1.根据id查询会话是否存在
        stmt = select(SessionModel).where(SessionModel.id == session_id)
        if owner_id is not None:
            stmt = stmt.where(SessionModel.owner_id == owner_id)
        result = await self.db_session.execute(stmt)
        record = result.scalar_one_or_none()

        # 2.判断会话记录是否存在并返回
        if record is None:
            return None

        session = record.to_domain()
        events_stmt = (
            select(SessionEventModel)
            .where(SessionEventModel.session_id == session_id)
            .order_by(SessionEventModel.sequence.asc(), SessionEventModel.created_at.asc())
        )
        events_result = await self.db_session.execute(events_stmt)
        event_records = events_result.scalars().all()
        if event_records:
            session.events = [event_record.to_domain_event() for event_record in event_records]
        return session

    async def get_events_page(
            self,
            session_id: str,
            owner_id: Optional[str] = None,
            cursor: Optional[int] = None,
            limit: int = 100,
    ) -> Tuple[List[BaseEvent], Optional[int]]:
        """分页获取会话事件"""
        owner_stmt = select(SessionModel.owner_id).where(SessionModel.id == session_id)
        if owner_id is not None:
            owner_stmt = owner_stmt.where(SessionModel.owner_id == owner_id)
        owner_result = await self.db_session.execute(owner_stmt)
        if owner_result.scalar_one_or_none() is None:
            return [], None

        page_limit = max(1, limit)
        stmt = (
            select(SessionEventModel)
            .where(SessionEventModel.session_id == session_id)
            .order_by(SessionEventModel.sequence.asc(), SessionEventModel.created_at.asc())
            .limit(page_limit + 1)
        )
        if cursor is not None:
            stmt = stmt.where(SessionEventModel.sequence > cursor)

        result = await self.db_session.execute(stmt)
        records = result.scalars().all()
        page_records = records[:page_limit]
        next_cursor = page_records[-1].sequence if len(records) > page_limit and page_records else None
        return [record.to_domain_event() for record in page_records], next_cursor

    async def delete_by_id(self, session_id: str) -> None:
        """根据传递的id删除会话"""
        # 1.构建删除语句
        stmt = delete(SessionModel).where(SessionModel.id == session_id)

        # 2.执行sql无需检查是否删除
        await self.db_session.execute(stmt)

    async def update_title(self, session_id: str, title: str) -> None:
        """更新会话标题"""
        # 1.构建更新语句并执行
        stmt = (
            update(SessionModel)
            .where(SessionModel.id == session_id)
            .values(title=title)
        )
        result = await self.db_session.execute(stmt)

        # 2.检查是否更新成功
        if result.rowcount == 0:
            raise ValueError(f"会话[{session_id}]不存在，请核实后重试")

    async def update_latest_message(self, session_id: str, message: str, timestamp: datetime) -> None:
        """更新会话最新消息"""
        # 1.构建更新语句并执行
        stmt = (
            update(SessionModel)
            .where(SessionModel.id == session_id)
            .values(
                latest_message=message,
                latest_message_at=timestamp,
            )
        )
        result = await self.db_session.execute(stmt)

        # 2.检查是否更新成功
        if result.rowcount == 0:
            raise ValueError(f"会话[{session_id}]不存在，请核实后重试")

    async def add_event(self, session_id: str, event: BaseEvent) -> None:
        """往会话中新增事件"""
        # 1.将event序列化为json
        event_data = event.model_dump(mode="json")
        owner_stmt = select(SessionModel.owner_id).where(SessionModel.id == session_id)
        owner_result = await self.db_session.execute(owner_stmt)
        owner_id = owner_result.scalar_one_or_none()
        if owner_id is None:
            raise ValueError(f"会话[{session_id}]不存在，请核实后重试")

        # 2.构建原子更新语句并执行
        stmt = (
            update(SessionModel)
            .where(SessionModel.id == session_id)
            .values(
                events=func.coalesce(SessionModel.events, cast([], JSONB)) + cast([event_data], JSONB),
            )
        )
        result = await self.db_session.execute(stmt)

        # 3.检查是否新增成功
        if result.rowcount == 0:
            raise ValueError(f"会话[{session_id}]不存在，请核实后重试")

        self.db_session.add(SessionEventModel.from_event(session_id, owner_id, event))

    async def add_event_outbox(self, session_id: str, event: BaseEvent) -> None:
        """往会话中新增待投递事件"""
        await self.add_event(session_id, event)
        record = await self._get_event_record(session_id, event.id)
        if record:
            record.delivery_status = "pending"
            record.redis_event_id = None
            record.published_at = None

    async def _get_event_record(self, session_id: str, event_id: str) -> Optional[SessionEventModel]:
        """Fetch the latest persisted event record by domain event id."""
        stmt = (
            select(SessionEventModel)
            .where(
                SessionEventModel.session_id == session_id,
                SessionEventModel.event_id == event_id,
            )
            .order_by(SessionEventModel.sequence.desc())
            .limit(1)
        )
        result = await self.db_session.execute(stmt)
        return result.scalar_one_or_none()

    async def mark_event_published(self, session_id: str, event_id: str, redis_event_id: str) -> None:
        """标记会话事件已成功投递到Redis Stream"""
        record = await self._get_event_record(session_id, event_id)
        if not record:
            return

        payload = dict(record.payload or {})
        payload["id"] = redis_event_id
        record.payload = payload
        record.event_id = redis_event_id
        record.redis_event_id = redis_event_id
        record.delivery_status = "published"
        record.last_delivery_error = None
        record.next_retry_at = None
        record.published_at = datetime.now()

    async def mark_event_delivery_failed(
            self,
            session_id: str,
            event_id: str,
            error: str,
            next_retry_at: Optional[datetime] = None,
    ) -> None:
        """标记会话事件投递到Redis Stream失败"""
        record = await self._get_event_record(session_id, event_id)
        if not record:
            return

        record.delivery_status = "failed"
        record.retry_count = (record.retry_count or 0) + 1
        record.last_delivery_error = error[:1024]
        record.next_retry_at = next_retry_at

    async def mark_event_dead_lettered(
            self,
            session_id: str,
            event_id: str,
            task_id: Optional[str],
            error: str,
            retry_count: Optional[int] = None,
    ) -> None:
        """将超过最大重试次数的会话事件转入死信表"""
        record = await self._get_event_record(session_id, event_id)
        if not record:
            return

        final_retry_count = retry_count if retry_count is not None else (record.retry_count or 0) + 1
        exists_stmt = (
            select(SessionEventDeadLetterModel)
            .where(SessionEventDeadLetterModel.session_event_id == record.id)
            .limit(1)
        )
        exists_result = await self.db_session.execute(exists_stmt)
        if exists_result.scalar_one_or_none() is None:
            self.db_session.add(SessionEventDeadLetterModel.from_event_record(
                record=record,
                task_id=task_id,
                error=error,
                retry_count=final_retry_count,
            ))

        record.delivery_status = "dead"
        record.retry_count = final_retry_count
        record.last_delivery_error = error[:1024]
        record.next_retry_at = None

    async def get_unpublished_events(
            self,
            limit: int = 100,
            now: Optional[datetime] = None,
    ) -> List[Dict[str, Any]]:
        """获取待补偿投递的会话事件"""
        now = now or datetime.now()
        stmt = (
            select(SessionEventModel, SessionModel.task_id)
            .join(SessionModel, SessionModel.id == SessionEventModel.session_id)
            .where(SessionEventModel.delivery_status.in_(["pending", "failed"]))
            .where(or_(SessionEventModel.next_retry_at.is_(None), SessionEventModel.next_retry_at <= now))
            .order_by(
                SessionEventModel.next_retry_at.asc().nullsfirst(),
                SessionEventModel.retry_count.asc(),
                SessionEventModel.sequence.asc(),
            )
            .limit(limit)
        )
        result = await self.db_session.execute(stmt)
        return [
            {
                "id": record.id,
                "session_id": record.session_id,
                "owner_id": record.owner_id,
                "event_id": record.event_id,
                "event_type": record.event_type,
                "trace_id": record.trace_id,
                "task_id": task_id,
                "payload": record.payload,
                "retry_count": record.retry_count,
                "created_at": record.created_at,
                "next_retry_at": record.next_retry_at,
            }
            for record, task_id in result.all()
        ]

    async def get_outbox_stats(self, now: Optional[datetime] = None) -> Dict[str, Any]:
        """获取outbox监控统计数据"""
        now = now or datetime.now()
        active_statuses = ["pending", "failed"]

        active_count_result = await self.db_session.execute(
            select(func.count())
            .select_from(SessionEventModel)
            .where(SessionEventModel.delivery_status.in_(active_statuses))
        )
        due_count_result = await self.db_session.execute(
            select(func.count())
            .select_from(SessionEventModel)
            .where(SessionEventModel.delivery_status.in_(active_statuses))
            .where(or_(SessionEventModel.next_retry_at.is_(None), SessionEventModel.next_retry_at <= now))
        )
        pending_count_result = await self.db_session.execute(
            select(func.count())
            .select_from(SessionEventModel)
            .where(SessionEventModel.delivery_status == "pending")
        )
        failed_count_result = await self.db_session.execute(
            select(func.count())
            .select_from(SessionEventModel)
            .where(SessionEventModel.delivery_status == "failed")
        )
        oldest_active_result = await self.db_session.execute(
            select(func.min(SessionEventModel.created_at))
            .where(SessionEventModel.delivery_status.in_(active_statuses))
        )
        dead_letter_count_result = await self.db_session.execute(
            select(func.count()).select_from(SessionEventDeadLetterModel)
        )
        latest_dead_letter_result = await self.db_session.execute(
            select(func.max(SessionEventDeadLetterModel.dead_lettered_at))
        )

        return {
            "active_count": active_count_result.scalar_one() or 0,
            "due_count": due_count_result.scalar_one() or 0,
            "pending_count": pending_count_result.scalar_one() or 0,
            "failed_count": failed_count_result.scalar_one() or 0,
            "oldest_active_created_at": oldest_active_result.scalar_one_or_none(),
            "dead_letter_count": dead_letter_count_result.scalar_one() or 0,
            "latest_dead_lettered_at": latest_dead_letter_result.scalar_one_or_none(),
        }

    async def add_file(self, session_id: str, file: File) -> None:
        """往会话中新增文件"""
        # 1.将file序列化为json
        file_data = file.model_dump(mode="json")

        # 2.构建原子更新语句并执行
        stmt = (
            update(SessionModel)
            .where(SessionModel.id == session_id)
            .values(
                files=func.coalesce(SessionModel.files, cast([], JSONB)) + cast([file_data], JSONB),
            )
        )
        result = await self.db_session.execute(stmt)

        # 3.检查是否新增成功
        if result.rowcount == 0:
            raise ValueError(f"会话[{session_id}]不存在，请核实后重试")

    async def remove_file(self, session_id: str, file_id: str) -> None:
        """移除会话中的指定文件"""
        # 1.查询会话记录并加锁
        stmt = select(SessionModel).where(SessionModel.id == session_id).with_for_update()
        result = await self.db_session.execute(stmt)
        record = result.scalar_one_or_none()

        # 2.检查会话记录是否存在
        if not record:
            raise ValueError(f"会话[{session_id}]不存在，请核实后重试")

        # 3.会话记录存在在，则在内存中过滤files
        if not record.files:
            return
        original_length = len(record.files)
        new_files = [file for file in record.files if file.get("id") != file_id]

        # 4.判断文件长度是否有变化
        if len(new_files) == original_length:
            return

        # 5.更新数据
        record.files = new_files

    async def get_file_by_path(self, session_id: str, filepath: str) -> Optional[File]:
        """根据文件路径获取文件信息"""
        # 1.构建语句查询文件列表
        stmt = select(SessionModel.files).where(SessionModel.id == session_id)
        result = await self.db_session.execute(stmt)
        files = result.scalar_one_or_none()

        # 2.判断是否为空，如果不存在则返回None
        if not files:
            return None

        # 3.遍历查找数据，如果最后没找到则返回空
        for file in files:
            if file.get("filepath", "") == filepath:
                return File(**file)

        return None

    async def update_status(self, session_id: str, status: SessionStatus) -> None:
        """更新会话状态"""
        # 1.构建更新语句并执行
        stmt = (
            update(SessionModel)
            .where(SessionModel.id == session_id)
            .values(status=status.value)
        )
        result = await self.db_session.execute(stmt)

        # 2.检查是否更新成功
        if result.rowcount == 0:
            raise ValueError(f"会话[{session_id}]不存在，请核实后重试")

    async def update_unread_message_count(self, session_id: str, count: int) -> None:
        """更新会话的未读消息数"""
        # 1.构建更新语句并执行
        stmt = (
            update(SessionModel)
            .where(SessionModel.id == session_id)
            .values(unread_message_count=count)
        )
        result = await self.db_session.execute(stmt)

        # 2.检查是否更新成功
        if result.rowcount == 0:
            raise ValueError(f"会话[{session_id}]不存在，请核实后重试")

    async def increment_unread_message_count(self, session_id: str) -> None:
        """新增会话的未读消息数"""
        # 1.构建新增未读消息数语句并更新
        stmt = (
            update(SessionModel)
            .where(SessionModel.id == session_id)
            .values(
                unread_message_count=func.coalesce(SessionModel.unread_message_count, 0) + 1,
            )
        )
        result = await self.db_session.execute(stmt)

        # 2.检查是否更新成功
        if result.rowcount == 0:
            raise ValueError(f"会话[{session_id}]不存在，请核实后重试")

    async def decrement_unread_message_count(self, session_id: str) -> None:
        """将会话中的未读消息数-1"""
        # 1.构建新增未读消息数语句并更新
        stmt = (
            update(SessionModel)
            .where(SessionModel.id == session_id)
            .values(
                # 2.核心逻辑：GREATEST((当前值-1), 0)避免出现负数
                unread_message_count=func.greatest(
                    func.coalesce(SessionModel.unread_message_count, 0) - 1,
                    0
                )
            )
        )
        result = await self.db_session.execute(stmt)

        # 3.检查是否更新成功
        if result.rowcount == 0:
            raise ValueError(f"会话[{session_id}]不存在，请核实后重试")

    async def save_memory(self, session_id: str, agent_name: str, memory: Memory) -> None:
        """存储或者更新会话中的记忆(字典直接覆盖)"""
        # 1.将memory转换成为json结构
        memory_data = memory.model_dump(mode="json")

        # 2.构建要打补丁的字典
        patch_data = {agent_name: memory_data}

        # 3.执行合并更新
        stmt = (
            update(SessionModel)
            .where(SessionModel.id == session_id)
            .values(
                memories=func.coalesce(SessionModel.memories, cast({}, JSONB)) + cast(patch_data, JSONB),
            )
        )
        result = await self.db_session.execute(stmt)

        # 4.检查是否更新成功
        if result.rowcount == 0:
            raise ValueError(f"会话[{session_id}]不存在，请核实后重试")

    async def get_memory(self, session_id: str, agent_name: str) -> Memory:
        """获取指定会话的agent记忆信息"""
        # 1.查询会话记忆信息
        stmt = (
            select(SessionModel.memories[agent_name])
            .where(SessionModel.id == session_id)
        )
        result = await self.db_session.execute(stmt)
        memory_data = result.scalar_one_or_none()

        # 2.如果存在记忆则直接返回
        if memory_data:
            return Memory(**memory_data)

        # 3.如果记忆不存在，则构建一个空记忆后返回
        return Memory(messages=[])
