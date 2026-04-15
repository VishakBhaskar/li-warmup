"""add account safety fields

Revision ID: c4d5e6f7a8b9
Revises: b3c2d1e0f9a8
Create Date: 2026-04-08 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "c4d5e6f7a8b9"
down_revision = "b3c2d1e0f9a8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("accounts", sa.Column("persona_type", sa.String(length=50), nullable=False, server_default="casual_browser"))
    op.add_column("accounts", sa.Column("persona_config", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")))
    op.add_column("accounts", sa.Column("cooldown_until", sa.DateTime(timezone=True), nullable=True))
    op.add_column("accounts", sa.Column("quarantined_until", sa.DateTime(timezone=True), nullable=True))
    op.add_column("accounts", sa.Column("last_checkpoint_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("accounts", sa.Column("consecutive_failures", sa.Integer(), nullable=False, server_default="0"))
    op.alter_column("accounts", "persona_type", server_default=None)
    op.alter_column("accounts", "persona_config", server_default=None)
    op.alter_column("accounts", "consecutive_failures", server_default=None)


def downgrade() -> None:
    op.drop_column("accounts", "consecutive_failures")
    op.drop_column("accounts", "last_checkpoint_at")
    op.drop_column("accounts", "quarantined_until")
    op.drop_column("accounts", "cooldown_until")
    op.drop_column("accounts", "persona_config")
    op.drop_column("accounts", "persona_type")
