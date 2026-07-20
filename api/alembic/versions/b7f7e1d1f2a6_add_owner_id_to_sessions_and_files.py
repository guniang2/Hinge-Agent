from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b7f7e1d1f2a6"
down_revision: Union[str, Sequence[str], None] = "0e0d242438bc"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "sessions",
        sa.Column(
            "owner_id",
            sa.String(length=255),
            nullable=False,
            server_default=sa.text("'local-user'::character varying"),
        ),
    )
    op.add_column(
        "files",
        sa.Column(
            "owner_id",
            sa.String(length=255),
            nullable=False,
            server_default=sa.text("'local-user'::character varying"),
        ),
    )
    op.create_index("ix_sessions_owner_id", "sessions", ["owner_id"])
    op.create_index("ix_files_owner_id", "files", ["owner_id"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_files_owner_id", table_name="files")
    op.drop_index("ix_sessions_owner_id", table_name="sessions")
    op.drop_column("files", "owner_id")
    op.drop_column("sessions", "owner_id")
