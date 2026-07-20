from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e2a7b8c9d0f1"
down_revision: Union[str, Sequence[str], None] = "c4d9b0a1e6f2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("session_events", sa.Column("redis_event_id", sa.String(length=255), nullable=True))
    op.add_column(
        "session_events",
        sa.Column(
            "delivery_status",
            sa.String(length=64),
            server_default=sa.text("'published'::character varying"),
            nullable=False,
        ),
    )
    op.add_column(
        "session_events",
        sa.Column("retry_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.add_column("session_events", sa.Column("last_delivery_error", sa.String(length=1024), nullable=True))
    op.add_column("session_events", sa.Column("published_at", sa.DateTime(), nullable=True))
    op.create_index("ix_session_events_redis_event_id", "session_events", ["redis_event_id"])
    op.create_index("ix_session_events_delivery_status", "session_events", ["delivery_status"])
    op.create_index("ix_session_events_published_at", "session_events", ["published_at"])

    op.create_table(
        "agent_task_runs",
        sa.Column("id", sa.String(length=255), nullable=False),
        sa.Column("session_id", sa.String(length=255), nullable=False),
        sa.Column(
            "owner_id",
            sa.String(length=255),
            server_default=sa.text("'local-user'::character varying"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=64),
            server_default=sa.text("'pending'::character varying"),
            nullable=False,
        ),
        sa.Column("lease_owner", sa.String(length=255), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(), nullable=True),
        sa.Column("attempt", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP(0)"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP(0)"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_agent_task_runs_id"),
    )
    op.create_index("ix_agent_task_runs_session_id", "agent_task_runs", ["session_id"])
    op.create_index("ix_agent_task_runs_owner_id", "agent_task_runs", ["owner_id"])
    op.create_index("ix_agent_task_runs_status", "agent_task_runs", ["status"])
    op.create_index("ix_agent_task_runs_lease_owner", "agent_task_runs", ["lease_owner"])
    op.create_index("ix_agent_task_runs_lease_expires_at", "agent_task_runs", ["lease_expires_at"])
    op.create_index("ix_agent_task_runs_updated_at", "agent_task_runs", ["updated_at"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_agent_task_runs_updated_at", table_name="agent_task_runs")
    op.drop_index("ix_agent_task_runs_lease_expires_at", table_name="agent_task_runs")
    op.drop_index("ix_agent_task_runs_lease_owner", table_name="agent_task_runs")
    op.drop_index("ix_agent_task_runs_status", table_name="agent_task_runs")
    op.drop_index("ix_agent_task_runs_owner_id", table_name="agent_task_runs")
    op.drop_index("ix_agent_task_runs_session_id", table_name="agent_task_runs")
    op.drop_table("agent_task_runs")

    op.drop_index("ix_session_events_published_at", table_name="session_events")
    op.drop_index("ix_session_events_delivery_status", table_name="session_events")
    op.drop_index("ix_session_events_redis_event_id", table_name="session_events")
    op.drop_column("session_events", "published_at")
    op.drop_column("session_events", "last_delivery_error")
    op.drop_column("session_events", "retry_count")
    op.drop_column("session_events", "delivery_status")
    op.drop_column("session_events", "redis_event_id")
