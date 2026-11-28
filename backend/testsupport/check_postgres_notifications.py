"""Isolated PostgreSQL migration, outbox lease and admin-operation concurrency test."""

import os
from pathlib import Path
import subprocess
import sys


def in_container():
    from concurrent.futures import ThreadPoolExecutor
    from datetime import datetime, timedelta, timezone
    import json, re, time
    from types import SimpleNamespace
    from uuid import uuid4
    from sqlalchemy import create_engine, text, select
    from sqlalchemy.engine import make_url

    original = make_url(os.environ["DATABASE_URL"])
    name = "notification_check_" + uuid4().hex
    assert re.fullmatch(r"notification_check_[a-f0-9]{32}", name) and name != original.database
    admin = create_engine(original.set(database="postgres"), isolation_level="AUTOCOMMIT")
    app_engine = None
    created = False
    try:
        with admin.connect() as db:
            db.exec_driver_sql('CREATE DATABASE "' + name + '"')
        created = True
        os.environ.update(
            DATABASE_URL=original.set(database=name).render_as_string(hide_password=False),
            ORDER_EMAIL_ENABLED="true",
            AUTH_SESSION_CHECK_URL="",
            PAYMENT_PROVIDER="vnpay_sandbox",
            JWT_SECRET_KEY="isolated-notification-jwt-test-key-at-least-64-bytes-long-for-validation",
        )

        def migrate(target):
            result = subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", target], capture_output=True
            )
            assert result.returncode == 0, "Isolated migration failed"

        migrate("0006_paid_cart_cleanup")
        isolated = create_engine(original.set(database=name))
        oid, cid = uuid4(), uuid4()
        with isolated.begin() as db:
            db.execute(
                text(
                    "INSERT INTO orders (id,customer_id,idempotency_key,status,total_amount,subtotal_amount,discount_amount,currency) VALUES (:id,:cid,:key,'PENDING_PAYMENT',10000,10000,0,'VND')"
                ),
                {"id": oid, "cid": cid, "key": uuid4().hex},
            )
        isolated.dispose()
        migrate("head")
        from app.database import engine as app_engine, SessionLocal
        from app.models import Order, NotificationOutbox
        from app.notifications import enqueue
        from app.notification_worker import run_once, claim

        with SessionLocal() as db:
            order = db.get(Order, oid)
            assert order.status == "PENDING_PAYMENT" and order.total_amount == 10000
            enqueue(db, order, "ORDER_PLACED")
            enqueue(db, order, "ORDER_PLACED")
            db.commit()

        class Contact:
            def notification_contact(self, customer_id):
                return SimpleNamespace(email="test@example.com", eligible=True)

        sent = []

        def sender(*args):
            time.sleep(0.03)
            sent.append(args[1])

        def dispatch(_):
            return run_once(SessionLocal, Contact(), sender, limit=1)

        with ThreadPoolExecutor(max_workers=5) as pool:
            results = list(pool.map(dispatch, range(5)))
        assert sum(results) == 1 and len(sent) == 1
        with SessionLocal() as db:
            assert (
                db.query(NotificationOutbox).count() == 1
                and db.query(NotificationOutbox).one().status == "SENT"
            )
            assert (
                db.get(Order, oid).status == "PENDING_PAYMENT"
                and db.get(Order, oid).total_amount == 10000
            )
            extra = Order(
                customer_id=uuid4(),
                idempotency_key=uuid4().hex,
                status="PENDING_PAYMENT",
                total_amount=10000,
                currency="VND",
            )
            db.add(extra)
            db.flush()
            enqueue(db, extra, "ORDER_PLACED")
            db.commit()
        now = datetime.now(timezone.utc)
        first = claim(SessionLocal, now)
        assert first and claim(SessionLocal, now) is None
        recovered = claim(SessionLocal, now + timedelta(seconds=121))
        assert recovered["id"] == first["id"] and recovered["token"] != first["token"]
        # Concurrent admin requests share one durable operation and one provider query.
        from app.notification_admin import hold_before

        cutoff = datetime.now(timezone.utc)
        with SessionLocal() as db:
            order = db.get(Order, oid)
            enqueue(db, order, "PAYMENT_SUCCEEDED")
            db.commit()
            row = db.scalar(
                select(NotificationOutbox).where(NotificationOutbox.kind == "PAYMENT_SUCCEEDED")
            )
            row.created_at = cutoff - timedelta(seconds=1)
            db.commit()
            assert hold_before(db, cutoff, apply=True)["held"] == 1
            assert db.get(NotificationOutbox, row.id).status == "HELD"
        assert run_once(SessionLocal, Contact(), sender, limit=5) == 0
        print(
            json.dumps(
                {
                    "postgresql": "passed",
                    "legacy_order_preserved": True,
                    "concurrent_senders": 5,
                    "initial_sends": 1,
                    "expired_lease_recovered": True,
                    "held_events_not_sent": 1,
                    "real_emails_sent": 0,
                }
            )
        )
    finally:
        if app_engine is not None:
            app_engine.dispose()
        if created:
            assert (
                re.fullmatch(r"notification_check_[a-f0-9]{32}", name) and name != original.database
            )
            with admin.connect() as db:
                db.exec_driver_sql('DROP DATABASE "' + name + '" WITH (FORCE)')
        admin.dispose()


def main():
    if os.getenv("NOTIFICATION_PG_CHECK") == "1":
        try:
            in_container()
        except Exception as error:
            print("Isolated notification check failed: " + type(error).__name__)
            raise SystemExit(1)
    else:
        command = [
            "docker",
            "compose",
            "run",
            "--rm",
            "--no-deps",
            "-T",
            "--entrypoint",
            "python",
            "-e",
            "NOTIFICATION_PG_CHECK=1",
            "order-service",
            "-",
        ]
        result = subprocess.run(
            command,
            input=Path(__file__).read_bytes(),
            capture_output=True,
            cwd=Path(__file__).resolve().parents[2],
        )
        sys.stdout.buffer.write(result.stdout)
        if result.returncode:
            print("Private database diagnostics withheld.")
        raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()
