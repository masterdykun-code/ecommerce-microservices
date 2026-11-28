"""Delivery snapshots, stock hold deadline, fulfillment and history."""
from alembic import op
import sqlalchemy as sa
revision = "0004_order_operations"
down_revision = "0003_promotions_reporting"
branch_labels = depends_on = None


def upgrade():
    for col in [sa.Column("shipping", sa.JSON()),
        sa.Column("fulfillment_status", sa.String(20), nullable=False, server_default="UNFULFILLED"),
        sa.Column("tracking_number", sa.String(100)), sa.Column("courier", sa.String(100)),
        sa.Column("cancellation_reason", sa.String(30)), sa.Column("checkout_expires_at", sa.DateTime(timezone=True))]:
        op.add_column("orders", col)
    with op.batch_alter_table("orders") as batch:
        batch.create_check_constraint("ck_orders_fulfillment", "fulfillment_status IN ('UNFULFILLED', 'PACKING', 'SHIPPED', 'DELIVERED')")
    expiry = "datetime(CURRENT_TIMESTAMP, '+30 minutes')" if op.get_bind().dialect.name == "sqlite" else "CURRENT_TIMESTAMP + INTERVAL '30 minutes'"
    op.execute(f"UPDATE orders SET checkout_expires_at = {expiry} WHERE status IN ('CHECKOUT_PENDING', 'PENDING_PAYMENT', 'CANCEL_PENDING')")
    op.create_table("order_events", sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("order_id", sa.Uuid(), sa.ForeignKey("orders.id"), nullable=False),
        sa.Column("actor_id", sa.Uuid()), sa.Column("action", sa.String(60), nullable=False),
        sa.Column("previous_state", sa.String(30)), sa.Column("new_state", sa.String(30), nullable=False),
        sa.Column("note", sa.String(300)), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_index("ix_order_events_order_id", "order_events", ["order_id"])


def downgrade():
    op.drop_table("order_events")
    op.drop_constraint("ck_orders_fulfillment", "orders", type_="check")
    for name in ("shipping", "fulfillment_status", "tracking_number", "courier", "cancellation_reason", "checkout_expires_at"):
        op.drop_column("orders", name)
