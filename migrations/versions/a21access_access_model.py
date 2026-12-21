"""access model: grants, onboarded_at, payment survival

Revision ID: a21access
Revises: a11workerstate
Create Date: 2026-12-21 19:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a21access"
down_revision: Union[str, None] = "a11workerstate"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("username", sa.String(length=64), nullable=True))
    op.add_column("users", sa.Column("display_name", sa.String(length=128), nullable=True))
    op.add_column(
        "users", sa.Column("onboarded_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("users", sa.Column("pause_reason", sa.String(length=16), nullable=True))
    op.add_column(
        "users", sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "users", sa.Column("last_digest_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "users",
        sa.Column(
            "renewal_canceled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "users", sa.Column("paywall_sent_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_index("ix_users_username", "users", ["username"])

    # Existing users who already finished setup keep access; do not rewrite trials.
    op.execute(
        """
        UPDATE users SET onboarded_at = created_at
        WHERE onboarded_at IS NULL
          AND EXISTS (SELECT 1 FROM user_profiles p WHERE p.user_id = users.id)
          AND EXISTS (SELECT 1 FROM user_channels uc WHERE uc.user_id = users.id)
        """
    )

    op.create_table(
        "access_grants",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("username", sa.String(length=64), nullable=True),
        sa.Column("telegram_id", sa.BigInteger(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_by", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("claimed_user_id", sa.Integer(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["claimed_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_access_grants_username_active
        ON access_grants (username)
        WHERE revoked_at IS NULL AND username IS NOT NULL
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_access_grants_telegram_id_active
        ON access_grants (telegram_id)
        WHERE revoked_at IS NULL AND telegram_id IS NOT NULL
        """
    )

    op.add_column("payments", sa.Column("telegram_user_id", sa.BigInteger(), nullable=True))
    op.add_column(
        "payments",
        sa.Column(
            "is_recurring", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
    )
    op.add_column(
        "payments", sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.execute(
        "UPDATE payments SET telegram_user_id = users.telegram_id FROM users WHERE payments.user_id = users.id"
    )
    op.drop_constraint("payments_user_id_fkey", "payments", type_="foreignkey")
    op.alter_column("payments", "user_id", existing_type=sa.Integer(), nullable=True)
    op.create_foreign_key(
        "payments_user_id_fkey",
        "payments",
        "users",
        ["user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_payments_telegram_user_id", "payments", ["telegram_user_id"])


def downgrade() -> None:
    op.drop_index("ix_payments_telegram_user_id", table_name="payments")
    op.drop_constraint("payments_user_id_fkey", "payments", type_="foreignkey")
    op.alter_column("payments", "user_id", existing_type=sa.Integer(), nullable=False)
    op.create_foreign_key(
        "payments_user_id_fkey",
        "payments",
        "users",
        ["user_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.drop_column("payments", "expires_at")
    op.drop_column("payments", "is_recurring")
    op.drop_column("payments", "telegram_user_id")
    op.execute("DROP INDEX IF EXISTS uq_access_grants_telegram_id_active")
    op.execute("DROP INDEX IF EXISTS uq_access_grants_username_active")
    op.drop_table("access_grants")
    op.drop_index("ix_users_username", table_name="users")
    op.drop_column("users", "paywall_sent_at")
    op.drop_column("users", "renewal_canceled")
    op.drop_column("users", "last_digest_at")
    op.drop_column("users", "last_seen_at")
    op.drop_column("users", "pause_reason")
    op.drop_column("users", "onboarded_at")
    op.drop_column("users", "display_name")
    op.drop_column("users", "username")
