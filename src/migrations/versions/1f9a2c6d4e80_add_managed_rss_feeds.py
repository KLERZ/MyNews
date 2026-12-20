"""Add RSS feeds that admins can manage from Telegram.

Revision ID: 1f9a2c6d4e80
Revises: 7c4a1f9e2b63
Create Date: 2026-12-20
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "1f9a2c6d4e80"
down_revision: str | Sequence[str] | None = "7c4a1f9e2b63"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "rss_feeds",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("url", sa.String(length=2000), nullable=False, unique=True),
        sa.Column("added_by", sa.BigInteger(), nullable=False),
        sa.Column(
            "enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )


def downgrade() -> None:
    op.drop_table("rss_feeds")
