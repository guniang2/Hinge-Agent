import uuid
from datetime import datetime
from typing import Any, Dict

from pydantic import TypeAdapter
from sqlalchemy import DateTime, String, text, PrimaryKeyConstraint, BigInteger, Identity, Integer, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base
from app.domain.models.event import BaseEvent, Event


class SessionEventModel(Base):
    """Append-only session event table for query, replay, and audit."""

    __tablename__ = "session_events"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_session_events_id"),
    )

    id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    sequence: Mapped[int] = mapped_column(BigInteger, Identity(always=False), nullable=False, unique=True)
    session_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    owner_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        server_default=text("'local-user'::character varying"),
        index=True,
    )
    event_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    redis_event_id: Mapped[str] = mapped_column(String(255), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    trace_id: Mapped[str] = mapped_column(String(255), nullable=True, index=True)
    payload: Mapped[Dict[str, Any]] = mapped_column(JSONB, nullable=False)
    delivery_status: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        server_default=text("'published'::character varying"),
        index=True,
    )
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    last_delivery_error: Mapped[str] = mapped_column(String(1024), nullable=True)
    next_retry_at: Mapped[datetime] = mapped_column(DateTime, nullable=True, index=True)
    published_at: Mapped[datetime] = mapped_column(DateTime, nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP(0)"),
        index=True,
    )

    @classmethod
    def from_event(
            cls,
            session_id: str,
            owner_id: str,
            event: BaseEvent,
            delivery_status: str = "published",
            redis_event_id: str | None = None,
    ) -> "SessionEventModel":
        """Create ORM record from a domain event."""
        return cls(
            session_id=session_id,
            owner_id=owner_id,
            event_id=event.id,
            redis_event_id=redis_event_id,
            event_type=event.type,
            trace_id=event.trace_id,
            payload=event.model_dump(mode="json"),
            delivery_status=delivery_status,
        )

    def to_domain_event(self) -> Event:
        """Convert persisted payload to a typed domain event."""
        return TypeAdapter(Event).validate_python(self.payload)


class SessionEventDeadLetterModel(Base):
    """Dead-letter record for session events that cannot be delivered."""

    __tablename__ = "session_event_dead_letters"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_session_event_dead_letters_id"),
    )

    id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    session_event_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    session_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    owner_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    event_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    redis_event_id: Mapped[str] = mapped_column(String(255), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    trace_id: Mapped[str] = mapped_column(String(255), nullable=True, index=True)
    task_id: Mapped[str] = mapped_column(String(255), nullable=True, index=True)
    payload: Mapped[Dict[str, Any]] = mapped_column(JSONB, nullable=False)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    last_delivery_error: Mapped[str] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    dead_lettered_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP(0)"),
        index=True,
    )

    @classmethod
    def from_event_record(
            cls,
            record: SessionEventModel,
            task_id: str | None,
            error: str,
            retry_count: int,
    ) -> "SessionEventDeadLetterModel":
        """Create a dead-letter row from an outbox event."""
        return cls(
            session_event_id=record.id,
            session_id=record.session_id,
            owner_id=record.owner_id,
            event_id=record.event_id,
            redis_event_id=record.redis_event_id,
            event_type=record.event_type,
            trace_id=record.trace_id,
            task_id=task_id,
            payload=record.payload,
            retry_count=retry_count,
            last_delivery_error=error,
            created_at=record.created_at,
        )
