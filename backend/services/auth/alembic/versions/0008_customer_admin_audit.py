"""Record the administrator and reason in customer account audit events."""

import sqlalchemy as sa
from alembic import op

revision = "0008_customer_admin_audit"
down_revision = "0007_expiry_indexes"
branch_labels = depends_on = None


def upgrade():
    op.add_column("auth_audit", sa.Column("actor_id", sa.Uuid(), nullable=True))
    op.add_column("auth_audit", sa.Column("note", sa.String(300), nullable=True))


def downgrade():
    op.drop_column("auth_audit", "note")
    op.drop_column("auth_audit", "actor_id")
