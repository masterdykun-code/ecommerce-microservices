from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.checkout import _dependency_failure, _locked_order, _stock_items
from app.clients import CommerceClient, DependencyError
from app.schemas import OrderRead
from app.coupons import settle_coupon
from app.models import OrderEvent
from app.cart_sync import synchronize_paid_cart
from app.notifications import enqueue


def pay_order(
    session: Session, client: CommerceClient, customer_id: UUID, order_id: UUID, outcome: str
) -> OrderRead:
    order = _locked_order(session, order_id, customer_id)
    if order.payment_outcome is not None and order.payment_outcome != outcome:
        raise HTTPException(
            status_code=409, detail="This order already has a different payment outcome"
        )
    if order.status == "PAID":
        return synchronize_paid_cart(session, client, customer_id, order_id)
    if order.status == "PAYMENT_FAILED":
        return OrderRead.model_validate(order)
    if order.status not in (
        "PENDING_PAYMENT",
        "PAYMENT_PENDING",
        "PAYMENT_CONFIRMING",
        "PAYMENT_RELEASING",
    ):
        raise HTTPException(status_code=409, detail="Order cannot be paid in its current state")
    if order.status == "PENDING_PAYMENT":
        from app.operations import is_expired
        from app.checkout import cancel_order

        if is_expired(order):
            order.cancellation_reason = "EXPIRED"
            session.flush()
            cancel_order(session, client, customer_id, order_id)
            raise HTTPException(409, "Đơn đã hết thời gian thanh toán. Hãy tạo đơn mới.")
        # Persist the outcome BEFORE calling Payment. A timeout must never allow
        # the next request to choose a different result or create another payment.
        order.payment_outcome = outcome
        order.status = "PAYMENT_PENDING"
        session.commit()

    order = _locked_order(session, order_id, customer_id)
    if order.status == "PAYMENT_PENDING":
        try:
            payment = client.create_payment(
                order.id,
                order.customer_id,
                order.total_amount,
                order.currency,
                order.payment_outcome,
            )
        except DependencyError as error:
            _dependency_failure(session, order, error)
        order.payment_id = payment.id
        order.payment_status = payment.status
        order.last_error = None
        order.status = (
            "PAYMENT_CONFIRMING" if payment.status == "SUCCEEDED" else "PAYMENT_RELEASING"
        )
        # Save the financial result before the inventory side effect. If this
        # transaction fails, Payment's idempotency key recovers the same result.
        session.commit()

    return settle_payment(session, client, customer_id, order_id)


def settle_payment(session, client, customer_id, order_id):
    order = _locked_order(session, order_id, customer_id)
    if order.status == "PAID":
        return synchronize_paid_cart(session, client, customer_id, order_id)
    if order.status == "PAYMENT_FAILED":
        return OrderRead.model_validate(order)
    try:
        if order.status == "PAYMENT_CONFIRMING":
            client.commit_stock(order.id, _stock_items(order))
            order.status = "PAID"
            if order.paid_at is None:
                order.paid_at = datetime.now(timezone.utc)
                order.paid_at_estimated = order.payment_outcome is None
            settle_coupon(session, order, "CONSUMED")
        elif order.status == "PAYMENT_RELEASING":
            client.release(order.id, _stock_items(order))
            order.status = "PAYMENT_FAILED"
            order.cart_cleanup_status = "NOT_REQUIRED"
            settle_coupon(session, order, "RELEASED")
        else:
            raise HTTPException(
                status_code=409, detail="Payment state changed; retry the same operation"
            )
    except DependencyError as error:
        _dependency_failure(session, order, error)
    enqueue(session, order, "PAYMENT_SUCCEEDED" if order.status == "PAID" else "PAYMENT_FAILED")
    session.add(
        OrderEvent(
            order_id=order.id,
            actor_id=customer_id,
            action="PAYMENT_SETTLED",
            new_state=order.status,
        )
    )
    order.last_error = None
    session.commit()
    session.refresh(order)
    if order.status == "PAID":
        return synchronize_paid_cart(session, client, customer_id, order_id)
    return OrderRead.model_validate(order)


def start_vnpay_payment(session, client, customer_id, order_id, client_ip):
    from app.operations import is_expired
    from app.checkout import cancel_order

    order = _locked_order(session, order_id, customer_id)
    if order.payment_outcome is not None:
        raise HTTPException(409, "Đơn này đã dùng phương thức thanh toán thử nghiệm cũ.")
    if order.status not in ("PENDING_PAYMENT", "PAYMENT_PENDING"):
        raise HTTPException(409, "Đơn không thể tạo phiên thanh toán ở trạng thái hiện tại.")
    if order.status == "PENDING_PAYMENT":
        if is_expired(order):
            order.cancellation_reason = "EXPIRED"
            session.flush()
            cancel_order(session, client, customer_id, order_id)
            raise HTTPException(409, "Đơn đã hết thời gian thanh toán.")
        try:
            client.require_vnpay_configuration()
        except DependencyError as error:
            _dependency_failure(session, order, error)
        if order.checkout_expires_at is None:
            from datetime import timedelta

            order.checkout_expires_at = datetime.now(timezone.utc) + timedelta(minutes=15)
        order.status = "PAYMENT_PENDING"
        session.commit()
    order = _locked_order(session, order_id, customer_id)
    try:
        result = client.vnpay_session(order, client_ip=client_ip, create=True)
    except DependencyError as error:
        _dependency_failure(session, order, error)
    # Persist the binding before returning a signed URL to the customer.
    order.payment_id, order.last_error = result.id, None
    session.commit()
    return result


def sync_vnpay_order(session, client, customer_id, order_id):
    order = _locked_order(session, order_id, customer_id)
    if order.payment_outcome is not None:
        raise HTTPException(409, "Đơn này không dùng VNPAY.")
    if order.status in ("PAID", "PAYMENT_FAILED", "PAYMENT_CONFIRMING", "PAYMENT_RELEASING"):
        return settle_payment(session, client, customer_id, order_id)
    if order.status != "PAYMENT_PENDING":
        return OrderRead.model_validate(order)
    try:
        result = client.vnpay_session(order)
    except DependencyError as error:
        _dependency_failure(session, order, error)
    if order.payment_id is not None and order.payment_id != result.id:
        raise HTTPException(502, "Payment session ID does not match the saved order")
    order.payment_id, order.last_error = result.id, None
    if result.status == "PENDING":
        session.commit()
        return OrderRead.model_validate(order)
    order.payment_status = result.status
    if result.status == "SUCCEEDED":
        order.paid_at, order.paid_at_estimated = result.paid_at, result.paid_at_estimated
    order.status = "PAYMENT_CONFIRMING" if result.status == "SUCCEEDED" else "PAYMENT_RELEASING"
    session.commit()
    return settle_payment(session, client, customer_id, order_id)
