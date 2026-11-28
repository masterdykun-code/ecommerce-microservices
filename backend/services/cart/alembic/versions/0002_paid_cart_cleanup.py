"""Cart generations and monotonically counted units; durable order cleanup receipts."""
from uuid import uuid4
from alembic import op
import sqlalchemy as sa
revision = "0002_paid_cart_cleanup"
down_revision = "0001_create_cart_items"
branch_labels = depends_on = None


def upgrade():
    op.add_column("cart_items", sa.Column("generation", sa.Uuid(), nullable=True))
    op.add_column("cart_items", sa.Column("added_total", sa.BigInteger(), nullable=False, server_default="0"))
    op.add_column("cart_items", sa.Column("removed_total", sa.BigInteger(), nullable=False, server_default="0"))
    table=sa.table("cart_items",sa.column("customer_id",sa.Uuid()),sa.column("product_id",sa.Integer()),sa.column("quantity",sa.Integer()),sa.column("generation",sa.Uuid()),sa.column("added_total",sa.BigInteger()))
    connection=op.get_bind()
    for customer,product,quantity in connection.execute(sa.select(table.c.customer_id,table.c.product_id,table.c.quantity)).all():
        connection.execute(table.update().where(table.c.customer_id==customer,table.c.product_id==product).values(generation=uuid4(),added_total=quantity))
    with op.batch_alter_table("cart_items") as batch:
        batch.alter_column("generation",existing_type=sa.Uuid(),nullable=False)
        batch.create_check_constraint("ck_cart_items_counters","added_total >= removed_total AND removed_total >= 0 AND quantity = added_total - removed_total")
    op.create_table("cart_completions",sa.Column("order_id",sa.Uuid(),primary_key=True),
        sa.Column("customer_id",sa.Uuid(),nullable=False),sa.Column("payload_hash",sa.String(64),nullable=False),
        sa.Column("removed_items",sa.JSON(),nullable=False),sa.Column("created_at",sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()))
    op.create_index("ix_cart_completions_customer_id","cart_completions",["customer_id"])


def downgrade():
    op.drop_table("cart_completions")
    with op.batch_alter_table("cart_items") as batch:
        batch.drop_constraint("ck_cart_items_counters",type_="check")
        for name in ("generation","added_total","removed_total"):batch.drop_column(name)
