import re
from datetime import datetime, timezone
from uuid import UUID

from commerce_security import Principal, require_admin
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.orm import Session

from app.checkout import _dependency_failure, _locked_order, _stock_items, cancel_order
from app.clients import DependencyError
from app.coupons import settle_coupon
from app.database import get_session
from app.models import Order, OrderEvent
from app.schemas import FulfillmentRequest, OrderEventRead, OrderRead
from app.notifications import enqueue

router = APIRouter()


def is_expired(order, now=None):
    value = order.checkout_expires_at
    if value is None:
        return False
    value = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value
    return value <= (now or datetime.now(timezone.utc))


def reconcile_order(session, client, order_id, customer_id):
    """Resume only an already persisted intent; a timeout never proves failure."""
    order = _locked_order(session, order_id, customer_id)
    if order.status == "PAID" and order.cart_cleanup_status == "PENDING":
        from app.cart_sync import synchronize_paid_cart

        return synchronize_paid_cart(session, client, customer_id, order_id)
    if order.status == "CHECKOUT_PENDING":
        try:
            client.reserve(order.id, _stock_items(order))
        except DependencyError as error:
            if error.rejected:
                order.status = "CHECKOUT_FAILED"
                order.cart_cleanup_status = "NOT_REQUIRED"
                settle_coupon(session, order, "RELEASED")
            _dependency_failure(session, order, error)
        order.status, order.last_error = "PENDING_PAYMENT", None
        enqueue(session, order, "ORDER_PLACED")
        session.commit()
        order = _locked_order(session, order_id, customer_id)
    if order.status == "PENDING_PAYMENT" and is_expired(order):
        order.cancellation_reason = "EXPIRED"
        session.flush()
        return cancel_order(session, client, customer_id, order_id)
    if order.status == "CANCEL_PENDING":
        return cancel_order(session, client, customer_id, order_id)
    if order.status in ("PAYMENT_PENDING", "PAYMENT_CONFIRMING", "PAYMENT_RELEASING"):
        from app.payments import pay_order

        if order.payment_outcome is None:
            from app.payments import sync_vnpay_order

            return sync_vnpay_order(session, client, customer_id, order_id)
        return pay_order(session, client, customer_id, order_id, order.payment_outcome)
    return OrderRead.model_validate(order)


@router.get(
    "/orders/admin/list", response_model=list[OrderRead], dependencies=[Depends(require_admin)]
)
def admin_orders(
    status: str | None = Query(default=None, max_length=30),
    fulfillment: str | None = Query(default=None, max_length=20),
    search: str | None = Query(default=None, max_length=120),
    customer_id: UUID | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    session: Session = Depends(get_session),
):
    statement = select(Order)
    if customer_id is not None:
        statement = statement.where(Order.customer_id == customer_id)
    if status:
        statement = statement.where(Order.status == status)
    if fulfillment:
        statement = statement.where(Order.fulfillment_status == fulfillment)
    if search and search.strip():
        term = search.strip().lstrip("#")
        predicates = [
            Order.shipping["full_name"].as_string().ilike(f"%{term}%"),
            Order.shipping["phone"].as_string().ilike(f"%{term}%"),
        ]
        try:
            parsed = UUID(term)
            predicates.extend([Order.id == parsed, Order.customer_id == parsed])
        except ValueError:
            compact = term.replace("-", "")
            if re.fullmatch(r"[0-9a-fA-F]{4,32}", compact):
                predicates.append(
                    func.replace(cast(Order.id, String), "-", "").ilike(compact + "%")
                )
        statement = statement.where(or_(*predicates))
    return list(
        session.scalars(
            statement.order_by(Order.created_at.desc(), Order.id).offset(offset).limit(limit)
        )
    )


@router.patch("/orders/admin/{order_id}/fulfillment", response_model=OrderRead)
def fulfill(
    order_id: UUID,
    payload: FulfillmentRequest,
    actor: Principal = Depends(require_admin),
    session: Session = Depends(get_session),
):
    order = session.scalar(
        select(Order)
        .where(Order.id == order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if order is None:
        raise HTTPException(404, "Order not found")
    if order.status != "PAID" or order.payment_status != "SUCCEEDED" or order.payment_id is None:
        raise HTTPException(
            409, "Chỉ xử lý giao hàng sau khi đơn đã xác nhận thanh toán thành công."
        )
    from app.models import ReturnRequest

    active_return = session.scalar(
        select(ReturnRequest.id).where(
            ReturnRequest.order_id == order.id, ReturnRequest.status != "REJECTED"
        )
    )
    if active_return:
        raise HTTPException(409, "Đơn đang có yêu cầu hủy/trả hàng; cần xử lý yêu cầu trước.")
    if order.fulfillment_status == payload.status:
        if payload.status == "SHIPPED" and (
            payload.tracking_number != order.tracking_number or payload.courier != order.courier
        ):
            raise HTTPException(409, "Thông tin vận đơn khác với lần cập nhật trước.")
        return order
    if order.fulfillment_status != payload.expected_status:
        raise HTTPException(409, "Trạng thái đơn đã thay đổi. Vui lòng tải lại.")
    next_state = {"UNFULFILLED": "PACKING", "PACKING": "SHIPPED", "SHIPPED": "DELIVERED"}
    if next_state.get(order.fulfillment_status) != payload.status:
        raise HTTPException(409, "Không thể bỏ qua hoặc đảo ngược bước giao hàng.")
    if not order.shipping:
        raise HTTPException(
            409, "Đơn cũ chưa có thông tin nhận hàng; cần liên hệ khách trước khi giao."
        )
    if payload.status == "SHIPPED":
        if not payload.tracking_number or not payload.courier:
            raise HTTPException(422, "Vui lòng nhập đơn vị vận chuyển và mã vận đơn.")
        order.tracking_number, order.courier = payload.tracking_number, payload.courier
    session.add(
        OrderEvent(
            order_id=order.id,
            actor_id=actor.user_id,
            action="FULFILLMENT_CHANGED",
            previous_state=order.fulfillment_status,
            new_state=payload.status,
            note=payload.note,
        )
    )
    order.fulfillment_status = payload.status
    if payload.status == "DELIVERED":
        order.delivered_at = datetime.now(timezone.utc)
    if payload.status in ("SHIPPED", "DELIVERED"):
        enqueue(session, order, "ORDER_" + payload.status)
    session.commit()
    session.refresh(order)
    return order


@router.get(
    "/orders/admin/{order_id}/history",
    response_model=list[OrderEventRead],
    dependencies=[Depends(require_admin)],
)
def admin_history(order_id: UUID, session: Session = Depends(get_session)):
    if session.get(Order, order_id) is None:
        raise HTTPException(404, "Order not found")
    return list(
        session.scalars(
            select(OrderEvent)
            .where(OrderEvent.order_id == order_id)
            .order_by(OrderEvent.created_at, OrderEvent.id)
        )
    )
