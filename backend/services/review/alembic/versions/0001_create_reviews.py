"""Create one product review per customer with historical purchase proof."""
from alembic import op
import sqlalchemy as sa


revision = "0001_create_reviews"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "reviews",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("customer_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("rating", sa.Integer(), nullable=False),
        sa.Column("comment", sa.String(2000), nullable=True),
        sa.Column("verified_order_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("customer_id", "product_id", name="uq_reviews_customer_product"),
        sa.CheckConstraint("rating BETWEEN 1 AND 5", name="ck_reviews_rating"),
        sa.CheckConstraint("product_id > 0", name="ck_reviews_product_positive"),
    )
    op.create_index("ix_reviews_product_created", "reviews", ["product_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_reviews_product_created", table_name="reviews")
    op.drop_table("reviews")
