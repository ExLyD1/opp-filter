"""friction analytics indexes and bot_blocked

Revision ID: a41friction
Revises: a31feedback
Create Date: 2026-12-27 20:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a41friction"
down_revision: Union[str, None] = "a31feedback"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "bot_blocked",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.create_index(
        "ix_user_events_user_created",
        "user_events",
        ["user_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_user_events_user_created", table_name="user_events")
    op.drop_column("users", "bot_blocked")
