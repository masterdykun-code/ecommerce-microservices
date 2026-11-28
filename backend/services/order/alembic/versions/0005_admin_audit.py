"""Admin mutation history without storing passwords, codes or review bodies."""
from alembic import op
import sqlalchemy as sa
revision = "0005_admin_audit"
down_revision = "0004_order_operations"
branch_labels = depends_on = None


def upgrade():
    op.create_table("admin_audit", sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("actor_id", sa.Uuid(), nullable=False), sa.Column("action", sa.String(60), nullable=False),
        sa.Column("target_id", sa.String(100), nullable=False), sa.Column("changed_fields", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))


def downgrade():
    op.drop_table("admin_audit")
