from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import select

from app.clients import CommerceClient
from app.models import Coupon, CouponUsage, Order, OrderEvent
from app.worker import run_once
from testsupport.security import authorization

SHIPPING = {"full_name": "Nguyen Van A", "phone": "0901234567", "address": "123 Nguyen Trai", "city": "Ho Chi Minh"}
ADMIN = authorization(UUID("99999999-9999-4999-8999-999999999999"), "admin")


def checkout(client, headers, **extra):
    result = client.post("/orders/checkout", headers=headers, json={"shipping": SHIPPING, **extra})
    assert result.status_code == 201, result.text
    return result.json()


def expire(factory, order_id):
    with factory() as db:
        db.get(Order, UUID(order_id)).checkout_expires_at = datetime.now(timezone.utc)-timedelta(seconds=1)
        db.commit()


def work(factory, backend):
    commerce = CommerceClient(transport=httpx.MockTransport(backend))
    try:
        return run_once(factory, commerce)
    finally:
        commerce.close()


def test_required_shipping_and_idempotent_address_snapshot(client, headers, session_factory, monkeypatch):
    monkeypatch.setenv("REQUIRE_SHIPPING_ADDRESS", "true")
    assert client.post("/orders/checkout", headers=headers, json={}).status_code == 422
    assert client.post("/orders/checkout", headers=headers, json={"shipping": {**SHIPPING, "phone": "abc"}}).status_code == 422
    order = checkout(client, headers)
    assert order["shipping"] == {**SHIPPING,"phone":"+84901234567"} and order["checkout_expires_at"]
    with session_factory() as db:
        assert db.get(Order, UUID(order["id"])).shipping == {**SHIPPING,"phone":"+84901234567"}
    assert client.post("/orders/checkout", headers=headers, json={"shipping": {**SHIPPING, "address": "456 Le Loi"}}).status_code == 409


def test_expired_order_releases_inventory_and_coupon_once(client, headers, session_factory, backend):
    now = datetime.now(timezone.utc)
    with session_factory() as db:
        db.add(Coupon(code="EXPIRY10", kind="PERCENT", value=10, min_subtotal=0, usage_limit=1, per_customer_limit=1,
            is_active=True, starts_at=now-timedelta(days=1), ends_at=now+timedelta(days=1)))
        db.commit()
    original = backend.products[1]["stock"]
    order = checkout(client, headers, coupon_code="EXPIRY10")
    expire(session_factory, order["id"])
    backend.release_mode = "timeout"
    work(session_factory, backend)
    with session_factory() as db:
        assert db.get(Order, UUID(order["id"])).status == "CANCEL_PENDING"
        assert db.get(CouponUsage, UUID(order["id"])).status == "RESERVED"
    assert backend.products[1]["stock"] == original-2
    backend.release_mode = None
    work(session_factory, backend)
    work(session_factory, backend)
    with session_factory() as db:
        stored = db.get(Order, UUID(order["id"]))
        assert stored.status == "CANCELLED" and stored.cancellation_reason == "EXPIRED"
        assert db.get(CouponUsage, UUID(order["id"])).status == "RELEASED"
    assert backend.products[1]["stock"] == original
    assert not backend.payments


def test_pay_after_deadline_does_not_create_payment(client, headers, session_factory, backend):
    order = checkout(client, headers)
    expire(session_factory, order["id"])
    result = client.post(f"/orders/{order['id']}/pay", headers=headers, json={"outcome": "success"})
    assert result.status_code == 409
    assert not backend.payments
    with session_factory() as db:
        assert db.get(Order, UUID(order["id"])).status == "CANCELLED"
    assert backend.reservations[order["id"]]["status"] == "RELEASED"


def test_worker_reconciles_uncertain_payment_instead_of_expiring_paid_stock(client, headers, session_factory, backend):
    order = checkout(client, headers)
    backend.payment_mode = "lost_response"
    assert client.post(f"/orders/{order['id']}/pay", headers=headers, json={"outcome": "success"}).status_code == 503
    expire(session_factory, order["id"])
    assert len(backend.payments) == 1
    work(session_factory, backend)
    work(session_factory, backend)
    with session_factory() as db:
        stored = db.get(Order, UUID(order["id"]))
        assert stored.status == "PAID" and stored.payment_status == "SUCCEEDED" and stored.paid_at
    assert len(backend.payments) == 1
    assert backend.reservations[order["id"]]["status"] == "COMMITTED"


def test_worker_recovers_lost_reserve_then_expires_safely(client, headers, session_factory, backend):
    backend.reserve_mode = "lost_response"
    failed = client.post("/orders/checkout", headers=headers, json={"shipping": SHIPPING})
    assert failed.status_code == 503
    with session_factory() as db:
        order_id = str(db.scalar(select(Order)).id)
    expire(session_factory, order_id)
    work(session_factory, backend)
    with session_factory() as db:
        assert db.get(Order, UUID(order_id)).status == "CANCELLED"
    assert backend.products[1]["stock"] == 5
    assert len(backend.reservations) == 1


def test_fulfillment_requires_admin_paid_order_and_sequential_transitions(client, headers, backend, session_factory):
    order = checkout(client, headers)
    path = f"/orders/admin/{order['id']}/fulfillment"
    packing = {"status": "PACKING", "expected_status": "UNFULFILLED"}
    assert client.patch(path, headers=headers, json=packing).status_code == 403
    assert client.patch(path, headers=ADMIN, json=packing).status_code == 409
    paid = client.post(f"/orders/{order['id']}/pay", headers=headers, json={"outcome": "success"})
    assert paid.status_code == 200 and paid.json()["status"] == "PAID"
    assert client.patch(path, headers=ADMIN, json={"status": "DELIVERED", "expected_status": "UNFULFILLED"}).status_code == 409
    assert client.patch(path, headers=ADMIN, json=packing).json()["fulfillment_status"] == "PACKING"
    assert client.patch(path, headers=ADMIN, json={"status": "SHIPPED", "expected_status": "UNFULFILLED"}).status_code == 409
    assert client.patch(path, headers=ADMIN, json={"status": "SHIPPED", "expected_status": "PACKING"}).status_code == 422
    shipping = {"status": "SHIPPED", "expected_status": "PACKING", "courier": "Demo carrier", "tracking_number": "TRACK123"}
    for _ in range(2):
        result = client.patch(path, headers=ADMIN, json=shipping)
        assert result.status_code == 200 and result.json()["tracking_number"] == "TRACK123"
    assert client.patch(path, headers=ADMIN, json={"status": "DELIVERED", "expected_status": "SHIPPED"}).status_code == 200
    assert client.patch(path, headers=ADMIN, json=packing).status_code == 409
    with session_factory() as db:
        events = list(db.scalars(select(OrderEvent).where(OrderEvent.action == "FULFILLMENT_CHANGED")))
        assert len(events) == 3 and all(event.actor_id for event in events)
        stored = db.get(Order, UUID(order["id"]))
        assert stored.status == "PAID" and stored.fulfillment_status == "DELIVERED"
    assert client.get('/orders/admin/list', headers=headers).status_code == 403
    listing = client.get('/orders/admin/list', headers=ADMIN, params={"search": "Nguyen", "fulfillment": "DELIVERED"})
    assert listing.status_code == 200 and [entry['id'] for entry in listing.json()] == [order['id']]
    assert len(client.get(f"/orders/admin/{order['id']}/history", headers=ADMIN).json()) >= 4
