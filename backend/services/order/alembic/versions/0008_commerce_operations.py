"""Preserve old totals; add shipping, state guards, held mail and return requests."""
from alembic import op
import sqlalchemy as sa
import os
revision = "0008_commerce_operations"
down_revision = "0007_notifications_reconcile"
branch_labels = depends_on = None

GUARDS={
 "ck_orders_cart_cleanup":"cart_cleanup_status IN ('PENDING','APPLIED','NOT_REQUIRED')",
 "ck_orders_paid_binding":"status <> 'PAID' OR (payment_status IS NOT NULL AND payment_status = 'SUCCEEDED' AND payment_id IS NOT NULL)",
 "ck_orders_failed_binding":"status <> 'PAYMENT_FAILED' OR (payment_status IS NOT NULL AND payment_status = 'FAILED' AND payment_id IS NOT NULL)",
 "ck_orders_shipping_paid":"fulfillment_status = 'UNFULFILLED' OR status = 'PAID'",
 "ck_orders_cleanup_paid":"cart_cleanup_status <> 'APPLIED' OR status = 'PAID'",
 "ck_orders_provider":"payment_provider IN ('mock','vnpay_sandbox')",
}


def upgrade():
    with op.batch_alter_table("orders") as batch:
        batch.add_column(sa.Column("shipping_fee",sa.Numeric(26,2),nullable=False,server_default="0"))
        batch.add_column(sa.Column("payment_provider",sa.String(20),nullable=False,server_default="mock"))
        batch.add_column(sa.Column("replaces_order_id",sa.Uuid(),nullable=True))
        batch.add_column(sa.Column("delivered_at",sa.DateTime(timezone=True),nullable=True))
        batch.create_foreign_key("fk_orders_replaces_order","orders",["replaces_order_id"],["id"])
        batch.create_index("ix_orders_replaces_order_id",["replaces_order_id"])
        batch.drop_constraint("ck_orders_amount_breakdown",type_="check")
        batch.create_check_constraint("ck_orders_amount_breakdown","subtotal_amount > 0 AND discount_amount >= 0 AND shipping_fee >= 0 AND total_amount = subtotal_amount - discount_amount + shipping_fee")
        for name,sql in GUARDS.items():batch.create_check_constraint(name,sql)
    provider=os.getenv("PAYMENT_PROVIDER","mock")
    if provider not in ("mock","vnpay_sandbox"):raise RuntimeError("Unsupported payment provider")
    op.get_bind().execute(sa.text("UPDATE orders SET payment_provider=CASE WHEN payment_outcome IS NOT NULL THEN 'mock' ELSE :provider END"),{"provider":provider})
    op.execute(sa.text("UPDATE orders SET delivered_at=COALESCE((SELECT max(created_at) FROM order_events WHERE order_events.order_id=orders.id AND new_state='DELIVERED'),updated_at) WHERE fulfillment_status='DELIVERED'"))
    with op.batch_alter_table("notification_outbox") as batch:
        batch.drop_constraint("ck_notification_status",type_="check")
        batch.create_check_constraint("ck_notification_status","status IN ('PENDING','SENDING','SENT','DEAD','HELD')")
        batch.create_check_constraint("ck_notification_kind","kind IN ('ORDER_PLACED','PAYMENT_SUCCEEDED','PAYMENT_FAILED','ORDER_CANCELLED','ORDER_SHIPPED','ORDER_DELIVERED','RETURN_REQUESTED','RETURN_APPROVED','REFUND_SUCCEEDED')")
    op.create_table("return_requests",
        sa.Column("id",sa.Uuid(),primary_key=True),
        sa.Column("order_id",sa.Uuid(),sa.ForeignKey("orders.id"),nullable=False,unique=True),
        sa.Column("customer_id",sa.Uuid(),nullable=False),
        sa.Column("kind",sa.String(10),nullable=False),sa.Column("reason",sa.String(500),nullable=False),
        sa.Column("status",sa.String(20),nullable=False),sa.Column("amount",sa.Numeric(26,2),nullable=False),
        sa.Column("admin_note",sa.String(500)),sa.Column("reviewed_by",sa.Uuid()),sa.Column("refund_id",sa.Uuid()),
        sa.Column("refunded_at",sa.DateTime(timezone=True)),
        sa.Column("stock_returned",sa.Boolean(),nullable=False,server_default=sa.false()),
        sa.Column("last_error",sa.String(100)),
        sa.Column("created_at",sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()),
        sa.Column("updated_at",sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()),
        sa.CheckConstraint("kind IN ('CANCEL','RETURN')",name="ck_return_kind"),
        sa.CheckConstraint("status IN ('REQUESTED','APPROVED','REJECTED','RETURN_RECEIVED','REFUND_PENDING','REFUNDED','REFUND_FAILED')",name="ck_return_status"),
        sa.CheckConstraint("amount > 0",name="ck_return_amount"))
    op.create_index("ix_return_requests_customer_id","return_requests",["customer_id"])
    op.create_index("ix_returns_status_created","return_requests",["status","created_at"])


def downgrade():
    bind=op.get_bind()
    if bind.scalar(sa.text("SELECT count(*) FROM return_requests")) or bind.scalar(sa.text("SELECT count(*) FROM orders WHERE shipping_fee<>0")):
        raise RuntimeError("New commerce history prevents downgrade; restore a verified backup instead")
    op.drop_table("return_requests")
    with op.batch_alter_table("notification_outbox") as batch:
        batch.drop_constraint("ck_notification_kind",type_="check")
        batch.drop_constraint("ck_notification_status",type_="check")
        batch.create_check_constraint("ck_notification_status","status IN ('PENDING','SENDING','SENT','DEAD')")
    with op.batch_alter_table("orders") as batch:
        for name in GUARDS:batch.drop_constraint(name,type_="check")
        batch.drop_constraint("ck_orders_amount_breakdown",type_="check")
        batch.create_check_constraint("ck_orders_amount_breakdown","subtotal_amount > 0 AND discount_amount >= 0 AND total_amount = subtotal_amount - discount_amount")
        batch.drop_index("ix_orders_replaces_order_id")
        batch.drop_constraint("fk_orders_replaces_order",type_="foreignkey")
        for name in ("shipping_fee","payment_provider","replaces_order_id","delivered_at"):batch.drop_column(name)
