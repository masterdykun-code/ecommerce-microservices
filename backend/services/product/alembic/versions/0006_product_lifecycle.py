"""Keep product history, add SKU, and allow returned stock receipts."""
from alembic import op
import sqlalchemy as sa
revision = "0006_product_lifecycle"
down_revision = "0005_admin_audit"
branch_labels = depends_on = None


def upgrade():
    op.add_column("products", sa.Column("sku", sa.String(40), nullable=True))
    rows=op.get_bind().execute(sa.text("SELECT id FROM products ORDER BY id"))
    for row in rows:
        op.get_bind().execute(sa.text("UPDATE products SET sku=:sku WHERE id=:id"), {"id":row.id,"sku":f"MOC-{row.id:06d}"})
    with op.batch_alter_table("products") as batch:
        batch.alter_column("sku", existing_type=sa.String(40), nullable=False)
        batch.add_column(sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()))
        batch.create_unique_constraint("uq_products_sku", ["sku"])
        batch.create_check_constraint("ck_products_sku", "sku = upper(sku) AND length(sku) BETWEEN 3 AND 40")
    with op.batch_alter_table("inventory_reservations") as batch:
        batch.drop_constraint("ck_inventory_reservations_status", type_="check")
        batch.create_check_constraint("ck_inventory_reservations_status", "status IN ('RESERVED', 'COMMITTED', 'RELEASED', 'RETURNED')")


def downgrade():
    # Returned receipts must not be silently rewritten during a rollback.
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM inventory_reservations WHERE status='RETURNED'")):
        raise RuntimeError("Returned inventory receipts prevent rollback")
    with op.batch_alter_table("inventory_reservations") as batch:
        batch.drop_constraint("ck_inventory_reservations_status", type_="check")
        batch.create_check_constraint("ck_inventory_reservations_status", "status IN ('RESERVED', 'COMMITTED', 'RELEASED')")
    with op.batch_alter_table("products") as batch:
        batch.drop_constraint("ck_products_sku", type_="check")
        batch.drop_constraint("uq_products_sku", type_="unique")
        batch.drop_column("is_active")
        batch.drop_column("sku")
