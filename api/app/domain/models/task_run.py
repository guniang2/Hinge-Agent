import uuid
from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class TaskRunStatus(str, Enum):
    """Lifecycle status for an Agent task run."""

    PENDING = "pending"
    RUNNING = "running"
    WAITING = "waiting"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    RECOVERING = "recovering"


class TaskRun(BaseModel):
    """Persisted task run state used for lease and recovery."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    session_id: str
    owner_id: str = "local-user"
    status: TaskRunStatus = TaskRunStatus.PENDING
    lease_owner: Optional[str] = None
    lease_expires_at: Optional[datetime] = None
    attempt: int = 0
    error: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)
