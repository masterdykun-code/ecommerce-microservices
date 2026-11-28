from pathlib import Path
from uuid import UUID

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text


def test_migration_preserves_legacy_cart_quantity_and_timestamps(tmp_path, monkeypatch):
    service=Path(__file__).resolve().parents[1]
    url='sqlite+pysqlite:///'+(tmp_path/'legacy.sqlite').as_posix()
    monkeypatch.setenv('DATABASE_URL',url)
    cfg=Config(str(service/'alembic.ini'));cfg.set_main_option('script_location',str(service/'alembic'))
    command.upgrade(cfg,'0001_create_cart_items')
    engine=create_engine(url)
    customer='11111111111141118111111111111111'
    with engine.begin() as db:
        db.execute(text("INSERT INTO cart_items (customer_id,product_id,quantity,created_at,updated_at) VALUES (:customer,1,3,'2026-11-01 00:00:00','2026-11-01 00:00:00')"),{'customer':customer})
    command.upgrade(cfg,'head')
    with engine.connect() as db:
        row=db.execute(text('SELECT quantity,generation,added_total,removed_total,updated_at FROM cart_items')).one()
        assert row[0]==3 and UUID(row[1]) and row[2:4]==(3,0) and row[4].startswith('2026-11-01')
        assert db.execute(text('SELECT count(*) FROM cart_completions')).scalar()==0
    engine.dispose()
