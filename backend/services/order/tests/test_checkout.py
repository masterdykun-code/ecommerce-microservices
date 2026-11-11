from decimal import Decimal
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from app.database import get_session
from app.main import app
from app.models import Order, OrderItem
from conftest import CUSTOMER, OTHER_CUSTOMER
from testsupport.security import authorization


def create(client, headers):
    return client.post("/orders/checkout", headers=headers, json={})


def read_only_order(session_factory):
    with session_factory() as session:
        orders = list(session.scalars(select(Order)))
        assert len(orders) == 1
        return orders[0]


def test_checkout_persists_snapshot_total_and_reserves_stock(client, headers, backend, session_factory):
    response = create(client, headers)
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "PENDING_PAYMENT"
    assert Decimal(body["total_amount"]) == Decimal("50.00")
    order = read_only_order(session_factory)
    assert str(order.id) == body["id"]
    assert order.status == "PENDING_PAYMENT" and order.total_amount == Decimal("50.00")
    with session_factory() as session:
        items = list(session.scalars(select(OrderItem).order_by(OrderItem.product_id)))
        assert [(i.product_name, i.quantity, i.unit_price) for i in items] == [
            ("Keyboard", 2, Decimal("19.95")), ("Mouse", 1, Decimal("10.10")),
        ]
    assert backend.products[1]["stock"] == 3
    assert backend.products[2]["stock"] == 2
    assert backend.reservations[body["id"]]["status"] == "RESERVED"


def test_resume_saved_checkout_is_owned_and_reuses_snapshot(client, headers, backend, session_factory):
    backend.reserve_mode = 'lost_response'
    assert create(client, headers).status_code == 503
    order = read_only_order(session_factory)
    backend.reserve_mode = None
    backend.cart_items = []
    path = f'/orders/{order.id}/retry-checkout'
    assert client.post(path, json={}).status_code == 401
    assert client.post(path, headers=authorization(OTHER_CUSTOMER), json={}).status_code == 404
    result = client.post(path, headers=headers, json={})
    assert result.status_code == 200 and result.json()['status'] == 'PENDING_PAYMENT'
    assert result.json()['id'] == str(order.id)
    assert len(backend.reservations) == 1 and backend.products[1]['stock'] == 3
    assert client.post(f'/orders/{order.id}/cancel', headers=headers).json()['status'] == 'CANCELLED'
    assert client.post(path, headers=headers, json={}).status_code == 409


def test_repeated_checkout_uses_saved_snapshot_even_if_cart_and_prices_change(
    client, headers, backend, session_factory
):
    first = create(client, headers).json()
    calls = list(backend.calls)
    backend.cart_items = []
    backend.products[1]["name"] = "Changed"
    backend.products[1]["price"] = "999.00"
    replay = create(client, headers)
    assert replay.status_code == 200
    assert replay.json() == first
    assert backend.calls == calls
    assert read_only_order(session_factory).total_amount == Decimal("50.00")
    assert len(backend.reservations) == 1
    assert backend.products[1]["stock"] == 3


@pytest.mark.parametrize("mode", ["lost_response", "timeout", "unavailable"])
def test_reserve_uncertainty_is_durable_and_retry_uses_one_order(
    mode, client, headers, backend, session_factory
):
    backend.reserve_mode = mode
    failed = create(client, headers)
    assert failed.status_code == 503
    pending = read_only_order(session_factory)
    assert pending.status == "CHECKOUT_PENDING" and pending.last_error
    assert failed.json()["detail"]["order_id"] == str(pending.id)
    if mode == "lost_response":
        assert backend.products[1]["stock"] == 3
    backend.reserve_mode = None
    backend.cart_items = []
    retry = create(client, headers)
    assert retry.status_code == 200
    assert retry.json()["id"] == str(pending.id)
    assert retry.json()["status"] == "PENDING_PAYMENT"
    assert read_only_order(session_factory).last_error is None
    assert len(backend.reservations) == 1
    assert backend.products[1]["stock"] == 3


@pytest.mark.parametrize("mode", ["invalid_data", "wrong_order", "wrong_items", "RELEASED", "COMMITTED", "accepted_only"])
def test_http_success_does_not_confirm_business_success(
    mode, client, headers, backend, session_factory
):
    backend.reserve_mode = mode
    response = create(client, headers)
    assert response.status_code == 502
    assert read_only_order(session_factory).status == "CHECKOUT_PENDING"


@pytest.mark.parametrize("mode", ["out_of_stock", "missing"])
def test_stock_disappearing_at_reserve_marks_failed_and_cannot_be_replayed_as_success(
    mode, client, headers, backend, session_factory
):
    backend.reserve_mode = mode
    response = create(client, headers)
    assert response.status_code == 409
    order = read_only_order(session_factory)
    assert order.status == "CHECKOUT_FAILED"
    assert not backend.reservations
    backend.reserve_mode = None
    assert create(client, headers).status_code == 409
    assert read_only_order(session_factory).status == "CHECKOUT_FAILED"


@pytest.mark.parametrize("condition,expected", [("empty", 409), ("stock", 409), ("cart_timeout", 503), ("product_timeout", 503)])
def test_failed_preflight_does_not_create_order_or_reserve(
    condition, expected, client, headers, backend, session_factory
):
    if condition == "empty":
        backend.cart_items = []
    elif condition == "stock":
        backend.products[1]["stock"] = 0
    else:
        setattr(backend, condition, True)
    assert create(client, headers).status_code == expected
    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Order)) == 0
    assert not backend.reservations


def test_cancel_releases_inventory_once_and_is_idempotent(client, headers, backend, session_factory):
    order_id = create(client, headers).json()["id"]
    for _ in range(2):
        response = client.post(f"/orders/{order_id}/cancel", headers=headers)
        assert response.status_code == 200
        assert response.json()["status"] == "CANCELLED"
    assert backend.products[1]["stock"] == 5
    assert backend.products[2]["stock"] == 3
    assert backend.reservations[order_id]["status"] == "RELEASED"
    assert read_only_order(session_factory).status == "CANCELLED"
    assert create(client, headers).status_code == 409


@pytest.mark.parametrize("mode", ["timeout", "lost_response"])
def test_cancel_timeout_can_be_retried_without_restoring_stock_twice(
    mode, client, headers, backend, session_factory
):
    order_id = create(client, headers).json()["id"]
    backend.release_mode = mode
    first = client.post(f"/orders/{order_id}/cancel", headers=headers)
    assert first.status_code == 503
    assert read_only_order(session_factory).status == "CANCEL_PENDING"
    backend.release_mode = None
    retry = client.post(f"/orders/{order_id}/cancel", headers=headers)
    assert retry.status_code == 200 and retry.json()["status"] == "CANCELLED"
    assert backend.products[1]["stock"] == 5
    assert read_only_order(session_factory).last_error is None


def test_cannot_cancel_when_reservation_result_is_still_unknown(client, headers, backend, session_factory):
    backend.reserve_mode = "lost_response"
    assert create(client, headers).status_code == 503
    order = read_only_order(session_factory)
    response = client.post(f"/orders/{order.id}/cancel", headers=headers)
    assert response.status_code == 409
    assert read_only_order(session_factory).status == "CHECKOUT_PENDING"
    assert backend.reservations[str(order.id)]["status"] == "RESERVED"


def test_release_http_200_with_reserved_status_does_not_mark_order_cancelled(
    client, headers, backend, session_factory
):
    order_id = create(client, headers).json()["id"]
    backend.release_mode = "wrong_status"
    response = client.post(f"/orders/{order_id}/cancel", headers=headers)
    assert response.status_code == 502
    assert read_only_order(session_factory).status == "CANCEL_PENDING"
    assert backend.products[1]["stock"] == 3


def test_customer_cannot_read_or_cancel_another_customers_order(client, headers, backend):
    order_id = create(client, headers).json()["id"]
    other = {**headers, **authorization(OTHER_CUSTOMER)}
    assert client.get(f"/orders/{order_id}", headers=other).status_code == 404
    assert client.post(f"/orders/{order_id}/cancel", headers=other).status_code == 404
    assert client.get("/orders", headers=other).json() == []
    assert len(client.get("/orders", headers=headers).json()) == 1
    assert backend.reservations[order_id]["status"] == "RESERVED"


def test_client_cannot_set_price_customer_or_arbitrary_status(client, headers, session_factory):
    for payload in ({"status": "PAID"}, {"total_amount": "0.01"}, {"customer_id": str(CUSTOMER)}):
        assert client.post("/orders/checkout", headers=headers, json=payload).status_code == 422
    response = create(client, headers)
    assert response.status_code == 201
    order_id = response.json()["id"]
    assert client.patch(f"/orders/{order_id}", headers=headers, json={"status": "PAID"}).status_code == 405
    assert read_only_order(session_factory).status == "PENDING_PAYMENT"


def test_identity_idempotency_and_health(client, headers):
    assert client.post("/orders/checkout", json={}).status_code == 401
    assert client.post("/orders/checkout", headers={"Authorization": headers["Authorization"]}, json={}).status_code == 422
    assert create(client, dict(headers, **{"Idempotency-Key": "   "})).status_code == 422
    assert client.get("/orders/not-a-uuid", headers=headers).status_code == 422
    assert client.get("/health").json() == {"status": "ok", "database": "ok"}


def test_health_returns_503_if_database_is_unavailable(client):
    class UnavailableSession:
        def execute(self, statement):
            raise SQLAlchemyError("database offline")

        def rollback(self):
            pass

    app.dependency_overrides[get_session] = UnavailableSession
    response = client.get("/health")
    assert response.status_code == 503
    assert response.json() == {"status": "unhealthy", "database": "unavailable"}


def test_simultaneous_replay_can_find_order_after_stock_check_failed(
    client, headers, backend, session_factory
):
    # Another worker commits the same key after this worker reads "no order".
    # Its reservation may consume the final units before this worker's preflight.
    def another_worker_commits():
        with session_factory() as session:
            other = Order(
                customer_id=CUSTOMER, idempotency_key=headers["Idempotency-Key"],
                status="PENDING_PAYMENT", total_amount=Decimal("39.90"),
                items=[OrderItem(product_id=1, product_name="Keyboard", quantity=2, unit_price=Decimal("19.95"))],
            )
            session.add(other)
            session.commit()
        backend.products[1]["stock"] = 0

    backend.before_product = another_worker_commits
    response = create(client, headers)
    assert response.status_code == 200
    assert response.json()["status"] == "PENDING_PAYMENT"
    assert read_only_order(session_factory).total_amount == Decimal("39.90")
