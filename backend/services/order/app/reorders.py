"""A failed purchase is retried as a new order, preserving its old financial history."""

from uuid import UUID, uuid4
from fastapi import APIRouter, Depends, Header, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session
from commerce_security import get_customer_id
from app.database import get_session
from app.clients import CommerceClient, get_commerce_client
from app.models import Order
from app.schemas import CheckoutRequest, CheckoutCartLine, OrderRead
from app.checkout import checkout, _locked_order

router = APIRouter()


@router.post("/orders/{order_id}/reorder", response_model=OrderRead)
def reorder(
    order_id: UUID,
    payload: CheckoutRequest,
    response: Response,
    key: UUID = Header(alias="Idempotency-Key"),
    customer_id: UUID = Depends(get_customer_id),
    db: Session = Depends(get_session),
    client: CommerceClient = Depends(get_commerce_client),
):
    previous = db.scalar(
        select(Order).where(Order.customer_id == customer_id, Order.idempotency_key == str(key))
    )
    if previous:
        if previous.replaces_order_id != order_id:
            raise HTTPException(409, "Mã yêu cầu đã gắn với đơn khác.")
        if previous.coupon_code != payload.coupon_code or previous.shipping != (
            payload.shipping.model_dump() if payload.shipping else db.get(Order, order_id).shipping
        ):
            raise HTTPException(409, "Nội dung đặt lại khác yêu cầu trước.")
        return OrderRead.model_validate(previous)
    old = _locked_order(db, order_id, customer_id)
    if old.status != "PAYMENT_FAILED":
        raise HTTPException(409, "Chỉ đặt lại từ đơn đã xác nhận thanh toán thất bại.")
    lines = [
        CheckoutCartLine(
            product_id=i.product_id,
            quantity=i.quantity,
            generation=i.cart_generation or uuid4(),
            added_through=i.cart_added_through or i.quantity,
        )
        for i in old.items
    ]
    shipping = payload.shipping.model_dump() if payload.shipping else old.shipping
    result, created = checkout(
        db,
        client,
        customer_id,
        str(key),
        payload.coupon_code,
        shipping,
        cart_lines=lines,
        replaces_order_id=old.id,
    )
    response.status_code = 201 if created else 200
    return result
