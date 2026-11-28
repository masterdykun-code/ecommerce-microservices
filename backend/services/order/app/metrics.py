"""Read-only queue gauges; no customer/order identifiers become labels."""

from datetime import datetime, timezone
from prometheus_client.core import GaugeMetricFamily
from sqlalchemy import func, or_, and_, select
from sqlalchemy.exc import SQLAlchemyError
from app.database import SessionLocal
from app.models import Order

RECOVERABLE = (
    "CHECKOUT_PENDING",
    "CANCEL_PENDING",
    "PAYMENT_PENDING",
    "PAYMENT_CONFIRMING",
    "PAYMENT_RELEASING",
)


def recovery_predicate():
    return or_(
        Order.status.in_(RECOVERABLE),
        and_(
            Order.status == "PENDING_PAYMENT",
            Order.checkout_expires_at <= datetime.now(timezone.utc),
        ),
        and_(Order.status == "PAID", Order.cart_cleanup_status == "PENDING"),
    )


class BacklogCollector:
    def __init__(self, factory=SessionLocal):
        self.factory = factory

    def collect(self):
        backlog = GaugeMetricFamily(
            "commerce_order_recovery_pending", "Orders awaiting recovery", labels=["state"]
        )
        age = GaugeMetricFamily(
            "commerce_order_oldest_pending_seconds", "Age of oldest recoverable order"
        )
        success = GaugeMetricFamily(
            "commerce_order_metrics_db_ok", "Whether backlog query succeeded"
        )
        try:
            with self.factory() as db:
                rows = list(
                    db.execute(
                        select(Order.status, func.count(), func.min(Order.updated_at))
                        .where(recovery_predicate())
                        .group_by(Order.status)
                    )
                )
            counts = {state: count for state, count, _ in rows}
            for state in (*RECOVERABLE, "PENDING_PAYMENT", "PAID"):
                backlog.add_metric([state], counts.get(state, 0))
            oldest = min(
                (
                    updated.replace(tzinfo=timezone.utc) if updated.tzinfo is None else updated
                    for _, _, updated in rows
                ),
                default=None,
            )
            age.add_metric(
                [], max(0, (datetime.now(timezone.utc) - oldest).total_seconds()) if oldest else 0
            )
            success.add_metric([], 1)
        except SQLAlchemyError:
            success.add_metric([], 0)
        yield backlog
        yield age
        yield success


class NotificationCollector:
    def __init__(self, factory=SessionLocal):
        self.factory = factory

    def collect(self):
        from app.models import NotificationOutbox

        queue = GaugeMetricFamily(
            "commerce_notification_outbox", "Order emails by delivery state", labels=["state"]
        )
        age = GaugeMetricFamily(
            "commerce_notification_oldest_pending_seconds", "Oldest unsent order email age"
        )
        available = GaugeMetricFamily(
            "commerce_notification_metrics_db_ok", "Notification metrics query succeeded"
        )
        try:
            with self.factory() as db:
                counts = dict(
                    db.execute(
                        select(NotificationOutbox.status, func.count()).group_by(
                            NotificationOutbox.status
                        )
                    ).all()
                )
                oldest = db.scalar(
                    select(func.min(NotificationOutbox.created_at)).where(
                        NotificationOutbox.status.in_(("PENDING", "SENDING"))
                    )
                )
            for state in ("PENDING", "SENDING", "SENT", "DEAD", "HELD"):
                queue.add_metric([state], counts.get(state, 0))
            if oldest and oldest.tzinfo is None:
                oldest = oldest.replace(tzinfo=timezone.utc)
            age.add_metric(
                [], max(0, (datetime.now(timezone.utc) - oldest).total_seconds()) if oldest else 0
            )
            available.add_metric([], 1)
        except SQLAlchemyError:
            available.add_metric([], 0)
        yield queue
        yield age
        yield available
