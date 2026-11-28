"""Protect inventory edits against stale admin forms and keep adjustment history."""
from alembic import op
import sqlalchemy as sa
revision = "0004_stock_version"
down_revision = "0003_product_presentation"
branch_labels = depends_on = None


def upgrade():
    op.add_column("products", sa.Column("stock_version", sa.Integer(), nullable=False, server_default="0"))
    op.create_table("stock_adjustments", sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("product_id", sa.Integer(), nullable=False), sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("before", sa.Integer(), nullable=False), sa.Column("after", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_index("ix_stock_adjustments_product_id", "stock_adjustments", ["product_id"])


def downgrade():
    op.drop_table("stock_adjustments")
    op.drop_column("products", "stock_version")
