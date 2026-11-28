"""Add signed, asynchronous VNPAY sessions; preserve existing payment records."""
from alembic import op
import sqlalchemy as sa

revision = "0002_vnpay_sessions"
down_revision = "0001_create_payments"
branch_labels = depends_on = None


def upgrade():
    op.create_table("payment_sessions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("order_id", sa.Uuid(), nullable=False, unique=True),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("amount", sa.Numeric(26, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("client_ip", sa.String(45), nullable=False),
        sa.Column("provider_transaction_id", sa.String(100), nullable=True, unique=True),
        sa.Column("response_code", sa.String(2)),
        sa.Column("last_error", sa.String(300)),
        sa.Column("last_queried_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True)),
        sa.Column("provider_paid_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("amount > 0 AND currency = 'VND'", name="ck_payment_sessions_amount"),
        sa.CheckConstraint("status IN ('PENDING', 'SUCCEEDED', 'FAILED')", name="ck_payment_sessions_status"),
    )
    op.create_index("ix_payment_sessions_customer", "payment_sessions", ["customer_id", "created_at"])


def downgrade():
    op.drop_index("ix_payment_sessions_customer", table_name="payment_sessions")
    op.drop_table("payment_sessions")
