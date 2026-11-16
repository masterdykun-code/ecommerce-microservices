"""Allow store administrators to respond without modifying customer reviews."""
from alembic import op
import sqlalchemy as sa

revision = "0002_shop_replies"
down_revision = "0001_create_reviews"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("reviews", sa.Column("reply_comment", sa.String(2000), nullable=True))
    op.add_column("reviews", sa.Column("reply_by", sa.Uuid(as_uuid=True), nullable=True))
    op.add_column("reviews", sa.Column("replied_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    for column in ("replied_at", "reply_by", "reply_comment"):
        op.drop_column("reviews", column)
