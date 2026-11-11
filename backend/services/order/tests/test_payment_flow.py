from decimal import Decimal
from uuid import UUID

import pytest

from app.models import Order
from conftest import OTHER_CUSTOMER
from testsupport.security import authorization


def checkout(client, headers):
    response = client.post("/orders/checkout", headers=headers, json={})
    assert response.status_code == 201
    return response.json()["id"]


def pay(client, headers, order_id, outcome="success"):
    return client.post(f"/orders/{order_id}/pay", headers=headers, json={"outcome": outcome})


def stored(session_factory, order_id):
    with session_factory() as session:
        return session.get(Order, UUID(order_id))


@pytest.mark.parametrize("outcome,state,payment_state,stock", [
    ("success", "PAID", "SUCCEEDED", 3), ("failure", "PAYMENT_FAILED", "FAILED", 5),
])
def test_payment_final_state_matches_database_and_inventory(
    outcome, state, payment_state, stock, client, headers, backend, session_factory
):
    order_id = checkout(client, headers)
    response = pay(client, headers, order_id, outcome)
    assert response.status_code == 200
    assert response.json()["status"] == state and response.json()["payment_status"] == payment_state
    record = stored(session_factory, order_id)
    assert record.status == state and record.payment_status == payment_state
    assert record.payment_id is not None and record.currency == "VND"
    payment = backend.payments[order_id]
    assert record.payment_id == UUID(payment["id"])
    assert Decimal(payment["amount"]) == record.total_amount == Decimal("50.00")
    assert backend.products[1]["stock"] == stock
    expected_inventory = "COMMITTED" if outcome == "success" else "RELEASED"
    assert backend.reservations[order_id]["status"] == expected_inventory
    calls = list(backend.calls)
    replay = pay(client, headers, order_id, outcome)
    assert replay.status_code == 200 and replay.json() == response.json()
    assert backend.calls == calls and len(backend.payments) == 1
    assert client.post(f"/orders/{order_id}/cancel", headers=headers).status_code == 409
    other_outcome = "failure" if outcome == "success" else "success"
    assert pay(client, headers, order_id, other_outcome).status_code == 409
    assert stored(session_factory, order_id).status == state


@pytest.mark.parametrize("mode,expected", [("timeout", 503), ("unavailable", 503), ("lost_response", 503), ("conflict", 409)])
def test_payment_uncertainty_can_retry_without_second_transaction(
    mode, expected, client, headers, backend, session_factory
):
    order_id = checkout(client, headers)
    backend.payment_mode = mode
    response = pay(client, headers, order_id)
    assert response.status_code == expected
    assert response.json()["detail"]["order_status"] == "PAYMENT_PENDING"
    record = stored(session_factory, order_id)
    assert record.status == "PAYMENT_PENDING" and record.payment_id is None
    assert backend.reservations[order_id]["status"] == "RESERVED"
    assert pay(client, headers, order_id, "failure").status_code == 409
    assert client.post(f"/orders/{order_id}/cancel", headers=headers).status_code == 409
    backend.payment_mode = None
    retry = pay(client, headers, order_id)
    assert retry.status_code == 200 and retry.json()["status"] == "PAID"
    assert len(backend.payments) == 1 and backend.products[1]["stock"] == 3
    assert stored(session_factory, order_id).last_error is None


@pytest.mark.parametrize("mode", ["wrong_amount", "wrong_order", "wrong_customer", "wrong_status", "invalid_data"])
def test_payment_http_200_data_must_match_order_before_inventory_changes(
    mode, client, headers, backend, session_factory
):
    order_id = checkout(client, headers)
    backend.payment_mode = mode
    response = pay(client, headers, order_id)
    assert response.status_code == 502
    assert stored(session_factory, order_id).status == "PAYMENT_PENDING"
    assert backend.reservations[order_id]["status"] == "RESERVED"


@pytest.mark.parametrize("outcome,attribute,mode,state,expected", [
    ("success", "commit_mode", "timeout", "PAYMENT_CONFIRMING", 503),
    ("success", "commit_mode", "lost_response", "PAYMENT_CONFIRMING", 503),
    ("success", "commit_mode", "wrong_status", "PAYMENT_CONFIRMING", 502),
    ("failure", "release_mode", "timeout", "PAYMENT_RELEASING", 503),
    ("failure", "release_mode", "lost_response", "PAYMENT_RELEASING", 503),
    ("failure", "release_mode", "wrong_status", "PAYMENT_RELEASING", 502),
])
def test_inventory_confirmation_retries_do_not_create_another_payment(
    outcome, attribute, mode, state, expected, client, headers, backend, session_factory
):
    order_id = checkout(client, headers)
    setattr(backend, attribute, mode)
    response = pay(client, headers, order_id, outcome)
    assert response.status_code == expected
    record = stored(session_factory, order_id)
    assert record.status == state and record.payment_id is not None
    assert record.payment_status == ("SUCCEEDED" if outcome == "success" else "FAILED")
    assert client.post(f"/orders/{order_id}/cancel", headers=headers).status_code == 409
    setattr(backend, attribute, None)
    retry = pay(client, headers, order_id, outcome)
    assert retry.status_code == 200
    assert retry.json()["status"] == ("PAID" if outcome == "success" else "PAYMENT_FAILED")
    assert len([call for call in backend.calls if call[1] == "/internal/payments"]) == 1
    assert stored(session_factory, order_id).last_error is None
    assert backend.products[1]["stock"] == (3 if outcome == "success" else 5)


def test_payment_requires_owner_and_valid_order_state(client, headers, backend, session_factory):
    order_id = checkout(client, headers)
    other = {**headers, **authorization(OTHER_CUSTOMER)}
    assert pay(client, other, order_id).status_code == 404
    assert client.post(f"/orders/{order_id}/cancel", headers=headers).status_code == 200
    assert pay(client, headers, order_id).status_code == 409
    assert stored(session_factory, order_id).status == "CANCELLED" and not backend.payments


def test_client_cannot_override_amount_currency_or_result_status(client, headers):
    order_id = checkout(client, headers)
    for body in ({"outcome": "unknown"}, {"outcome": "success", "amount": "0.01"},
                 {"outcome": "success", "status": "PAID"}, {"outcome": "success", "currency": "USD"}):
        assert client.post(f"/orders/{order_id}/pay", headers=headers, json=body).status_code == 422
