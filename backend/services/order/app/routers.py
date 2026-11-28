import os
from uuid import UUID

from commerce_security import get_customer_id, require_internal_token
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.checkout import cancel_order, checkout
from app.clients import CommerceClient, get_commerce_client
from app.database import get_session
from app.models import Order, OrderItem
from app.payments import pay_order
from app.schemas import CheckoutRequest, OrderRead, PayRequest, PurchaseEligibilityRead


router = APIRouter()


@router.post("/orders/checkout", response_model=OrderRead, status_code=201)
def create_order(
    payload: CheckoutRequest,
    response: Response,
    idempotency_key: str = Header(alias="Idempotency-Key", min_length=1, max_length=128),
    customer_id: UUID = Depends(get_customer_id),
    session: Session = Depends(get_session),
    client: CommerceClient = Depends(get_commerce_client),
) -> OrderRead:
    if not idempotency_key.strip() or idempotency_key != idempotency_key.strip():
        raise HTTPException(status_code=422, detail="Idempotency-Key must not be blank or padded")
    if os.getenv("REQUIRE_SHIPPING_ADDRESS", "true").lower() == "true" and payload.shipping is None:
        raise HTTPException(422, "Vui lòng nhập đầy đủ thông tin nhận hàng.")
    order, created = checkout(session, client, customer_id, idempotency_key, payload.coupon_code,
        payload.shipping.model_dump() if payload.shipping else None)
    response.status_code = 201 if created else 200
    return order


@router.get("/orders", response_model=list[OrderRead])
def list_orders(
    customer_id: UUID = Depends(get_customer_id),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    session: Session = Depends(get_session),
) -> list[Order]:
    return list(session.scalars(
        select(Order).where(Order.customer_id == customer_id)
        .order_by(Order.created_at.desc(), Order.id).offset(offset).limit(limit)
    ))


@router.get("/orders/{order_id}", response_model=OrderRead)
def get_order(
    order_id: UUID,
    customer_id: UUID = Depends(get_customer_id),
    session: Session = Depends(get_session),
) -> Order:
    order = session.scalar(
        select(Order).where(Order.id == order_id, Order.customer_id == customer_id)
    )
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return order


@router.post("/orders/{order_id}/cancel", response_model=OrderRead)
def cancel(
    order_id: UUID,
    customer_id: UUID = Depends(get_customer_id),
    session: Session = Depends(get_session),
    client: CommerceClient = Depends(get_commerce_client),
) -> OrderRead:
    return cancel_order(session, client, customer_id, order_id)


@router.post("/orders/{order_id}/retry-checkout", response_model=OrderRead)
def retry_checkout(
    order_id: UUID,
    payload: CheckoutRequest,
    customer_id: UUID = Depends(get_customer_id),
    session: Session = Depends(get_session),
    client: CommerceClient = Depends(get_commerce_client),
) -> OrderRead:
    # Recover the owner's saved operation after a browser loses its session key.
    order = session.scalar(select(Order).where(Order.id == order_id, Order.customer_id == customer_id))
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    result, _ = checkout(session, client, customer_id, order.idempotency_key, order.coupon_code, order.shipping)
    return result


@router.post("/orders/{order_id}/pay", response_model=OrderRead)
def pay(
    order_id: UUID,
    payload: PayRequest,
    customer_id: UUID = Depends(get_customer_id),
    session: Session = Depends(get_session),
    client: CommerceClient = Depends(get_commerce_client),
) -> OrderRead:
    return pay_order(session, client, customer_id, order_id, payload.outcome)


@router.get(
    "/internal/orders/purchase-eligibility", response_model=PurchaseEligibilityRead,
    dependencies=[Depends(require_internal_token)], include_in_schema=False,
)
def purchase_eligibility(
    customer_id: UUID,
    product_id: int = Query(gt=0, le=2147483647),
    session: Session = Depends(get_session),
) -> dict:
    order_id = session.scalar(
        select(Order.id).join(OrderItem, OrderItem.order_id == Order.id)
        .where(Order.customer_id == customer_id, OrderItem.product_id == product_id,
               Order.status == "PAID", Order.payment_status == "SUCCEEDED", Order.payment_id.is_not(None))
        .order_by(Order.created_at.desc(), Order.id).limit(1)
    )
    return {"customer_id": customer_id, "product_id": product_id, "eligible": order_id is not None, "order_id": order_id}


@router.get("/health", response_model=None)
def health(session: Session = Depends(get_session)) -> dict[str, str] | Response:
    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        session.rollback()
        return Response(
            content='{"status":"unhealthy","database":"unavailable"}',
            status_code=503, media_type="application/json",
        )
    return {"status": "ok", "database": "ok"}
