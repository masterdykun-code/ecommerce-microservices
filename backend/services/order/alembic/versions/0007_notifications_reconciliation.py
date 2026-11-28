"""Transactional notification outbox and audited payment reconciliation."""
from alembic import op
import sqlalchemy as sa

revision = "0007_notifications_reconcile"
down_revision = "0006_paid_cart_cleanup"
branch_labels = depends_on = None


def upgrade():
    op.add_column("admin_audit",sa.Column("note",sa.String(300),nullable=True))
    op.create_table("notification_outbox",
        sa.Column("id",sa.Uuid(),primary_key=True),
        sa.Column("order_id",sa.Uuid(),sa.ForeignKey("orders.id"),nullable=False),
        sa.Column("customer_id",sa.Uuid(),nullable=False),
        sa.Column("kind",sa.String(30),nullable=False),sa.Column("payload",sa.JSON(),nullable=False),
        sa.Column("status",sa.String(10),nullable=False),sa.Column("recipient",sa.String(320)),
        sa.Column("attempts",sa.Integer(),nullable=False),sa.Column("available_at",sa.DateTime(timezone=True),nullable=False),
        sa.Column("lease_token",sa.Uuid()),sa.Column("locked_until",sa.DateTime(timezone=True)),
        sa.Column("last_error",sa.String(100)),sa.Column("created_at",sa.DateTime(timezone=True),nullable=False),
        sa.Column("sent_at",sa.DateTime(timezone=True)),
        sa.UniqueConstraint("order_id","kind",name="uq_notification_order_kind"),
        sa.CheckConstraint("status IN ('PENDING','SENDING','SENT','DEAD')",name="ck_notification_status"),
        sa.CheckConstraint("attempts >= 0",name="ck_notification_attempts"))
    op.create_index("ix_notification_due","notification_outbox",["status","available_at"])
    op.create_table("payment_reconciliations",
        sa.Column("id",sa.Uuid(),primary_key=True),
        sa.Column("order_id",sa.Uuid(),sa.ForeignKey("orders.id"),nullable=False),
        sa.Column("actor_id",sa.Uuid(),nullable=False),sa.Column("note",sa.String(300),nullable=False),
        sa.Column("status",sa.String(20),nullable=False),sa.Column("error_code",sa.String(100)),
        sa.Column("snapshot",sa.JSON()),sa.Column("created_at",sa.DateTime(timezone=True),nullable=False),
        sa.Column("finished_at",sa.DateTime(timezone=True)),
        sa.CheckConstraint("status IN ('RUNNING','COMPLETED','PENDING','FAILED')",name="ck_reconciliation_status"))
    op.create_index("ix_reconciliation_order_created","payment_reconciliations",["order_id","created_at"])


def downgrade():
    op.drop_index("ix_reconciliation_order_created",table_name="payment_reconciliations")
    op.drop_table("payment_reconciliations")
    op.drop_index("ix_notification_due",table_name="notification_outbox")
    op.drop_table("notification_outbox")
    op.drop_column("admin_audit","note")
