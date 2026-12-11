"""Record how many units from each returned line come back to saleable stock."""

from alembic import op
import sqlalchemy as sa

revision = "0007_partial_restocks"
down_revision = "0006_product_lifecycle"
branch_labels = depends_on = None


def upgrade():
    with op.batch_alter_table("inventory_reservation_items") as batch:
        batch.add_column(sa.Column("restocked_quantity", sa.Integer()))
        batch.create_check_constraint(
            "ck_inventory_item_restocked_quantity",
            "restocked_quantity >= 0 AND restocked_quantity <= quantity",
        )
    op.execute(sa.text(
        "UPDATE inventory_reservation_items SET restocked_quantity = quantity "
        "WHERE order_id IN (SELECT order_id FROM inventory_reservations WHERE status='RETURNED')"
    ))


def downgrade():
    if op.get_bind().scalar(sa.text(
        "SELECT count(*) FROM inventory_reservation_items WHERE restocked_quantity < quantity"
    )):
        raise RuntimeError("Partial stock return history prevents downgrade")
    with op.batch_alter_table("inventory_reservation_items") as batch:
        batch.drop_constraint("ck_inventory_item_restocked_quantity", type_="check")
        batch.drop_column("restocked_quantity")
