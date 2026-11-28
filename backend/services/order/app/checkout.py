import os
from commerce_security.phone_numbers import normalize_phone
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.clients import CommerceClient, DependencyError
from app.models import Order, OrderItem, OrderEvent
from app.coupons import reserve_coupon, settle_coupon
from app.schemas import OrderRead
from app.notifications import enqueue


def _locked_order(session: Session, order_id: UUID, customer_id: UUID) -> Order:
    order = session.scalar(
        select(Order)
        .where(Order.id == order_id, Order.customer_id == customer_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return order


def _stock_items(order: Order) -> list[dict]:
    return [{"product_id": item.product_id, "quantity": item.quantity} for item in order.items]


def _dependency_failure(session: Session, order: Order, error: DependencyError) -> None:
    order.last_error = str(error)[:500]
    order.updated_at = datetime.now(timezone.utc)
    session.commit()
    raise HTTPException(
        status_code=error.status_code,
        detail={"message": str(error), "order_id": str(order.id), "order_status": order.status},
    )


def checkout(
    session: Session,
    client: CommerceClient,
    customer_id: UUID,
    key: str,
    coupon_code: str | None = None,
    shipping: dict | None = None,
    *,
    cart_lines=None,
    replaces_order_id=None,
) -> tuple[OrderRead, bool]:
    order = session.scalar(
        select(Order).where(Order.customer_id == customer_id, Order.idempotency_key == key)
    )
    created = False
    if order is None:
        try:
            if (
                shipping is not None
                and os.getenv("REQUIRE_ACCOUNT_PHONE", "true").lower() == "true"
            ):
                client.check_account_phone(customer_id, shipping["phone"])
            if cart_lines is None:
                cart = client.get_cart(customer_id)
            else:
                from types import SimpleNamespace

                cart = SimpleNamespace(items=cart_lines)
            if not cart.items:
                raise HTTPException(status_code=409, detail="Cart is empty")
            items = []
            for line in cart.items:
                product = client.get_product(line.product_id)
                if line.quantity > product.stock:
                    raise HTTPException(
                        status_code=409, detail=f"Insufficient stock for product {line.product_id}"
                    )
                items.append(
                    OrderItem(
                        product_id=product.id,
                        product_name=product.name,
                        quantity=line.quantity,
                        unit_price=product.price,
                        cart_generation=line.generation,
                        cart_added_through=line.added_through,
                    )
                )
        except (DependencyError, HTTPException) as error:
            # A simultaneous request with the same key may have created and
            # reserved the order while we read the cart or checked stock. Re-read
            # after rollback so that a successful checkout is replayed even if
            # that reservation exhausted the stock seen by this request.
            session.rollback()
            concurrent = session.scalar(
                select(Order).where(Order.customer_id == customer_id, Order.idempotency_key == key)
            )
            if concurrent is not None:
                return checkout(
                    session,
                    client,
                    customer_id,
                    key,
                    coupon_code,
                    shipping,
                    cart_lines=cart_lines,
                    replaces_order_id=replaces_order_id,
                )
            if isinstance(error, DependencyError):
                raise HTTPException(status_code=error.status_code, detail=str(error)) from error
            raise

        order = Order(
            customer_id=customer_id,
            idempotency_key=key,
            status="CHECKOUT_PENDING",
            shipping=shipping,
            total_amount=sum((item.unit_price * item.quantity for item in items), Decimal("0.00")),
            subtotal_amount=sum(
                (item.unit_price * item.quantity for item in items), Decimal("0.00")
            ),
            discount_amount=Decimal("0.00"),
            shipping_fee=Decimal("0.00"),
            payment_provider=os.getenv("PAYMENT_PROVIDER", "mock"),
            replaces_order_id=replaces_order_id,
            items=items,
        )
        session.add(order)
        try:
            # Claim the unique checkout key before a coupon use; both commit together.
            session.flush()
            reserve_coupon(session, order, coupon_code)
            from app.shipping import apply_shipping

            apply_shipping(order)
            session.add(
                OrderEvent(
                    order_id=order.id,
                    actor_id=customer_id,
                    action="CHECKOUT_CREATED",
                    new_state="CHECKOUT_PENDING",
                )
            )
            session.commit()
            created = True
        except HTTPException:
            session.rollback()
            raise
        except IntegrityError:
            session.rollback()
            order = session.scalar(
                select(Order).where(Order.customer_id == customer_id, Order.idempotency_key == key)
            )
            if order is None:
                raise HTTPException(status_code=409, detail="Checkout conflict; retry the same key")

    # Serialize retries and state changes for this order in PostgreSQL. External
    # calls have a bounded timeout; no lock is held on another service's database.
    order = _locked_order(session, order.id, customer_id)

    def comparable_address(value):
        if value is None:
            return None
        result = dict(value)
        try:
            result["phone"] = normalize_phone(result.get("phone"))
        except ValueError:
            pass
        return result

    if order.replaces_order_id != replaces_order_id:
        raise HTTPException(409, "Mã yêu cầu đã gắn với một lần đặt hàng khác.")
    if comparable_address(order.shipping) != comparable_address(shipping):
        raise HTTPException(409, "Idempotency-Key đã gắn với thông tin nhận hàng khác.")
    if order.coupon_code != coupon_code:
        raise HTTPException(
            409,
            {
                "message": "Idempotency-Key đã gắn với mã giảm giá khác; hãy tiếp tục đúng lần đặt trước.",
                "order_id": str(order.id),
                "order_status": order.status,
            },
        )
    if order.status == "PENDING_PAYMENT":
        return OrderRead.model_validate(order), False
    if order.status != "CHECKOUT_PENDING":
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Checkout cannot continue in this state",
                "order_id": str(order.id),
                "order_status": order.status,
            },
        )
    try:
        client.reserve(order.id, _stock_items(order))
    except DependencyError as error:
        if error.rejected:
            order.status = "CHECKOUT_FAILED"
            order.cart_cleanup_status = "NOT_REQUIRED"
            settle_coupon(session, order, "RELEASED")
        # A timeout or invalid 200 payload leaves the outcome uncertain. The same
        # key retries this exact order and its reservation instead of reserving twice.
        _dependency_failure(session, order, error)

    order.status = "PENDING_PAYMENT"
    order.last_error = None
    enqueue(session, order, "ORDER_PLACED")
    session.commit()
    session.refresh(order)
    return OrderRead.model_validate(order), created


def cancel_order(
    session: Session, client: CommerceClient, customer_id: UUID, order_id: UUID
) -> OrderRead:
    order = _locked_order(session, order_id, customer_id)
    if order.status == "CANCELLED":
        return OrderRead.model_validate(order)
    if order.status not in ("PENDING_PAYMENT", "CANCEL_PENDING"):
        raise HTTPException(
            status_code=409,
            detail="Only an unpaid order with confirmed stock can be cancelled; "
            "retry checkout with the original key if stock is still uncertain",
        )
    if order.status == "PENDING_PAYMENT":
        order.status = "CANCEL_PENDING"
        session.commit()

    # CANCEL_PENDING survives a process crash or a lost release response.
    order = _locked_order(session, order_id, customer_id)
    if order.status == "CANCELLED":
        return OrderRead.model_validate(order)
    try:
        client.release(order.id, _stock_items(order))
    except DependencyError as error:
        _dependency_failure(session, order, error)

    session.add(
        OrderEvent(
            order_id=order.id,
            actor_id=customer_id,
            action="ORDER_CANCELLED",
            previous_state=order.status,
            new_state="CANCELLED",
            note=order.cancellation_reason,
        )
    )
    order.status = "CANCELLED"
    order.cart_cleanup_status = "NOT_REQUIRED"
    settle_coupon(session, order, "RELEASED")
    order.last_error = None
    enqueue(session, order, "ORDER_CANCELLED")
    session.commit()
    session.refresh(order)
    return OrderRead.model_validate(order)
