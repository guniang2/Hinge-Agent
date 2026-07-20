from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text, text, PrimaryKeyConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base
from app.domain.models.task_run import TaskRun


class TaskRunModel(Base):
    """Persisted Agent task run state for crash recovery."""

    __tablename__ = "agent_task_runs"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_agent_task_runs_id"),
    )

    id: Mapped[str] = mapped_column(String(255), nullable=False, primary_key=True)
    session_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    owner_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        server_default=text("'local-user'::character varying"),
        index=True,
    )
    status: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        server_default=text("'pending'::character varying"),
        index=True,
    )
    lease_owner: Mapped[str] = mapped_column(String(255), nullable=True, index=True)
    lease_expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=True, index=True)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    error: Mapped[str] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP(0)"),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        onupdate=datetime.now,
        server_default=text("CURRENT_TIMESTAMP(0)"),
        index=True,
    )

    @classmethod
    def from_domain(cls, task_run: TaskRun) -> "TaskRunModel":
        """Create ORM model from domain task run."""
        return cls(**task_run.model_dump(mode="python", exclude={"created_at", "updated_at"}))

    def to_domain(self) -> TaskRun:
        """Convert ORM model to domain task run."""
        return TaskRun.model_validate(self, from_attributes=True)

    def update_from_domain(self, task_run: TaskRun) -> None:
        """Update ORM fields from domain model."""
        data = task_run.model_dump(mode="python", exclude={"created_at", "updated_at"})
        for field, value in data.items():
            setattr(self, field, value)
