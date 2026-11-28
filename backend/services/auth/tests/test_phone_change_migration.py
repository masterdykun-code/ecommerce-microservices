from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text


def test_email_phone_migration_preserves_users_unique_phone_and_sessions_but_discards_sms_codes(tmp_path, monkeypatch):
    service = Path(__file__).resolve().parents[1]
    url = 'sqlite+pysqlite:///'+(tmp_path/'phone-change.sqlite').as_posix()
    monkeypatch.setenv('DATABASE_URL', url)
    config = Config(str(service/'alembic.ini'))
    config.set_main_option('script_location', str(service/'alembic'))
    command.upgrade(config, '0005_unique_user_phone')
    engine = create_engine(url)
    user_id = uuid4().hex
    with engine.begin() as db:
        db.execute(text("INSERT INTO users (id,email,password_hash,phone,phone_verified_at,phone_verification_method) VALUES (:id,'owner@example.com','hash','+84901234567',CURRENT_TIMESTAMP,'local')"), {'id':user_id})
        db.execute(text("INSERT INTO phone_challenges (user_id,request_id,phone,provider,test_code,expires_at,requested_at,window_start,sent_count,attempts) VALUES (:id,:request,'+84912345678','local','123456',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,1,0)"), {'id':user_id,'request':uuid4().hex})
        db.execute(text("INSERT INTO auth_sessions (id,user_id,expires_at) VALUES (:sid,:id,CURRENT_TIMESTAMP)"), {'sid':uuid4().hex,'id':user_id})
    command.upgrade(config, 'head')
    with engine.connect() as db:
        assert db.execute(text('SELECT phone FROM users WHERE id=:id'), {'id':user_id}).scalar() == '+84901234567'
        assert db.execute(text('SELECT count(*) FROM auth_sessions')).scalar() == 1
        assert db.execute(text('SELECT count(*) FROM phone_change_challenges')).scalar() == 0
    schema = inspect(engine)
    assert 'phone_challenges' not in schema.get_table_names()
    assert 'phone_verified_at' not in {column['name'] for column in schema.get_columns('users')}
    assert any(index['name'] == 'uq_users_phone' and index['unique'] for index in schema.get_indexes('users'))
    command.downgrade(config, '0005_unique_user_phone')
    with engine.connect() as db:
        assert db.execute(text('SELECT phone FROM users')).scalar() == '+84901234567'
        assert db.execute(text('SELECT count(*) FROM phone_challenges')).scalar() == 0
        assert db.execute(text('SELECT phone_verified_at FROM users')).scalar() is None
    command.upgrade(config, 'head')
    engine.dispose()
