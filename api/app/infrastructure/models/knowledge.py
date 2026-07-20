import uuid
from datetime import datetime
from typing import Any, Dict, Optional

from sqlalchemy import DateTime, Integer, PrimaryKeyConstraint, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base
from ...domain.models.knowledge import KnowledgeChunk, KnowledgeDocument, KnowledgeIndexTask


class KnowledgeDocumentModel(Base):
    """Knowledge document ORM model."""

    __tablename__ = "knowledge_documents"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_knowledge_documents_id"),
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
    )
    session_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    knowledge_base_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        server_default=text("'default'::character varying"),
    )
    title: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        server_default=text("''::character varying"),
    )
    source_uri: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        server_default=text("'pending'::character varying"),
    )
    index_task_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    parser_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        server_default=text("'pending'::character varying"),
    )
    vector_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        server_default=text("'pending'::character varying"),
    )
    indexed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[Dict[str, Any]] = mapped_column(
        "metadata",
        JSONB,
        nullable=False,
        server_default=text("'{}'::jsonb"),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        onupdate=datetime.now,
        server_default=text("CURRENT_TIMESTAMP(0)"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP(0)"),
    )

    @classmethod
    def from_domain(cls, document: KnowledgeDocument) -> "KnowledgeDocumentModel":
        """Build an ORM record from a domain document."""
        data = document.model_dump(
            mode="python",
            exclude={"metadata", "created_at", "updated_at"},
        )
        return cls(**data, metadata_json=document.metadata)

    def to_domain(self) -> KnowledgeDocument:
        """Convert ORM record to domain document."""
        return KnowledgeDocument(
            id=self.id,
            owner_id=self.owner_id,
            session_id=self.session_id,
            knowledge_base_id=self.knowledge_base_id,
            title=self.title,
            source_uri=self.source_uri,
            version=self.version,
            status=self.status,
            index_task_id=self.index_task_id,
            parser_status=self.parser_status,
            vector_status=self.vector_status,
            indexed_at=self.indexed_at,
            last_error=self.last_error,
            metadata=self.metadata_json or {},
            created_at=self.created_at,
            updated_at=self.updated_at,
        )

    def update_from_domain(self, document: KnowledgeDocument) -> None:
        """Update ORM record from domain document."""
        data = document.model_dump(
            mode="python",
            exclude={"metadata", "created_at", "updated_at"},
        )
        for field, value in data.items():
            setattr(self, field, value)
        self.metadata_json = document.metadata


class KnowledgeChunkModel(Base):
    """Knowledge chunk ORM model."""

    __tablename__ = "knowledge_chunks"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_knowledge_chunks_id"),
    )

    id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    document_id: Mapped[str] = mapped_column(String(255), nullable=False)
    owner_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        server_default=text("'local-user'::character varying"),
    )
    session_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    knowledge_base_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        server_default=text("'default'::character varying"),
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    content: Mapped[str] = mapped_column(Text, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    embedding_model: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    embedding_dimension: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    vector_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        server_default=text("'pending'::character varying"),
    )
    metadata_json: Mapped[Dict[str, Any]] = mapped_column(
        "metadata",
        JSONB,
        nullable=False,
        server_default=text("'{}'::jsonb"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP(0)"),
    )

    @classmethod
    def from_domain(cls, chunk: KnowledgeChunk) -> "KnowledgeChunkModel":
        """Build an ORM record from a domain chunk."""
        data = chunk.model_dump(mode="python", exclude={"metadata", "created_at"})
        return cls(**data, metadata_json=chunk.metadata)

    def to_domain(self) -> KnowledgeChunk:
        """Convert ORM record to domain chunk."""
        return KnowledgeChunk(
            id=self.id,
            document_id=self.document_id,
            owner_id=self.owner_id,
            session_id=self.session_id,
            knowledge_base_id=self.knowledge_base_id,
            chunk_index=self.chunk_index,
            content=self.content,
            token_count=self.token_count,
            version=self.version,
            embedding_model=self.embedding_model,
            embedding_dimension=self.embedding_dimension,
            vector_status=self.vector_status,
            metadata=self.metadata_json or {},
            created_at=self.created_at,
        )

    def update_from_domain(self, chunk: KnowledgeChunk) -> None:
        """Update ORM record from domain chunk."""
        data = chunk.model_dump(mode="python", exclude={"metadata", "created_at"})
        for field, value in data.items():
            setattr(self, field, value)
        self.metadata_json = chunk.metadata


class KnowledgeIndexTaskModel(Base):
    """Knowledge index task ORM model."""

    __tablename__ = "knowledge_index_tasks"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_knowledge_index_tasks_id"),
    )

    id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    document_id: Mapped[str] = mapped_column(String(255), nullable=False)
    owner_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        server_default=text("'local-user'::character varying"),
    )
    task_type: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        server_default=text("'index'::character varying"),
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        server_default=text("'pending'::character varying"),
    )
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        onupdate=datetime.now,
        server_default=text("CURRENT_TIMESTAMP(0)"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP(0)"),
    )

    @classmethod
    def from_domain(cls, task: KnowledgeIndexTask) -> "KnowledgeIndexTaskModel":
        """Build an ORM record from a domain index task."""
        return cls(**task.model_dump(mode="python", exclude={"created_at", "updated_at"}))

    def to_domain(self) -> KnowledgeIndexTask:
        """Convert ORM record to domain index task."""
        return KnowledgeIndexTask(
            id=self.id,
            document_id=self.document_id,
            owner_id=self.owner_id,
            task_type=self.task_type,
            status=self.status,
            attempt=self.attempt,
            error=self.error,
            started_at=self.started_at,
            finished_at=self.finished_at,
            created_at=self.created_at,
            updated_at=self.updated_at,
        )

    def update_from_domain(self, task: KnowledgeIndexTask) -> None:
        """Update ORM record from a domain index task."""
        data = task.model_dump(mode="python", exclude={"created_at", "updated_at"})
        for field, value in data.items():
            setattr(self, field, value)
