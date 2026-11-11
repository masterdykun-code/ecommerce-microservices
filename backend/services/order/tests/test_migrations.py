from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text


def test_payment_migration_preserves_existing_order_and_lines(tmp_path, monkeypatch):
    service = Path(__file__).resolve().parents[1]
    url = f"sqlite+pysqlite:///{(tmp_path / 'existing-order.sqlite').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(service / "alembic.ini"))
    config.set_main_option("script_location", str(service / "alembic"))
    command.upgrade(config, "0001_create_orders")
    engine = create_engine(url)
    order_id, customer = uuid4().hex, uuid4().hex
    try:
        with engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO orders (id, customer_id, idempotency_key, status, total_amount) "
                "VALUES (:id, :customer, 'before-upgrade', 'PENDING_PAYMENT', 24.50)"
            ), {"id": order_id, "customer": customer})
            connection.execute(text(
                "INSERT INTO order_items (order_id, product_id, product_name, quantity, unit_price) "
                "VALUES (:id, 1, 'Existing product', 2, 12.25)"
            ), {"id": order_id})
        command.upgrade(config, "head")
        with engine.connect() as connection:
            row = connection.execute(text(
                "SELECT status, total_amount, currency, payment_id, payment_status, payment_outcome "
                "FROM orders WHERE id = :id"
            ), {"id": order_id}).one()
            assert tuple(row) == ("PENDING_PAYMENT", 24.5, "VND", None, None, None)
            line = connection.execute(text(
                "SELECT product_name, quantity, unit_price FROM order_items WHERE order_id = :id"
            ), {"id": order_id}).one()
            assert tuple(line) == ("Existing product", 2, 12.25)
    finally:
        engine.dispose()
