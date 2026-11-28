from pathlib import Path
from uuid import uuid4
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text


def test_identity_migration_preserves_existing_users_and_marks_only_legacy_accounts_verified(tmp_path, monkeypatch):
    root=Path(__file__).resolve().parents[1]
    url="sqlite+pysqlite:///"+(tmp_path/'auth.sqlite').as_posix()
    monkeypatch.setenv('DATABASE_URL',url)
    config=Config(str(root/'alembic.ini'))
    config.set_main_option('script_location',str(root/'alembic'))
    command.upgrade(config,'0001_create_users')
    engine=create_engine(url)
    identifier=uuid4().hex
    with engine.begin() as db:
        db.execute(text("INSERT INTO users (id,email,password_hash,role,is_active) VALUES (:id,'legacy@example.com','unchanged-hash','admin',true)"),{'id':identifier})
    command.upgrade(config,'head')
    with engine.begin() as db:
        row=db.execute(text('SELECT id,password_hash,role,is_email_verified,google_sub FROM users')).one()
        assert row[0]==identifier and row[1]=='unchanged-hash' and row[2]=='admin' and row[3] == 1 and row[4] is None
        db.execute(text("INSERT INTO users (id,email,password_hash,role,is_active) VALUES (:id,'new@example.com','new-hash','customer',true)"),{'id':uuid4().hex})
        assert db.execute(text("SELECT is_email_verified FROM users WHERE email='new@example.com'")).scalar()==0
        for table in ('email_codes','auth_sessions','auth_audit'):
            assert db.execute(text(f'SELECT count(*) FROM {table}')).scalar()==0
    engine.dispose()
