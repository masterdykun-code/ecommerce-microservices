"""Customer return requests and audited admin handling; payment and order history stay intact."""

from datetime import datetime, timedelta, timezone
import os
from typing import Literal
from uuid import UUID
from commerce_security import get_customer_id, require_admin, Principal
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.clients import CommerceClient, DependencyError, get_commerce_client
from app.database import get_session
from app.models import Order, ReturnRequest, OrderEvent, AdminAudit
from app.notifications import enqueue
from app.schemas import OrderRead

router = APIRouter()


class ReturnCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: Literal["CANCEL", "RETURN"]
    reason: str = Field(min_length=10, max_length=500)


class ReturnAction(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal["approve", "reject", "received", "refund", "refresh"]
    expected_status: Literal[
        "REQUESTED",
        "APPROVED",
        "REJECTED",
        "RETURN_RECEIVED",
        "REFUND_PENDING",
        "REFUNDED",
        "REFUND_FAILED",
    ]
    note: str = Field(min_length=5, max_length=500)


def utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def present(row):
    return {
        key: getattr(row, key)
        for key in (
            "id",
            "order_id",
            "customer_id",
            "kind",
            "reason",
            "status",
            "amount",
            "admin_note",
            "refund_id",
            "stock_returned",
            "last_error",
            "created_at",
            "updated_at",
            "refunded_at",
        )
    }


@router.get("/orders/return-policy")
def return_policy():
    try:
        days = int(os.getenv("RETURN_WINDOW_DAYS", "7"))
    except ValueError:
        raise HTTPException(503, "Chưa đọc được chính sách trả hàng.")
    if not 1 <= days <= 30:
        raise HTTPException(503, "Chưa đọc được chính sách trả hàng.")
    return {"window_days": days, "full_order_refund": True}


@router.get("/orders/returns")
def own_returns(customer_id: UUID = Depends(get_customer_id), db: Session = Depends(get_session)):
    return [
        present(row)
        for row in db.scalars(
            select(ReturnRequest)
            .where(ReturnRequest.customer_id == customer_id)
            .order_by(ReturnRequest.created_at.desc())
            .limit(100)
        )
    ]


@router.post("/orders/{order_id}/returns", status_code=201)
def create_return(
    order_id: UUID,
    payload: ReturnCreate,
    key: UUID = Header(alias="Idempotency-Key"),
    customer_id: UUID = Depends(get_customer_id),
    db: Session = Depends(get_session),
):
    order = db.scalar(
        select(Order)
        .where(Order.id == order_id, Order.customer_id == customer_id)
        .with_for_update()
    )
    if not order:
        raise HTTPException(404, "Không tìm thấy đơn hàng.")
    old = db.scalar(select(ReturnRequest).where(ReturnRequest.order_id == order_id))
    if old:
        if old.kind != payload.kind or old.reason != payload.reason:
            raise HTTPException(409, "Đơn đã có yêu cầu với nội dung khác.")
        return present(old)
    if order.status != "PAID" or order.payment_status != "SUCCEEDED" or not order.payment_id:
        raise HTTPException(409, "Chỉ gửi yêu cầu cho đơn đã xác nhận thanh toán.")
    if order.payment_provider == "mock" and os.getenv("PAYMENT_PROVIDER", "mock") != "mock":
        raise HTTPException(409, "Đơn mock cũ không hỗ trợ hoàn tiền qua VNPAY.")
    if payload.kind == "CANCEL" and order.fulfillment_status not in ("UNFULFILLED", "PACKING"):
        raise HTTPException(409, "Đơn đã gửi hàng; hãy dùng yêu cầu trả hàng sau khi nhận.")
    if payload.kind == "RETURN":
        if order.fulfillment_status != "DELIVERED" or not order.delivered_at:
            raise HTTPException(409, "Chỉ yêu cầu trả hàng sau khi đơn đã giao.")
        days = return_policy()["window_days"]
        if utc(order.delivered_at) + timedelta(days=days) < datetime.now(timezone.utc):
            raise HTTPException(409, "Đã hết thời hạn gửi yêu cầu trả hàng.")
    claim = ReturnRequest(
        id=key,
        order_id=order.id,
        customer_id=customer_id,
        kind=payload.kind,
        reason=payload.reason,
        status="REQUESTED",
        amount=order.total_amount,
    )
    db.add(claim)
    db.add(
        OrderEvent(
            order_id=order.id,
            actor_id=customer_id,
            action="RETURN_REQUESTED",
            new_state=order.status,
            note=payload.reason[:300],
        )
    )
    enqueue(db, order, "RETURN_REQUESTED")
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Yêu cầu đã được ghi nhận; hãy tải lại đơn.")
    return present(claim)


@router.get("/orders/admin/returns", dependencies=[Depends(require_admin)])
def admin_returns(
    status: str | None = Query(None, max_length=20),
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_session),
):
    query = select(ReturnRequest).order_by(ReturnRequest.created_at.desc(), ReturnRequest.id)
    if status:
        query = query.where(ReturnRequest.status == status)
    rows = list(db.scalars(query.offset(offset).limit(limit)))
    return [
        {**present(row), "order": OrderRead.model_validate(db.get(Order, row.order_id))}
        for row in rows
    ]


def lock_return(db, order_id, claim_id):
    # Outbox inserts also lock their parent order through its foreign key.
    # Keep this order across every transaction, including continuations after HTTP calls.
    order = db.scalar(
        select(Order)
        .where(Order.id == order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    claim = db.scalar(
        select(ReturnRequest)
        .where(ReturnRequest.id == claim_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return order, claim


def continue_refund(db, client, order, claim, *, refresh=False):
    order_id, claim_id = order.id, claim.id
    if claim.status == "REFUNDED":
        return
    if not claim.stock_returned:
        client.return_stock(order)
        claim.stock_returned = True
        db.commit()  # Stock receipt is idempotent even if this commit response is lost.
    result = client.read_refund(order, claim) if refresh else client.create_refund(order, claim)
    order, claim = lock_return(db, order_id, claim_id)
    if claim.status == "REFUNDED":
        return
    claim.refund_id = result.id
    claim.status = "REFUND_PENDING"
    claim.last_error = result.last_error
    if result.status == "PENDING":
        db.commit()
        result = client.read_refund(order, claim)
        order, claim = lock_return(db, order_id, claim_id)
        if claim.status == "REFUNDED":
            return
        claim.last_error = result.last_error
    if result.status == "SUCCEEDED":
        claim.status, claim.last_error, claim.refunded_at = (
            "REFUNDED",
            None,
            datetime.now(timezone.utc),
        )
        enqueue(db, order, "REFUND_SUCCEEDED")
    elif result.status == "FAILED":
        claim.status, claim.last_error = "REFUND_FAILED", "REFUND_REJECTED"
    db.commit()


@router.post("/orders/admin/returns/{return_id}/action")
def handle_return(
    return_id: UUID,
    payload: ReturnAction,
    actor: Principal = Depends(require_admin),
    db: Session = Depends(get_session),
    client: CommerceClient = Depends(get_commerce_client),
):
    # Always lock the order first, matching fulfillment and checkout lock order.
    reference = db.get(ReturnRequest, return_id)
    if not reference:
        raise HTTPException(404, "Không tìm thấy yêu cầu.")
    order = db.scalar(
        select(Order)
        .where(Order.id == reference.order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    claim = db.scalar(
        select(ReturnRequest)
        .where(ReturnRequest.id == return_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if claim.status != payload.expected_status:
        raise HTTPException(409, "Yêu cầu đã thay đổi. Hãy tải lại.")
    if (
        order.status != "PAID"
        or order.payment_status != "SUCCEEDED"
        or claim.amount != order.total_amount
    ):
        raise HTTPException(409, "Thông tin thanh toán không khớp yêu cầu hoàn tiền.")
    if payload.action in ("approve", "reject"):
        if claim.status != "REQUESTED":
            raise HTTPException(409, "Yêu cầu đã được xử lý.")
        if (
            payload.action == "approve"
            and claim.kind == "CANCEL"
            and order.fulfillment_status not in ("UNFULFILLED", "PACKING")
        ):
            raise HTTPException(409, "Đơn đã gửi hàng; không thể duyệt hủy.")
        claim.status = "APPROVED" if payload.action == "approve" else "REJECTED"
        claim.reviewed_by = actor.user_id
        if claim.status == "APPROVED":
            enqueue(db, order, "RETURN_APPROVED")
    elif payload.action == "received":
        if claim.kind != "RETURN" or claim.status != "APPROVED":
            raise HTTPException(409, "Cần duyệt trả hàng trước khi xác nhận đã nhận lại.")
        claim.status = "RETURN_RECEIVED"
    else:
        if payload.action == "refresh" and (
            claim.status != "REFUND_PENDING" or not claim.refund_id
        ):
            raise HTTPException(409, "Chưa có lệnh hoàn tiền để kiểm tra.")
        ready = (
            claim.status in ("REFUND_PENDING", "REFUND_FAILED")
            or (claim.kind == "CANCEL" and claim.status == "APPROVED")
            or (claim.kind == "RETURN" and claim.status == "RETURN_RECEIVED")
        )
        if not ready:
            raise HTTPException(409, "Chưa đủ điều kiện hoàn tiền.")
        if claim.status == "REFUND_FAILED":
            raise HTTPException(
                409, "Cổng đã từ chối hoàn tiền; cần kiểm tra merchant, không tự gửi lặp."
            )
        claim.status = "REFUND_PENDING"
    claim.admin_note = payload.note
    db.add(
        AdminAudit(
            actor_id=actor.user_id,
            action="RETURN_" + payload.action.upper(),
            target_id=str(claim.id),
            changed_fields=["status"],
            note=payload.note[:300],
        )
    )
    db.add(
        OrderEvent(
            order_id=order.id,
            actor_id=actor.user_id,
            action="RETURN_" + payload.action.upper(),
            new_state=order.status,
            note=payload.note[:300],
        )
    )
    db.commit()
    if payload.action in ("refund", "refresh"):
        try:
            continue_refund(db, client, order, claim, refresh=payload.action == "refresh")
        except DependencyError:
            db.rollback()
            order, claim = lock_return(db, order.id, return_id)
            if claim.status != "REFUNDED":
                claim.status, claim.last_error = "REFUND_PENDING", "REFUND_SERVICE_UNAVAILABLE"
            db.commit()
    return {**present(claim), "order": OrderRead.model_validate(order)}
