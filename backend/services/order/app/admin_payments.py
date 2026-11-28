"""Audited admin reconciliation; provider results remain authoritative."""

from datetime import datetime, timezone
from uuid import UUID
from commerce_security import Principal, require_admin
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.database import get_session
from app.models import AdminAudit, NotificationOutbox, Order, PaymentReconciliation
from app.schemas import OrderRead

router = APIRouter()


class ActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    note: str = Field(min_length=5, max_length=300)


def utc(value):
    return value.replace(tzinfo=timezone.utc) if value and value.tzinfo is None else value


def action_read(row):
    return {
        "id": row.id,
        "actor_id": row.actor_id,
        "note": row.note,
        "status": row.status,
        "error_code": row.error_code,
        "snapshot": row.snapshot,
        "created_at": utc(row.created_at),
        "finished_at": utc(row.finished_at),
    }


def notification_read(row):
    return {
        "id": row.id,
        "kind": row.kind,
        "status": row.status,
        "attempts": row.attempts,
        "last_error": row.last_error,
        "created_at": utc(row.created_at),
        "available_at": utc(row.available_at),
        "sent_at": utc(row.sent_at),
    }


def details(db, order):
    history = db.scalars(
        select(PaymentReconciliation)
        .where(PaymentReconciliation.order_id == order.id)
        .order_by(PaymentReconciliation.created_at.desc(), PaymentReconciliation.id)
        .limit(20)
    )
    notifications = db.scalars(
        select(NotificationOutbox)
        .where(NotificationOutbox.order_id == order.id)
        .order_by(NotificationOutbox.created_at, NotificationOutbox.id)
        .limit(50)
    )
    return {
        "order": OrderRead.model_validate(order),
        "history": [action_read(row) for row in history],
        "notifications": [notification_read(row) for row in notifications],
    }


@router.get("/orders/admin/{order_id}/reconciliation", dependencies=[Depends(require_admin)])
def inspect_order(order_id: UUID, db: Session = Depends(get_session)):
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(404, "Order not found")
    return details(db, order)


@router.post("/orders/admin/notifications/{event_id}/retry")
def retry_notification(
    event_id: UUID,
    payload: ActionRequest,
    actor: Principal = Depends(require_admin),
    db: Session = Depends(get_session),
):
    row = db.scalar(
        select(NotificationOutbox).where(NotificationOutbox.id == event_id).with_for_update()
    )
    if not row:
        raise HTTPException(404, "Notification not found")
    if row.status != "DEAD":
        raise HTTPException(409, "Chỉ thử lại email đã hết lượt gửi hoặc bị dừng.")
    row.status, row.attempts, row.last_error = "PENDING", 0, None
    row.available_at = datetime.now(timezone.utc)
    row.lease_token, row.locked_until = None, None
    db.add(
        AdminAudit(
            actor_id=actor.user_id,
            action="NOTIFICATION_RETRY",
            target_id=str(row.order_id),
            changed_fields=["notification_retry", str(row.id)],
            note=payload.note,
        )
    )
    db.commit()
    return notification_read(row)
