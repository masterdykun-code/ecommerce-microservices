"""Track paid-order cart cleanup independently of financial state."""
from alembic import op
import sqlalchemy as sa
revision = "0006_paid_cart_cleanup"
down_revision = "0005_admin_audit"
branch_labels = depends_on = None


def upgrade():
    op.add_column("orders",sa.Column("cart_cleanup_status",sa.String(20),nullable=False,server_default="PENDING"))
    op.add_column("orders",sa.Column("cart_cleanup_error",sa.String(500)))
    op.add_column("orders",sa.Column("cart_synced_at",sa.DateTime(timezone=True)))
    op.add_column("order_items",sa.Column("cart_generation",sa.Uuid()))
    op.add_column("order_items",sa.Column("cart_added_through",sa.BigInteger()))
    op.execute("UPDATE orders SET cart_cleanup_status = 'NOT_REQUIRED' WHERE status IN ('CANCELLED','CHECKOUT_FAILED','PAYMENT_FAILED')")


def downgrade():
    for name in ("cart_generation","cart_added_through"):op.drop_column("order_items",name)
    for name in ("cart_cleanup_status","cart_cleanup_error","cart_synced_at"):op.drop_column("orders",name)
