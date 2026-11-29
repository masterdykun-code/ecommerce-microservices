"""Bind existing VNPAY sessions before switching to a new merchant."""

import os
from alembic import op
import sqlalchemy as sa

revision = "0004_session_merchants"
down_revision = "0003_refunds"
branch_labels = depends_on = None


def upgrade():
    op.add_column("payment_sessions", sa.Column("merchant_code", sa.String(64), nullable=True))
    connection = op.get_bind()
    terminal = (os.getenv("VNPAY_LEGACY_TMN_CODE") or os.getenv("VNPAY_TMN_CODE") or "").strip()
    if connection.scalar(sa.text("SELECT count(*) FROM payment_sessions")):
        if not terminal or len(terminal) > 64:
            raise RuntimeError(
                "Existing VNPAY sessions need their original merchant code before migration"
            )
        connection.execute(
            sa.text(
                "UPDATE payment_sessions SET merchant_code=:terminal WHERE merchant_code IS NULL"
            ),
            {"terminal": terminal},
        )


def downgrade():
    if (
        op.get_bind().scalar(sa.text("SELECT count(DISTINCT merchant_code) FROM payment_sessions"))
        > 1
    ):
        raise RuntimeError("Multiple merchant histories prevent dropping the session binding")
    op.drop_column("payment_sessions", "merchant_code")
