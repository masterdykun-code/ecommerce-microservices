"""Outbox writes share the order transaction. No SMTP inside request handlers."""

from datetime import datetime, timezone
import os
from uuid import uuid4
from app.models import NotificationOutbox

KINDS = (
    "ORDER_PLACED",
    "PAYMENT_SUCCEEDED",
    "PAYMENT_FAILED",
    "ORDER_CANCELLED",
    "ORDER_SHIPPED",
    "ORDER_DELIVERED",
    "RETURN_REQUESTED",
    "RETURN_APPROVED",
    "REFUND_SUCCEEDED",
)


def enabled():
    return os.getenv("ORDER_EMAIL_ENABLED", "false").lower() == "true"


def enqueue(session, order, kind):
    if not enabled():
        return
    if kind not in KINDS:
        raise ValueError("Unsupported order email")
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    from sqlalchemy.dialects.sqlite import insert as sqlite_insert

    insert = pg_insert if session.get_bind().dialect.name == "postgresql" else sqlite_insert
    now = datetime.now(timezone.utc)
    payload = {
        "order_id": str(order.id),
        "kind": kind,
        "payment_provider": order.payment_provider,
        "currency": order.currency,
        "total_amount": str(order.total_amount),
        "subtotal_amount": str(order.subtotal_amount),
        "discount_amount": str(order.discount_amount),
        "shipping_fee": str(order.shipping_fee or 0),
        "coupon_code": order.coupon_code,
        "shipping": dict(order.shipping or {}),
        "tracking_number": order.tracking_number,
        "courier": order.courier,
        "cancellation_reason": order.cancellation_reason,
        "items": [
            {
                "name": line.product_name,
                "quantity": line.quantity,
                "unit_price": str(line.unit_price),
            }
            for line in order.items
        ],
    }
    session.execute(
        insert(NotificationOutbox)
        .values(
            id=uuid4(),
            order_id=order.id,
            customer_id=order.customer_id,
            kind=kind,
            payload=payload,
            status="PENDING",
            attempts=0,
            available_at=now,
            created_at=now,
        )
        .on_conflict_do_nothing(index_elements=["order_id", "kind"])
    )
