from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "g4c5d6e7f8a9"
down_revision: Union[str, Sequence[str], None] = "f3b4c5d6e7a8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "knowledge_documents",
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
    )
    op.add_column(
        "knowledge_documents",
        sa.Column(
            "status",
            sa.String(length=32),
            server_default=sa.text("'indexed'::character varying"),
            nullable=False,
        ),
    )
    op.add_column("knowledge_documents", sa.Column("index_task_id", sa.String(length=255), nullable=True))
    op.add_column(
        "knowledge_documents",
        sa.Column(
            "parser_status",
            sa.String(length=32),
            server_default=sa.text("'parsed'::character varying"),
            nullable=False,
        ),
    )
    op.add_column(
        "knowledge_documents",
        sa.Column(
            "vector_status",
            sa.String(length=32),
            server_default=sa.text("'disabled'::character varying"),
            nullable=False,
        ),
    )
    op.add_column("knowledge_documents", sa.Column("indexed_at", sa.DateTime(), nullable=True))
    op.add_column("knowledge_documents", sa.Column("last_error", sa.Text(), nullable=True))
    op.create_index("ix_knowledge_documents_status", "knowledge_documents", ["status"])
    op.create_index("ix_knowledge_documents_index_task_id", "knowledge_documents", ["index_task_id"])

    op.add_column(
        "knowledge_chunks",
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
    )
    op.add_column("knowledge_chunks", sa.Column("embedding_model", sa.String(length=255), nullable=True))
    op.add_column("knowledge_chunks", sa.Column("embedding_dimension", sa.Integer(), nullable=True))
    op.add_column(
        "knowledge_chunks",
        sa.Column(
            "vector_status",
            sa.String(length=32),
            server_default=sa.text("'disabled'::character varying"),
            nullable=False,
        ),
    )
    op.create_index("ix_knowledge_chunks_vector_status", "knowledge_chunks", ["vector_status"])
    op.create_index("ix_knowledge_chunks_version", "knowledge_chunks", ["version"])

    op.create_table(
        "knowledge_index_tasks",
        sa.Column("id", sa.String(length=255), nullable=False),
        sa.Column("document_id", sa.String(length=255), nullable=False),
        sa.Column(
            "owner_id",
            sa.String(length=255),
            server_default=sa.text("'local-user'::character varying"),
            nullable=False,
        ),
        sa.Column(
            "task_type",
            sa.String(length=32),
            server_default=sa.text("'index'::character varying"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=32),
            server_default=sa.text("'pending'::character varying"),
            nullable=False,
        ),
        sa.Column("attempt", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP(0)"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP(0)"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_knowledge_index_tasks_id"),
    )
    op.create_index("ix_knowledge_index_tasks_document_id", "knowledge_index_tasks", ["document_id"])
    op.create_index("ix_knowledge_index_tasks_owner_id", "knowledge_index_tasks", ["owner_id"])
    op.create_index("ix_knowledge_index_tasks_status", "knowledge_index_tasks", ["status"])
    op.create_index("ix_knowledge_index_tasks_created_at", "knowledge_index_tasks", ["created_at"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_knowledge_index_tasks_created_at", table_name="knowledge_index_tasks")
    op.drop_index("ix_knowledge_index_tasks_status", table_name="knowledge_index_tasks")
    op.drop_index("ix_knowledge_index_tasks_owner_id", table_name="knowledge_index_tasks")
    op.drop_index("ix_knowledge_index_tasks_document_id", table_name="knowledge_index_tasks")
    op.drop_table("knowledge_index_tasks")

    op.drop_index("ix_knowledge_chunks_version", table_name="knowledge_chunks")
    op.drop_index("ix_knowledge_chunks_vector_status", table_name="knowledge_chunks")
    op.drop_column("knowledge_chunks", "vector_status")
    op.drop_column("knowledge_chunks", "embedding_dimension")
    op.drop_column("knowledge_chunks", "embedding_model")
    op.drop_column("knowledge_chunks", "version")

    op.drop_index("ix_knowledge_documents_index_task_id", table_name="knowledge_documents")
    op.drop_index("ix_knowledge_documents_status", table_name="knowledge_documents")
    op.drop_column("knowledge_documents", "last_error")
    op.drop_column("knowledge_documents", "indexed_at")
    op.drop_column("knowledge_documents", "vector_status")
    op.drop_column("knowledge_documents", "parser_status")
    op.drop_column("knowledge_documents", "index_task_id")
    op.drop_column("knowledge_documents", "status")
    op.drop_column("knowledge_documents", "version")
