from datetime import datetime, timezone

from app.checkout import _locked_order
from app.clients import DependencyError
from app.schemas import OrderRead


def synchronize_paid_cart(session, client, customer_id, order_id):
    order = _locked_order(session, order_id, customer_id)
    if (
        order.status != "PAID"
        or order.payment_status != "SUCCEEDED"
        or order.payment_id is None
        or order.cart_cleanup_status != "PENDING"
    ):
        return OrderRead.model_validate(order)
    try:
        client.complete_cart(order)
    except DependencyError as error:
        # Financial settlement already committed. A cart outage must never turn a
        # successful payment into a failed payment or release committed inventory.
        order.cart_cleanup_error = str(error)[:500]
        order.updated_at = datetime.now(timezone.utc)
        session.commit()
        return OrderRead.model_validate(order)
    order.cart_cleanup_status = "APPLIED"
    order.cart_cleanup_error = None
    order.cart_synced_at = datetime.now(timezone.utc)
    session.commit()
    session.refresh(order)
    return OrderRead.model_validate(order)
