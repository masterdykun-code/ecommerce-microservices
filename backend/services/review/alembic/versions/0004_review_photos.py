"""Attach compressed photos without rewriting existing review rows."""

from alembic import op
import sqlalchemy as sa

revision = "0004_review_photos"
down_revision = "0003_admin_audit"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "review_photos",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "review_id",
            sa.Uuid(),
            sa.ForeignKey("reviews.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
    )
    op.create_index("ix_review_photos_review_id", "review_photos", ["review_id"])


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM review_photos")):
        raise RuntimeError("Existing photos prevent downgrade. Restore a verified backup.")
    op.drop_table("review_photos")
