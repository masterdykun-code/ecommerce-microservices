"""Customer return requests and audited admin handling; payment and order history stay intact."""

from datetime import datetime, timedelta, timezone
import os
from typing import Literal
from uuid import UUID
from commerce_security import get_customer_id, get_principal, require_admin, Principal
from commerce_security.photos import PhotoForm, photo_response, prepare_photos
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.clients import CommerceClient, DependencyError, get_commerce_client
from app.database import get_session
from app.models import Order, ReturnPhoto, ReturnRequest, OrderEvent, AdminAudit
from app.notifications import enqueue
from app.schemas import OrderRead

router = APIRouter()


class ReturnCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: Literal["CANCEL", "RETURN"]
    reason: str = Field(min_length=10, max_length=500)


class RestockLine(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: int = Field(gt=0, strict=True)
    quantity: int = Field(gt=0, strict=True)


class ReturnAction(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal["approve", "reject", "received", "refund", "restock"]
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
    confirmed: bool = Field(default=False, strict=True)
    refund_reference: str | None = Field(default=None, min_length=1, max_length=120)
    restock_items: list[RestockLine] | None = Field(default=None, max_length=1000)


def utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def present(row):
    result = {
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
            "refund_method",
            "refund_confirmed_by",
            "refund_reference",
            "restock_items",
        )
    }
    result["image_ids"] = [photo.id for photo in row.photos]
    if row.stock_returned:
        result["restock_status"] = "APPLIED"
    elif row.restock_items == []:
        result["restock_status"] = "SKIPPED"
    elif row.restock_items is not None:
        result["restock_status"] = "PENDING"
    else:
        result["restock_status"] = "NOT_DECIDED"
    return result


@router.get("/orders/return-policy")
def return_policy():
    try:
        days = int(os.getenv("RETURN_WINDOW_DAYS", "7"))
    except ValueError:
        raise HTTPException(503, "Chưa đọc được chính sách trả hàng.")
    if not 1 <= days <= 30:
        raise HTTPException(503, "Chưa đọc được chính sách trả hàng.")
    return {"window_days": days, "full_order_refund": True, "refund_processing": "manual"}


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


@router.get("/orders/returns/{return_id}/images/{image_id}", response_class=Response)
def return_image(
    return_id: UUID,
    image_id: UUID,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_session),
):
    query = (
        select(ReturnPhoto.data)
        .join(ReturnRequest, ReturnRequest.id == ReturnPhoto.return_id)
        .where(ReturnPhoto.return_id == return_id, ReturnPhoto.id == image_id)
    )
    if principal.role != "admin":
        query = query.where(ReturnRequest.customer_id == principal.user_id)
    return photo_response(db.scalar(query))


@router.post("/orders/{order_id}/returns/with-images", status_code=201)
def return_with_images(
    order_id: UUID,
    key: UUID = Header(alias="Idempotency-Key"),
    customer_id: UUID = Depends(get_customer_id),
    form: PhotoForm = Depends(),
    db: Session = Depends(get_session),
):
    payload = form.parse(ReturnCreate)
    if payload.kind != "RETURN":
        raise HTTPException(422, "Chỉ yêu cầu trả hàng mới có ảnh minh chứng.")
    return _create_return(order_id, payload, key, customer_id, db, prepare_photos(form.images))


@router.post("/orders/{order_id}/returns", status_code=201)
def create_return(
    order_id: UUID,
    payload: ReturnCreate,
    key: UUID = Header(alias="Idempotency-Key"),
    customer_id: UUID = Depends(get_customer_id),
    db: Session = Depends(get_session),
):
    return _create_return(order_id, payload, key, customer_id, db, [])


def _create_return(order_id, payload, key, customer_id, db, photos):
    order = db.scalar(
        select(Order)
        .where(Order.id == order_id, Order.customer_id == customer_id)
        .with_for_update()
    )
    if not order:
        raise HTTPException(404, "Không tìm thấy đơn hàng.")
    old = db.scalar(select(ReturnRequest).where(ReturnRequest.order_id == order_id))
    if old:
        if (
            old.kind != payload.kind
            or old.reason != payload.reason
            or [photo.source_hash for photo in old.photos] != [digest for digest, _ in photos]
        ):
            raise HTTPException(409, "Đơn đã có yêu cầu với nội dung khác.")
        return present(old)
    if order.status != "PAID" or order.payment_status != "SUCCEEDED" or not order.payment_id:
        raise HTTPException(409, "Chỉ gửi yêu cầu cho đơn đã xác nhận thanh toán.")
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
        photos=[
            ReturnPhoto(position=index, source_hash=digest, data=data)
            for index, (digest, data) in enumerate(photos)
        ],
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


def restock_return(db, client, order, claim, selected_lines):
    if claim.kind == "CANCEL" and order.fulfillment_status not in ("UNFULFILLED", "PACKING"):
        raise HTTPException(409, "Chỉ nhập lại theo luồng hủy khi hàng chưa được gửi.")
    allowed = ("REFUND_PENDING", "REFUND_FAILED", "REFUNDED")
    ready = "APPROVED" if claim.kind == "CANCEL" else "RETURN_RECEIVED"
    if claim.status not in (*allowed, ready):
        raise HTTPException(409, "Cần duyệt hủy hoặc xác nhận đã nhận lại hàng trước.")
    if claim.stock_returned or claim.restock_items == []:
        raise HTTPException(409, "Đã ghi nhận cách xử lý kho. Hãy tải lại.")

    ordered = {}
    for line in order.items:
        ordered[line.product_id] = ordered.get(line.product_id, 0) + line.quantity
    if selected_lines is not None:
        selected = {line.product_id: line.quantity for line in selected_lines}
        if len(selected) != len(selected_lines) or any(
            qty > ordered.get(pid, 0) for pid, qty in selected.items()
        ):
            raise HTTPException(422, "Số lượng nhập lại phải nằm trong số lượng đã đặt.")
        decision = [{"product_id": pid, "quantity": qty} for pid, qty in sorted(selected.items())]
        if claim.restock_items is not None and decision != claim.restock_items:
            raise HTTPException(409, "Hãy thử lại đúng số lượng đã ghi nhận lần trước.")
        if claim.kind == "CANCEL" and decision:
            raise HTTPException(422, "Đơn hủy áp dụng toàn bộ số lượng chưa gửi.")
    elif claim.restock_items is not None:
        decision = claim.restock_items
    elif claim.kind == "CANCEL" and ordered:
        decision = [{"product_id": pid, "quantity": qty} for pid, qty in sorted(ordered.items())]
    else:
        raise HTTPException(422, "Hãy ghi số lượng còn bán được hoặc chọn không nhập lại.")

    claim.restock_items = decision
    if not decision:
        claim.last_error = None
        return order, claim, "RETURN_RESTOCK_SKIPPED"

    # Persist the decision so a crash or lost response cannot switch quantities on retry.
    order_id, claim_id = order.id, claim.id
    db.commit()
    order, claim = lock_return(db, order_id, claim_id)
    if not claim.stock_returned:
        try:
            client.return_stock(order, decision)
        except DependencyError:
            claim.last_error = "RETURN_STOCK_UNAVAILABLE"
            return order, claim, "RETURN_RESTOCK_PENDING"
        claim.stock_returned = True
        claim.last_error = None
        return order, claim, "RETURN_RESTOCKED"
    return order, claim, None


@router.post("/orders/admin/returns/{return_id}/action")
def handle_return(
    return_id: UUID,
    payload: ReturnAction,
    actor: Principal = Depends(require_admin),
    db: Session = Depends(get_session),
    client: CommerceClient = Depends(get_commerce_client),
):
    reference = db.get(ReturnRequest, return_id)
    if not reference:
        raise HTTPException(404, "Không tìm thấy yêu cầu.")
    order, claim = lock_return(db, reference.order_id, return_id)
    if claim.status != payload.expected_status:
        raise HTTPException(409, "Yêu cầu đã thay đổi. Hãy tải lại.")
    if (
        order.status != "PAID"
        or order.payment_status != "SUCCEEDED"
        or claim.amount != order.total_amount
    ):
        raise HTTPException(409, "Thông tin thanh toán không khớp yêu cầu hoàn tiền.")
    audit_action = "RETURN_" + payload.action.upper()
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
    elif payload.action == "restock":
        order, claim, audit_action = restock_return(db, client, order, claim, payload.restock_items)
        if audit_action is None:
            return {**present(claim), "order": OrderRead.model_validate(order)}
    else:
        ready = (
            claim.status in ("REFUND_PENDING", "REFUND_FAILED")
            or (claim.kind == "CANCEL" and claim.status == "APPROVED")
            or (claim.kind == "RETURN" and claim.status == "RETURN_RECEIVED")
        )
        if not ready:
            raise HTTPException(409, "Chưa đủ điều kiện ghi nhận hoàn tiền.")
        if not payload.confirmed:
            raise HTTPException(422, "Cần xác nhận cửa hàng đã xử lý hoàn tiền bên ngoài hệ thống.")
        claim.status = "REFUNDED"
        claim.refund_method = "MANUAL"
        claim.refund_confirmed_by = actor.user_id
        claim.refunded_at = datetime.now(timezone.utc)
        claim.refund_reference = payload.refund_reference
        if claim.last_error != "RETURN_STOCK_UNAVAILABLE":
            claim.last_error = None
        enqueue(db, order, "REFUND_SUCCEEDED")
        audit_action = "RETURN_MANUAL_REFUND"
    claim.admin_note = payload.note
    db.add(
        AdminAudit(
            actor_id=actor.user_id,
            action=audit_action,
            target_id=str(claim.id),
            changed_fields=(
                ["restock_items", "stock_returned"] if payload.action == "restock" else ["status"]
            ),
            note=payload.note[:300],
        )
    )
    db.add(
        OrderEvent(
            order_id=order.id,
            actor_id=actor.user_id,
            action=audit_action,
            new_state=order.status,
            note=payload.note[:300],
        )
    )
    db.commit()
    return {**present(claim), "order": OrderRead.model_validate(order)}
