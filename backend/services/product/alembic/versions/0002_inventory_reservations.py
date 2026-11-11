"""Add idempotent inventory reservations."""

from alembic import op
import sqlalchemy as sa


revision = "0002_inventory_reservations"
down_revision = "0001_create_products"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "inventory_reservations",
        sa.Column("order_id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('RESERVED', 'COMMITTED', 'RELEASED')",
            name="ck_inventory_reservations_status",
        ),
    )
    op.create_table(
        "inventory_reservation_items",
        sa.Column("order_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["inventory_reservations.order_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("order_id", "product_id"),
        sa.CheckConstraint(
            "quantity > 0",
            name="ck_inventory_reservation_items_quantity_positive",
        ),
    )


def downgrade() -> None:
    op.drop_table("inventory_reservation_items")
    op.drop_table("inventory_reservations")
