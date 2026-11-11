"""Add catalog category and image metadata for the storefront."""
from alembic import op
import sqlalchemy as sa

revision = "0003_product_presentation"
down_revision = "0002_inventory_reservations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("products", sa.Column("category", sa.String(80), nullable=False, server_default="Khác"))
    op.add_column("products", sa.Column("image_url", sa.String(2000), nullable=True))


def downgrade() -> None:
    op.drop_column("products", "image_url")
    op.drop_column("products", "category")
