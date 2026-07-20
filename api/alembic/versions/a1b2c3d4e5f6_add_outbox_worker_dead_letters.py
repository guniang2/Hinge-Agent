from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, Sequence[str], None] = "g4c5d6e7f8a9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("session_events", sa.Column("next_retry_at", sa.DateTime(), nullable=True))
    op.create_index("ix_session_events_next_retry_at", "session_events", ["next_retry_at"])

    op.create_table(
        "session_event_dead_letters",
        sa.Column("id", sa.String(length=255), nullable=False),
        sa.Column("session_event_id", sa.String(length=255), nullable=False),
        sa.Column("session_id", sa.String(length=255), nullable=False),
        sa.Column(
            "owner_id",
            sa.String(length=255),
            server_default=sa.text("'local-user'::character varying"),
            nullable=False,
        ),
        sa.Column("event_id", sa.String(length=255), nullable=False),
        sa.Column("redis_event_id", sa.String(length=255), nullable=True),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("trace_id", sa.String(length=255), nullable=True),
        sa.Column("task_id", sa.String(length=255), nullable=True),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("retry_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("last_delivery_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("dead_lettered_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP(0)"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_session_event_dead_letters_id"),
    )
    op.create_index(
        "ix_session_event_dead_letters_session_event_id",
        "session_event_dead_letters",
        ["session_event_id"],
    )
    op.create_index("ix_session_event_dead_letters_session_id", "session_event_dead_letters", ["session_id"])
    op.create_index("ix_session_event_dead_letters_owner_id", "session_event_dead_letters", ["owner_id"])
    op.create_index("ix_session_event_dead_letters_event_id", "session_event_dead_letters", ["event_id"])
    op.create_index("ix_session_event_dead_letters_redis_event_id", "session_event_dead_letters", ["redis_event_id"])
    op.create_index("ix_session_event_dead_letters_event_type", "session_event_dead_letters", ["event_type"])
    op.create_index("ix_session_event_dead_letters_trace_id", "session_event_dead_letters", ["trace_id"])
    op.create_index("ix_session_event_dead_letters_task_id", "session_event_dead_letters", ["task_id"])
    op.create_index("ix_session_event_dead_letters_created_at", "session_event_dead_letters", ["created_at"])
    op.create_index(
        "ix_session_event_dead_letters_dead_lettered_at",
        "session_event_dead_letters",
        ["dead_lettered_at"],
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_session_event_dead_letters_dead_lettered_at", table_name="session_event_dead_letters")
    op.drop_index("ix_session_event_dead_letters_created_at", table_name="session_event_dead_letters")
    op.drop_index("ix_session_event_dead_letters_task_id", table_name="session_event_dead_letters")
    op.drop_index("ix_session_event_dead_letters_trace_id", table_name="session_event_dead_letters")
    op.drop_index("ix_session_event_dead_letters_event_type", table_name="session_event_dead_letters")
    op.drop_index("ix_session_event_dead_letters_redis_event_id", table_name="session_event_dead_letters")
    op.drop_index("ix_session_event_dead_letters_event_id", table_name="session_event_dead_letters")
    op.drop_index("ix_session_event_dead_letters_owner_id", table_name="session_event_dead_letters")
    op.drop_index("ix_session_event_dead_letters_session_id", table_name="session_event_dead_letters")
    op.drop_index("ix_session_event_dead_letters_session_event_id", table_name="session_event_dead_letters")
    op.drop_table("session_event_dead_letters")

    op.drop_index("ix_session_events_next_retry_at", table_name="session_events")
    op.drop_column("session_events", "next_retry_at")
