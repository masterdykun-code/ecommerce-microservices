"""Attach compressed photos without rewriting existing return rows."""

from alembic import op
import sqlalchemy as sa

revision = "0011_return_photos"
down_revision = "0010_separate_return_stock"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "return_photos",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "return_id",
            sa.Uuid(),
            sa.ForeignKey("return_requests.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("source_hash", sa.String(64), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
    )
    op.create_index("ix_return_photos_return_id", "return_photos", ["return_id"])


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM return_photos")):
        raise RuntimeError("Existing photos prevent downgrade. Restore a verified backup.")
    op.drop_table("return_photos")
