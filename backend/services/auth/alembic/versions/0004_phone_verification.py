"""Verified contact phone and authenticated local/Twilio SMS challenges."""
from alembic import op
import sqlalchemy as sa
revision="0004_phone_verification"
down_revision="0003_profile_recovery"
branch_labels=depends_on=None


def upgrade():
    op.add_column("users",sa.Column("phone_verified_at",sa.DateTime(timezone=True)))
    op.add_column("users",sa.Column("phone_verification_method",sa.String(16)))
    op.create_table("phone_challenges",sa.Column("user_id",sa.Uuid(),sa.ForeignKey("users.id"),primary_key=True),
        sa.Column("request_id",sa.Uuid(),nullable=False),sa.Column("phone",sa.String(16),nullable=False),sa.Column("provider",sa.String(16),nullable=False),
        sa.Column("reference",sa.String(40)),sa.Column("code_hash",sa.String(64)),sa.Column("test_code",sa.String(6)),
        sa.Column("expires_at",sa.DateTime(timezone=True),nullable=False),sa.Column("requested_at",sa.DateTime(timezone=True),nullable=False),
        sa.Column("window_start",sa.DateTime(timezone=True),nullable=False),sa.Column("sent_count",sa.Integer(),nullable=False),sa.Column("attempts",sa.Integer(),nullable=False))


def downgrade():
    op.drop_table("phone_challenges")
    op.drop_column("users","phone_verification_method")
    op.drop_column("users","phone_verified_at")
