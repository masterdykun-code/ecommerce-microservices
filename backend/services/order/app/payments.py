from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.checkout import _dependency_failure, _locked_order, _stock_items
from app.clients import CommerceClient, DependencyError
from app.schemas import OrderRead
from app.coupons import settle_coupon


def pay_order(
    session: Session, client: CommerceClient, customer_id: UUID, order_id: UUID, outcome: str
) -> OrderRead:
    order = _locked_order(session, order_id, customer_id)
    if order.payment_outcome is not None and order.payment_outcome != outcome:
        raise HTTPException(status_code=409, detail="This order already has a different payment outcome")
    if order.status in ("PAID", "PAYMENT_FAILED"):
        return OrderRead.model_validate(order)
    if order.status not in (
        "PENDING_PAYMENT", "PAYMENT_PENDING", "PAYMENT_CONFIRMING", "PAYMENT_RELEASING"
    ):
        raise HTTPException(status_code=409, detail="Order cannot be paid in its current state")
    if order.status == "PENDING_PAYMENT":
        # Persist the outcome BEFORE calling Payment. A timeout must never allow
        # the next request to choose a different result or create another payment.
        order.payment_outcome = outcome
        order.status = "PAYMENT_PENDING"
        session.commit()

    order = _locked_order(session, order_id, customer_id)
    if order.status == "PAYMENT_PENDING":
        try:
            payment = client.create_payment(
                order.id, order.customer_id, order.total_amount, order.currency, order.payment_outcome
            )
        except DependencyError as error:
            _dependency_failure(session, order, error)
        order.payment_id = payment.id
        order.payment_status = payment.status
        order.last_error = None
        order.status = "PAYMENT_CONFIRMING" if payment.status == "SUCCEEDED" else "PAYMENT_RELEASING"
        # Save the financial result before the inventory side effect. If this
        # transaction fails, Payment's idempotency key recovers the same result.
        session.commit()

    order = _locked_order(session, order_id, customer_id)
    if order.status in ("PAID", "PAYMENT_FAILED"):
        return OrderRead.model_validate(order)
    try:
        if order.status == "PAYMENT_CONFIRMING":
            client.commit_stock(order.id, _stock_items(order))
            order.status = "PAID"
            order.paid_at = datetime.now(timezone.utc)
            order.paid_at_estimated = False
            settle_coupon(session, order, "CONSUMED")
        elif order.status == "PAYMENT_RELEASING":
            client.release(order.id, _stock_items(order))
            order.status = "PAYMENT_FAILED"
            settle_coupon(session, order, "RELEASED")
        else:
            raise HTTPException(status_code=409, detail="Payment state changed; retry the same operation")
    except DependencyError as error:
        _dependency_failure(session, order, error)
    order.last_error = None
    session.commit()
    session.refresh(order)
    return OrderRead.model_validate(order)
