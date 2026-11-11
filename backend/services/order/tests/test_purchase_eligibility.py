from decimal import Decimal
from uuid import uuid4

import pytest

from app.models import Order, OrderItem
from conftest import CUSTOMER, OTHER_CUSTOMER
from testsupport.security import authorization


@pytest.mark.parametrize("state,payment,reference,expected", [
    ("PENDING_PAYMENT", None, False, False), ("PAYMENT_PENDING", None, False, False),
    ("PAYMENT_CONFIRMING", "SUCCEEDED", True, False), ("PAYMENT_FAILED", "FAILED", True, False),
    ("CANCELLED", None, False, False), ("PAID", None, False, False),
    ("PAID", "FAILED", True, False), ("PAID", "SUCCEEDED", False, False),
    ("PAID", "SUCCEEDED", True, True),
])
def test_eligibility_checks_customer_product_and_financial_state(
    state, payment, reference, expected, client, session_factory
):
    order_id = uuid4()
    with session_factory() as session:
        session.add(Order(
            id=order_id, customer_id=CUSTOMER, idempotency_key=str(order_id), status=state,
            total_amount=Decimal("1.00"), payment_status=payment,
            payment_id=uuid4() if reference else None,
            items=[OrderItem(product_id=1, product_name="Test", quantity=1, unit_price=Decimal("1.00"))],
        ))
        session.commit()
    internal = {"X-Internal-Token": "test-internal-token"}
    response = client.get("/internal/orders/purchase-eligibility", headers=internal,
                          params={"customer_id": str(CUSTOMER), "product_id": 1})
    assert response.status_code == 200
    assert response.json()["eligible"] is expected
    assert response.json()["order_id"] == (str(order_id) if expected else None)
    for customer, product in ((OTHER_CUSTOMER, 1), (CUSTOMER, 2)):
        denied = client.get("/internal/orders/purchase-eligibility", headers=internal,
                            params={"customer_id": str(customer), "product_id": product})
        assert denied.json()["eligible"] is False and denied.json()["order_id"] is None


def test_purchase_proof_requires_internal_token_not_admin_or_user_headers(client):
    path = f"/internal/orders/purchase-eligibility?customer_id={CUSTOMER}&product_id=1"
    assert client.get(path, headers=authorization(CUSTOMER, "admin")).status_code == 401
    assert client.get(path, headers={"X-User-ID": str(CUSTOMER)}).status_code == 401
