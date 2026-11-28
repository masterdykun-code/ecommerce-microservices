"""Refunds are separate from immutable successful payments."""
from alembic import op
import sqlalchemy as sa
revision="0003_refunds"
down_revision="0002_vnpay_sessions"
branch_labels=depends_on=None


def upgrade():
    op.create_table("refunds",
        sa.Column("id",sa.Uuid(),primary_key=True),
        sa.Column("payment_id",sa.Uuid(),sa.ForeignKey("payments.id"),nullable=False,unique=True),
        sa.Column("order_id",sa.Uuid(),nullable=False,unique=True),sa.Column("customer_id",sa.Uuid(),nullable=False),
        sa.Column("actor_id",sa.Uuid(),nullable=False),sa.Column("amount",sa.Numeric(26,2),nullable=False),
        sa.Column("currency",sa.String(3),nullable=False),sa.Column("reason",sa.String(500),nullable=False),
        sa.Column("provider",sa.String(20),nullable=False),sa.Column("status",sa.String(20),nullable=False),
        sa.Column("provider_request_id",sa.String(32),nullable=False,unique=True),
        sa.Column("provider_transaction_id",sa.String(100),unique=True),sa.Column("response_code",sa.String(2)),
        sa.Column("last_error",sa.String(100)),sa.Column("created_at",sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()),
        sa.Column("submitted_at",sa.DateTime(timezone=True)),sa.Column("last_queried_at",sa.DateTime(timezone=True)),
        sa.Column("confirmed_at",sa.DateTime(timezone=True)),
        sa.CheckConstraint("amount > 0 AND currency = 'VND'",name="ck_refunds_amount"),
        sa.CheckConstraint("status IN ('PENDING','SUCCEEDED','FAILED')",name="ck_refunds_status"))
    op.create_index("ix_refunds_customer_id","refunds",["customer_id"])


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM refunds")):
        raise RuntimeError("Refund history prevents downgrade")
    op.drop_table("refunds")
