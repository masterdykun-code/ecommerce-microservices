"""Canonical phone numbers are unique across all accounts; NULL remains optional."""
import re

from alembic import op
import sqlalchemy as sa

revision = "0005_unique_user_phone"
down_revision = "0004_phone_verification"
branch_labels = depends_on = None


def canonical_phone(value):
    # Keep the backfill rules here so a future application change cannot alter this migration.
    if value is None:
        return None
    value = re.sub(r"[\s().-]", "", value.strip())
    if not value:
        return None
    if value.startswith("00"):
        value = "+" + value[2:]
    if re.fullmatch(r"0[0-9]{9}", value):
        value = "+84" + value[1:]
    if not re.fullmatch(r"\+[1-9][0-9]{8,14}", value):
        raise RuntimeError("Invalid legacy phone: correct it before applying the unique-phone migration")
    return value


def upgrade():
    users = sa.table("users", sa.column("id", sa.Uuid()), sa.column("phone", sa.String(16)))
    connection = op.get_bind()
    rows = [(user_id, phone, canonical_phone(phone)) for user_id, phone in connection.execute(sa.select(users.c.id, users.c.phone))]
    owners = {}
    for user_id, old, phone in rows:
        if phone is not None and phone in owners:
            raise RuntimeError("Duplicate legacy phones: select the owner and clear duplicates before applying the unique-phone migration")
        if phone is not None:
            owners[phone] = user_id
    # Validate every row before making changes. Never choose an owner or erase conflicts silently.
    for user_id, old, phone in rows:
        if old != phone:
            connection.execute(users.update().where(users.c.id == user_id).values(phone=phone))
    op.create_index("uq_users_phone", "users", ["phone"], unique=True)


def downgrade():
    op.drop_index("uq_users_phone", table_name="users")
