# migrations/versions/2_add_healer_rates_and_session_minutes.py
"""add healer rates and session minutes

Revision ID: 20260405_add_healer_rates
Revises: 1
Create Date: 2026-04-05 00:00:00.000000
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "2"
down_revision = "1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("rate_15_min", sa.Numeric(12, 2), nullable=True))
    op.add_column("users", sa.Column("rate_30_min", sa.Numeric(12, 2), nullable=True))
    op.add_column("users", sa.Column("rate_45_min", sa.Numeric(12, 2), nullable=True))
    op.add_column("users", sa.Column("rate_60_min", sa.Numeric(12, 2), nullable=True))

    op.add_column(
        "bookings",
        sa.Column("session_minutes", sa.Integer(), nullable=False, server_default="60"),
    )

    op.alter_column("bookings", "session_minutes", server_default=None)


def downgrade() -> None:
    op.drop_column("bookings", "session_minutes")

    op.drop_column("users", "rate_60_min")
    op.drop_column("users", "rate_45_min")
    op.drop_column("users", "rate_30_min")
    op.drop_column("users", "rate_15_min")