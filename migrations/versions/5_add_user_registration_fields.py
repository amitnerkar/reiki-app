# migrations/versions/5_add_user_registration_fields.py
"""add user registration fields

Revision ID: 5
Revises: 4
Create Date: 2026-04-16 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "5"
down_revision = "4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.add_column(sa.Column("mobile_number", sa.String(length=20), nullable=False, server_default=""))
        batch_op.add_column(sa.Column("address", sa.Text(), nullable=False, server_default=""))
        batch_op.add_column(sa.Column("reiki_level", sa.String(length=50), nullable=False, server_default=""))
        batch_op.add_column(sa.Column("short_description", sa.String(length=255), nullable=False, server_default=""))
        batch_op.add_column(sa.Column("reiki_healing_start_year", sa.Integer(), nullable=True))

    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.alter_column("mobile_number", server_default=None)
        batch_op.alter_column("address", server_default=None)
        batch_op.alter_column("reiki_level", server_default=None)
        batch_op.alter_column("short_description", server_default=None)


def downgrade() -> None:
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.drop_column("reiki_healing_start_year")
        batch_op.drop_column("short_description")
        batch_op.drop_column("reiki_level")
        batch_op.drop_column("address")
        batch_op.drop_column("mobile_number")