from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text


def test_reporting_migration_preserves_paid_orders_and_marks_legacy_time(tmp_path, monkeypatch):
    service = Path(__file__).resolve().parents[1]
    url = "sqlite+pysqlite:///" + (tmp_path / "paid-history.sqlite").as_posix()
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(service / "alembic.ini"))
    config.set_main_option("script_location", str(service / "alembic"))
    command.upgrade(config, "0002_payment_workflow")
    engine = create_engine(url)
    order_id = uuid4().hex
    try:
        with engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO orders (id, customer_id, idempotency_key, status, total_amount, payment_id, payment_status, updated_at) "
                "VALUES (:id, :customer, 'legacy-paid', 'PAID', 24.50, :payment, 'SUCCEEDED', '2026-11-15 17:00:00')"
            ), {"id": order_id, "customer": uuid4().hex, "payment": uuid4().hex})
            connection.execute(text("INSERT INTO order_items (order_id, product_id, product_name, quantity, unit_price) VALUES (:id, 1, 'Legacy item', 2, 12.25)"), {"id": order_id})
        command.upgrade(config, "head")
        with engine.connect() as connection:
            row = connection.execute(text("SELECT status, total_amount, subtotal_amount, discount_amount, coupon_code, paid_at, paid_at_estimated FROM orders WHERE id = :id"), {"id": order_id}).one()
            assert tuple(row[:5]) == ("PAID", 24.5, 24.5, 0, None)
            assert str(row[5]).startswith("2026-11-15 17:00:00") and row[6] == 1
            assert connection.execute(text("SELECT quantity, unit_price FROM order_items WHERE order_id = :id"), {"id": order_id}).one() == (2, 12.25)
    finally:
        engine.dispose()
