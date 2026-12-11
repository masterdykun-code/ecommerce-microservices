"""Record stock decisions separately from manual refunds."""

from alembic import op
import sqlalchemy as sa

revision = "0010_separate_return_stock"
down_revision = "0009_manual_refunds"
branch_labels = depends_on = None


def upgrade():
    op.add_column("return_requests", sa.Column("refund_reference", sa.String(120)))
    op.add_column("return_requests", sa.Column("restock_items", sa.JSON(none_as_null=True)))
    connection = op.get_bind()
    claims = sa.table(
        "return_requests",
        sa.column("id", sa.Uuid()),
        sa.column("order_id", sa.Uuid()),
        sa.column("stock_returned", sa.Boolean()),
        sa.column("last_error", sa.String()),
        sa.column("restock_items", sa.JSON()),
    )
    items = sa.table(
        "order_items",
        sa.column("order_id", sa.Uuid()),
        sa.column("product_id", sa.Integer()),
        sa.column("quantity", sa.Integer()),
    )
    # A previous attempt may already have added all stock before its response was lost.
    pending = connection.execute(
        sa.select(claims.c.id, claims.c.order_id).where(
            claims.c.stock_returned.is_(False),
            claims.c.last_error == "RETURN_STOCK_UNAVAILABLE",
        )
    ).all()
    for claim_id, order_id in pending:
        quantities = connection.execute(
            sa.select(items.c.product_id, sa.func.sum(items.c.quantity))
            .where(items.c.order_id == order_id)
            .group_by(items.c.product_id)
            .order_by(items.c.product_id)
        ).all()
        if quantities:
            connection.execute(
                claims.update().where(claims.c.id == claim_id).values(
                    restock_items=[{"product_id": pid, "quantity": qty} for pid, qty in quantities]
                )
            )


def downgrade():
    if op.get_bind().scalar(sa.text(
        "SELECT count(*) FROM return_requests WHERE restock_items IS NOT NULL "
        "OR refund_reference IS NOT NULL OR (status = 'REFUNDED' AND NOT stock_returned)"
    )):
        raise RuntimeError("Return history prevents downgrade; restore a verified backup instead")
    op.drop_column("return_requests", "restock_items")
    op.drop_column("return_requests", "refund_reference")
