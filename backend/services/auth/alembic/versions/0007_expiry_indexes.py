"""Indexes for bounded cleanup of expired temporary data."""
from alembic import op
revision="0007_expiry_indexes"
down_revision="0006_phone_change_email"
branch_labels=depends_on=None


def upgrade():
    op.create_index("ix_auth_sessions_expires","auth_sessions",["expires_at"])
    op.create_index("ix_email_codes_expires","email_codes",["expires_at"])
    op.create_index("ix_phone_change_expires","phone_change_challenges",["expires_at"])


def downgrade():
    op.drop_index("ix_phone_change_expires",table_name="phone_change_challenges")
    op.drop_index("ix_email_codes_expires",table_name="email_codes")
    op.drop_index("ix_auth_sessions_expires",table_name="auth_sessions")
