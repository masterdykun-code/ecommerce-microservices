"""Create one simulated payment per order, with durable idempotency."""

from alembic import op
import sqlalchemy as sa


revision = "0001_create_payments"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "payments",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("order_id", sa.Uuid(as_uuid=True), nullable=False, unique=True),
        sa.Column("customer_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False, unique=True),
        sa.Column("amount", sa.Numeric(26, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("amount > 0", name="ck_payments_amount_positive"),
        sa.CheckConstraint("currency = 'VND'", name="ck_payments_currency"),
        sa.CheckConstraint("status IN ('SUCCEEDED', 'FAILED')", name="ck_payments_status"),
    )
    op.create_index("ix_payments_customer_created", "payments", ["customer_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_payments_customer_created", table_name="payments")
    op.drop_table("payments")
