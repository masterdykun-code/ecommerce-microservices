"""Record manual refunds without changing original payment or provider history."""

from alembic import op
import sqlalchemy as sa

revision = "0009_manual_refunds"
down_revision = "0008_commerce_operations"
branch_labels = depends_on = None


def upgrade():
    with op.batch_alter_table("return_requests") as batch:
        batch.add_column(sa.Column("refund_method", sa.String(20), nullable=True))
        batch.add_column(sa.Column("refund_confirmed_by", sa.Uuid(as_uuid=True), nullable=True))
        batch.create_check_constraint(
            "ck_return_refund_method", "refund_method IN ('MANUAL','PROVIDER')"
        )
        batch.create_check_constraint(
            "ck_return_manual_confirmation",
            "refund_method <> 'MANUAL' OR (status = 'REFUNDED' AND refunded_at IS NOT NULL AND refund_confirmed_by IS NOT NULL)",
        )
    op.execute(
        sa.text("UPDATE return_requests SET refund_method='PROVIDER' WHERE status='REFUNDED'")
    )


def downgrade():
    if op.get_bind().scalar(
        sa.text("SELECT count(*) FROM return_requests WHERE refund_method='MANUAL'")
    ):
        raise RuntimeError(
            "Manual refund history prevents downgrade; restore a verified backup instead"
        )
    with op.batch_alter_table("return_requests") as batch:
        batch.drop_constraint("ck_return_manual_confirmation", type_="check")
        batch.drop_constraint("ck_return_refund_method", type_="check")
        batch.drop_column("refund_confirmed_by")
        batch.drop_column("refund_method")
