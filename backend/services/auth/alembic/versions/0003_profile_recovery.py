"""Personal profile fields and a short-lived reset grant after email-code verification."""
from alembic import op
import sqlalchemy as sa
revision = "0003_profile_recovery"
down_revision = "0002_identity_recovery"
branch_labels = depends_on = None


def upgrade():
    for column in [sa.Column("full_name", sa.String(120)), sa.Column("phone", sa.String(16)),
        sa.Column("date_of_birth", sa.Date()), sa.Column("address", sa.String(300)), sa.Column("city", sa.String(100))]:
        op.add_column("users", column)
    op.add_column("email_codes", sa.Column("reset_token_hash", sa.String(64)))
    op.add_column("email_codes", sa.Column("reset_expires_at", sa.DateTime(timezone=True)))


def downgrade():
    op.drop_column("email_codes", "reset_expires_at")
    op.drop_column("email_codes", "reset_token_hash")
    for name in ("city", "address", "date_of_birth", "phone", "full_name"):
        op.drop_column("users", name)
