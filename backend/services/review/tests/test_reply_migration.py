from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text


def test_reply_migration_preserves_customer_review(tmp_path, monkeypatch):
    service = Path(__file__).resolve().parents[1]
    url = "sqlite+pysqlite:///" + (tmp_path / "existing-reviews.sqlite").as_posix()
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(service / "alembic.ini"))
    config.set_main_option("script_location", str(service / "alembic"))
    command.upgrade(config, "0001_create_reviews")
    engine = create_engine(url)
    review_id = uuid4().hex
    try:
        with engine.begin() as connection:
            connection.execute(text("INSERT INTO reviews (id, customer_id, product_id, rating, comment, verified_order_id) VALUES (:id, :customer, 1, 2, 'Original review', :proof)"), {"id": review_id, "customer": uuid4().hex, "proof": uuid4().hex})
        command.upgrade(config, "head")
        with engine.connect() as connection:
            assert tuple(connection.execute(text("SELECT rating, comment, reply_comment, reply_by, replied_at FROM reviews WHERE id = :id"), {"id": review_id}).one()) == (2, "Original review", None, None, None)
    finally:
        engine.dispose()
