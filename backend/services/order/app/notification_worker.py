"""Independent SMTP worker: durable leases, bounded retries and no financial writes."""

from datetime import datetime, timedelta, timezone
import logging
from pathlib import Path
import signal
import tempfile
import threading
from uuid import uuid4
from sqlalchemy import and_, or_, select
from app.clients import CommerceClient
from app.database import SessionLocal
from app.models import NotificationOutbox
from app.notifications import enabled
from app.notification_delivery import DeliveryError, send_event

MAX_ATTEMPTS = 6
LEASE_SECONDS = 120
log = logging.getLogger("order.notifications")


def claim(factory, now=None):
    now = now or datetime.now(timezone.utc)
    with factory() as db:
        row = db.scalar(
            select(NotificationOutbox)
            .where(
                or_(
                    and_(
                        NotificationOutbox.status == "PENDING",
                        NotificationOutbox.available_at <= now,
                    ),
                    and_(
                        NotificationOutbox.status == "SENDING",
                        NotificationOutbox.locked_until <= now,
                    ),
                )
            )
            .order_by(NotificationOutbox.created_at, NotificationOutbox.id)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if row is None:
            return None
        if row.attempts >= MAX_ATTEMPTS:
            row.status, row.last_error = "DEAD", "RETRY_EXHAUSTED_AFTER_LEASE"
            row.lease_token, row.locked_until = None, None
            db.commit()
            return None
        row.status, row.lease_token, row.locked_until = (
            "SENDING",
            uuid4(),
            now + timedelta(seconds=LEASE_SECONDS),
        )
        row.attempts += 1
        db.commit()
        return {
            "id": row.id,
            "token": row.lease_token,
            "customer_id": row.customer_id,
            "recipient": row.recipient,
            "payload": row.payload,
        }


def run_once(
    factory=SessionLocal, client=None, sender=send_event, heartbeat=None, limit=10, cancelled=None
):
    if not enabled():
        return 0
    pulse = heartbeat or (lambda: None)
    own_client = client is None
    client = client or CommerceClient()
    sent = 0
    try:
        for _ in range(limit):
            if cancelled and cancelled():
                break
            pulse()
            event = claim(factory)
            if event is None:
                break
            error = None
            try:
                recipient = event["recipient"]
                if not recipient:
                    contact = client.notification_contact(event["customer_id"])
                    if not contact.eligible:
                        raise DeliveryError("RECIPIENT_UNAVAILABLE")
                    recipient = contact.email
                    with factory() as db:
                        row = db.scalar(
                            select(NotificationOutbox)
                            .where(NotificationOutbox.id == event["id"])
                            .with_for_update()
                        )
                        if row.status != "SENDING" or row.lease_token != event["token"]:
                            continue
                        row.recipient = recipient
                        db.commit()
                sender(recipient, event["id"], event["payload"])
            except DeliveryError as failure:
                error = (
                    str(failure)
                    if str(failure)
                    in (
                        "SMTP_NOT_CONFIGURED",
                        "SMTP_RECIPIENT_REJECTED",
                        "SMTP_DELIVERY_FAILED",
                        "RECIPIENT_INVALID",
                        "RECIPIENT_UNAVAILABLE",
                        "STORE_URL_INVALID",
                    )
                    else "DELIVERY_FAILED"
                )
            except Exception:
                error = "DELIVERY_DEPENDENCY_FAILED"
            finally:
                pulse()
            with factory() as db:
                row = db.scalar(
                    select(NotificationOutbox)
                    .where(NotificationOutbox.id == event["id"])
                    .with_for_update()
                )
                if row.status != "SENDING" or row.lease_token != event["token"]:
                    continue
                row.lease_token, row.locked_until = None, None
                if error:
                    row.last_error = error
                    row.status = (
                        "DEAD"
                        if row.attempts >= MAX_ATTEMPTS
                        or error
                        in ("RECIPIENT_INVALID", "RECIPIENT_UNAVAILABLE", "STORE_URL_INVALID")
                        else "PENDING"
                    )
                    row.available_at = datetime.now(timezone.utc) + timedelta(
                        seconds=min(3600, 60 * 2 ** (row.attempts - 1))
                    )
                else:
                    row.status, row.sent_at, row.last_error = (
                        "SENT",
                        datetime.now(timezone.utc),
                        None,
                    )
                    sent += 1
                db.commit()
        return sent
    finally:
        if own_client:
            client.close()


def main():
    logging.basicConfig(level=logging.INFO)
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())

    def pulse():
        (Path(tempfile.gettempdir()) / "notification-worker.heartbeat").touch()

    while not stop.is_set():
        pulse()
        try:
            run_once(heartbeat=pulse, cancelled=stop.is_set)
        except Exception:
            log.error("Notification pass failed; durable queue retained.")
        for _ in range(5):
            pulse()
            if stop.wait(2):
                break


if __name__ == "__main__":
    main()
