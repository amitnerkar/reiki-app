from alembic import op
import sqlalchemy as sa

revision = "1"
down_revision = None
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.add_column("users", sa.Column("full_name", sa.String(length=120), nullable=False, server_default=""))
    op.add_column("users", sa.Column("role", sa.String(length=16), nullable=False, server_default="patient"))
    op.add_column("users", sa.Column("healer_bio", sa.Text(), nullable=False, server_default=""))
    op.add_column("users", sa.Column("healer_active", sa.Boolean(), nullable=False, server_default=sa.false()))

def downgrade() -> None:
    op.drop_column("users", "healer_active")
    op.drop_column("users", "healer_bio")
    op.drop_column("users", "role")
    op.drop_column("users", "full_name")