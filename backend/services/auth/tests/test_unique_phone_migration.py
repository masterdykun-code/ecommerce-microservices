from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError


def legacy_database(tmp_path,monkeypatch):
    service=Path(__file__).resolve().parents[1]
    url='sqlite+pysqlite:///'+(tmp_path/'phones.sqlite').as_posix()
    monkeypatch.setenv('DATABASE_URL',url)
    cfg=Config(str(service/'alembic.ini'));cfg.set_main_option('script_location',str(service/'alembic'))
    command.upgrade(cfg,'0004_phone_verification')
    return cfg,create_engine(url)


def insert(db,email,phone):
    db.execute(text("INSERT INTO users (id,email,password_hash,role,is_active,phone) VALUES (:id,:email,'test-hash','customer',true,:phone)"),{'id':uuid4().hex,'email':email,'phone':phone})


def test_unique_phone_migration_normalizes_and_preserves_users(tmp_path,monkeypatch):
    cfg,engine=legacy_database(tmp_path,monkeypatch)
    with engine.begin() as db:
        insert(db,'first@example.com','0901234567');insert(db,'second@example.com',None)
    command.upgrade(cfg,'head')
    with engine.connect() as db:
        assert db.execute(text("SELECT phone FROM users WHERE email='first@example.com'")).scalar()=='+84901234567'
        assert db.execute(text('SELECT count(*) FROM users')).scalar()==2
    with engine.begin() as db:insert(db,'third@example.com',None)
    with pytest.raises(IntegrityError):
        with engine.begin() as db:insert(db,'duplicate@example.com','+84901234567')
    engine.dispose()


def test_migration_refuses_canonical_duplicates_without_selecting_owner_or_erasing_data(tmp_path,monkeypatch):
    cfg,engine=legacy_database(tmp_path,monkeypatch)
    with engine.begin() as db:
        insert(db,'first@example.com','0901234567');insert(db,'second@example.com','+84901234567')
    with pytest.raises(RuntimeError,match='Duplicate legacy phones'):command.upgrade(cfg,'head')
    with engine.connect() as db:
        assert set(db.execute(text('SELECT phone FROM users')).scalars())=={'0901234567','+84901234567'}
        assert db.execute(text('SELECT version_num FROM alembic_version')).scalar()=='0004_phone_verification'
    engine.dispose()
