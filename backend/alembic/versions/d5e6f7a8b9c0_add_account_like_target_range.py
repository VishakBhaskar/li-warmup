"""add account like target range

Revision ID: d5e6f7a8b9c0
Revises: c4d5e6f7a8b9
Create Date: 2026-04-14 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "d5e6f7a8b9c0"
down_revision = "c4d5e6f7a8b9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "accounts",
        sa.Column("daily_like_target_min", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "accounts",
        sa.Column("daily_like_target_max", sa.Integer(), nullable=False, server_default="2"),
    )
    op.alter_column("accounts", "daily_like_target_min", server_default=None)
    op.alter_column("accounts", "daily_like_target_max", server_default=None)


def downgrade() -> None:
    op.drop_column("accounts", "daily_like_target_max")
    op.drop_column("accounts", "daily_like_target_min")
