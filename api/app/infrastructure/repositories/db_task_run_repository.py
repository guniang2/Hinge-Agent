from datetime import datetime
from typing import List, Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models.task_run import TaskRun, TaskRunStatus
from app.domain.repositories.task_run_repository import TaskRunRepository
from app.infrastructure.models import TaskRunModel


class DBTaskRunRepository(TaskRunRepository):
    """PostgreSQL implementation for task run state."""

    def __init__(self, db_session: AsyncSession) -> None:
        self.db_session = db_session

    async def save(self, task_run: TaskRun) -> None:
        stmt = select(TaskRunModel).where(TaskRunModel.id == task_run.id)
        result = await self.db_session.execute(stmt)
        record = result.scalar_one_or_none()
        if not record:
            self.db_session.add(TaskRunModel.from_domain(task_run))
            return
        record.update_from_domain(task_run)

    async def get_by_id(self, task_id: str) -> Optional[TaskRun]:
        stmt = select(TaskRunModel).where(TaskRunModel.id == task_id)
        result = await self.db_session.execute(stmt)
        record = result.scalar_one_or_none()
        return record.to_domain() if record else None

    async def mark_status(
            self,
            task_id: str,
            status: TaskRunStatus,
            lease_owner: str | None = None,
            lease_expires_at: datetime | None = None,
            error: str | None = None,
    ) -> None:
        values = {
            "status": status.value,
            "lease_owner": lease_owner,
            "lease_expires_at": lease_expires_at,
            "error": error,
            "updated_at": datetime.now(),
        }

        stmt = update(TaskRunModel).where(TaskRunModel.id == task_id).values(**values)
        await self.db_session.execute(stmt)

    async def heartbeat(
            self,
            task_id: str,
            lease_owner: str,
            lease_expires_at: datetime,
    ) -> None:
        stmt = (
            update(TaskRunModel)
            .where(TaskRunModel.id == task_id)
            .values(
                status=TaskRunStatus.RUNNING.value,
                lease_owner=lease_owner,
                lease_expires_at=lease_expires_at,
                updated_at=datetime.now(),
            )
        )
        await self.db_session.execute(stmt)

    async def mark_stale_running_as_recovering(self, now: datetime) -> List[TaskRun]:
        stmt = (
            update(TaskRunModel)
            .where(
                TaskRunModel.status == TaskRunStatus.RUNNING.value,
                TaskRunModel.lease_expires_at.is_not(None),
                TaskRunModel.lease_expires_at < now,
            )
            .values(
                status=TaskRunStatus.RECOVERING.value,
                error="API进程中断或任务租约过期，等待恢复处理",
                updated_at=now,
            )
            .returning(TaskRunModel)
        )
        result = await self.db_session.execute(stmt)
        return [record.to_domain() for record in result.scalars().all()]
