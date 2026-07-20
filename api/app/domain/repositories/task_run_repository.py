from datetime import datetime
from typing import List, Optional, Protocol

from app.domain.models.task_run import TaskRun, TaskRunStatus


class TaskRunRepository(Protocol):
    """Repository for persisted task run state."""

    async def save(self, task_run: TaskRun) -> None:
        """Create or update a task run."""
        ...

    async def get_by_id(self, task_id: str) -> Optional[TaskRun]:
        """Get a task run by id."""
        ...

    async def mark_status(
            self,
            task_id: str,
            status: TaskRunStatus,
            lease_owner: str | None = None,
            lease_expires_at: datetime | None = None,
            error: str | None = None,
    ) -> None:
        """Update task run status and lease metadata."""
        ...

    async def heartbeat(
            self,
            task_id: str,
            lease_owner: str,
            lease_expires_at: datetime,
    ) -> None:
        """Extend a running task lease."""
        ...

    async def mark_stale_running_as_recovering(self, now: datetime) -> List[TaskRun]:
        """Mark expired running leases as recovering and return affected runs."""
        ...
