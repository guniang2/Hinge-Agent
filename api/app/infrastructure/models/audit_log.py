import uuid
from datetime import datetime
from typing import Any, Dict

from sqlalchemy import DateTime, String, text, PrimaryKeyConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base
from app.domain.models.audit_log import AuditLog


class AuditLogModel(Base):
    """Append-only audit log table."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_audit_logs_id"),
    )

    id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    owner_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        server_default=text("'local-user'::character varying"),
        index=True,
    )
    session_id: Mapped[str] = mapped_column(String(255), nullable=True, index=True)
    trace_id: Mapped[str] = mapped_column(String(255), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    resource_type: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    resource_id: Mapped[str] = mapped_column(String(255), nullable=True, index=True)
    status: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        server_default=text("'success'::character varying"),
        index=True,
    )
    detail: Mapped[Dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP(0)"),
        index=True,
    )

    @classmethod
    def from_domain(cls, audit_log: AuditLog) -> "AuditLogModel":
        """Create ORM model from domain audit log."""
        return cls(**audit_log.model_dump(mode="json", exclude={"created_at"}))
