"""read-only analytics schema and views

Revision ID: a51analytics
Revises: a41friction
Create Date: 2026-12-27 21:00:00.000000
"""

from typing import Sequence, Union

from alembic import op

from oppfilter.analytics_views import DROP_STATEMENTS, VIEW_STATEMENTS

revision: str = "a51analytics"
down_revision: Union[str, None] = "a41friction"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    for statement in VIEW_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DROP_STATEMENTS:
        op.execute(statement)
