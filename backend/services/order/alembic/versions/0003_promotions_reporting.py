"""Order coupon snapshots, usage reservations and payment reporting timestamps."""
from alembic import op
import sqlalchemy as sa

revision = "0003_promotions_reporting"
down_revision = "0002_payment_workflow"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "coupons",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("code", sa.String(32), nullable=False, unique=True),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("value", sa.Numeric(12, 2), nullable=False),
        sa.Column("min_subtotal", sa.Numeric(26, 2), nullable=False),
        sa.Column("max_discount", sa.Numeric(26, 2), nullable=True),
        sa.Column("usage_limit", sa.Integer(), nullable=True),
        sa.Column("per_customer_limit", sa.Integer(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("kind IN ('PERCENT', 'FIXED')", name="ck_coupons_kind"),
        sa.CheckConstraint("value > 0 AND (kind <> 'PERCENT' OR value < 100)", name="ck_coupons_value"),
        sa.CheckConstraint("min_subtotal >= 0 AND (max_discount IS NULL OR max_discount > 0)", name="ck_coupons_amounts"),
        sa.CheckConstraint("usage_limit IS NULL OR usage_limit > 0", name="ck_coupons_usage_limit"),
        sa.CheckConstraint("per_customer_limit > 0 AND ends_at > starts_at", name="ck_coupons_validity"),
    )
    with op.batch_alter_table("orders") as batch:
        batch.add_column(sa.Column("subtotal_amount", sa.Numeric(26, 2), nullable=False, server_default="0"))
        batch.add_column(sa.Column("discount_amount", sa.Numeric(26, 2), nullable=False, server_default="0"))
        batch.add_column(sa.Column("coupon_id", sa.Uuid(as_uuid=True), nullable=True))
        batch.add_column(sa.Column("coupon_code", sa.String(32), nullable=True))
        batch.add_column(sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("paid_at_estimated", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.create_foreign_key("fk_orders_coupon", "coupons", ["coupon_id"], ["id"])
    op.execute("UPDATE orders SET subtotal_amount = total_amount")
    op.execute("UPDATE orders SET paid_at = updated_at, paid_at_estimated = true WHERE status = 'PAID' AND payment_status = 'SUCCEEDED' AND payment_id IS NOT NULL")
    with op.batch_alter_table("orders") as batch:
        batch.create_check_constraint("ck_orders_amount_breakdown", "subtotal_amount > 0 AND discount_amount >= 0 AND total_amount = subtotal_amount - discount_amount")
        batch.create_index("ix_orders_paid_at", ["paid_at"])
    op.create_table(
        "coupon_usages",
        sa.Column("order_id", sa.Uuid(as_uuid=True), sa.ForeignKey("orders.id"), primary_key=True),
        sa.Column("coupon_id", sa.Uuid(as_uuid=True), sa.ForeignKey("coupons.id"), nullable=False),
        sa.Column("customer_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('RESERVED', 'CONSUMED', 'RELEASED')", name="ck_coupon_usages_status"),
    )
    op.create_index("ix_coupon_usages_customer", "coupon_usages", ["coupon_id", "customer_id", "status"])


def downgrade():
    connection = op.get_bind()
    if connection.execute(sa.text("SELECT count(*) FROM orders WHERE discount_amount > 0")).scalar():
        raise RuntimeError("Cannot discard discount history; export and migrate deliberately")
    op.drop_table("coupon_usages")
    with op.batch_alter_table("orders") as batch:
        batch.drop_index("ix_orders_paid_at")
        batch.drop_constraint("ck_orders_amount_breakdown", type_="check")
        batch.drop_constraint("fk_orders_coupon", type_="foreignkey")
        for name in ("paid_at_estimated", "paid_at", "coupon_code", "coupon_id", "discount_amount", "subtotal_amount"):
            batch.drop_column(name)
    op.drop_table("coupons")
