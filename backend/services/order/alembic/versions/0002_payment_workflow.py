"""Add recoverable simulated payment workflow to existing orders."""

from alembic import op
import sqlalchemy as sa


revision = "0002_payment_workflow"
down_revision = "0001_create_orders"
branch_labels = None
depends_on = None

OLD_STATUSES = "'CHECKOUT_PENDING', 'PENDING_PAYMENT', 'CHECKOUT_FAILED', 'CANCEL_PENDING', 'CANCELLED'"
NEW_STATUSES = OLD_STATUSES + ", 'PAYMENT_PENDING', 'PAYMENT_CONFIRMING', 'PAYMENT_RELEASING', 'PAID', 'PAYMENT_FAILED'"


def upgrade() -> None:
    with op.batch_alter_table("orders") as batch:
        batch.add_column(sa.Column("currency", sa.String(3), nullable=False, server_default="VND"))
        batch.add_column(sa.Column("payment_id", sa.Uuid(as_uuid=True), nullable=True))
        batch.add_column(sa.Column("payment_status", sa.String(20), nullable=True))
        batch.add_column(sa.Column("payment_outcome", sa.String(10), nullable=True))
        batch.drop_constraint("ck_orders_status", type_="check")
        batch.create_check_constraint("ck_orders_status", f"status IN ({NEW_STATUSES})")
        batch.create_check_constraint("ck_orders_currency", "currency = 'VND'")
        batch.create_check_constraint("ck_orders_payment_status", "payment_status IS NULL OR payment_status IN ('SUCCEEDED', 'FAILED')")
        batch.create_check_constraint("ck_orders_payment_outcome", "payment_outcome IS NULL OR payment_outcome IN ('success', 'failure')")


def downgrade() -> None:
    # The old check constraint prevents downgrading orders in the new states;
    # no conversion of paid orders to unpaid orders is performed.
    with op.batch_alter_table("orders") as batch:
        batch.drop_constraint("ck_orders_payment_outcome", type_="check")
        batch.drop_constraint("ck_orders_payment_status", type_="check")
        batch.drop_constraint("ck_orders_currency", type_="check")
        batch.drop_constraint("ck_orders_status", type_="check")
        batch.create_check_constraint("ck_orders_status", f"status IN ({OLD_STATUSES})")
        batch.drop_column("payment_outcome")
        batch.drop_column("payment_status")
        batch.drop_column("payment_id")
        batch.drop_column("currency")
