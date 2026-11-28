from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.models import CouponUsage, Order
from conftest import CUSTOMER, OTHER_CUSTOMER
from testsupport.security import authorization

ADMIN = authorization(CUSTOMER, "admin")


def terms(**changes):
    now = datetime.now(timezone.utc)
    data = {"coupon_code": "SAVE20", "kind": "PERCENT", "value": "20", "min_subtotal": "10",
            "max_discount": "15", "usage_limit": 10, "per_customer_limit": 1,
            "starts_at": (now - timedelta(days=1)).isoformat(), "ends_at": (now + timedelta(days=1)).isoformat()}
    data.update(changes)
    return data


def add_coupon(client, **changes):
    response = client.post("/orders/admin/coupons", headers=ADMIN, json=terms(**changes))
    assert response.status_code == 201, response.text
    return response.json()


def create(client, headers, code="SAVE20"):
    return client.post("/orders/checkout", headers=headers, json={"coupon_code": code})


def test_preview_does_not_consume_and_payment_uses_frozen_discount(client, headers, backend, session_factory):
    add_coupon(client)
    preview = client.post("/orders/coupons/preview", headers=headers, json={"coupon_code": " save20 "})
    assert preview.status_code == 200
    assert preview.json()["total_amount"] == "40.00"
    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(CouponUsage)) == 0
        assert session.scalar(select(func.count()).select_from(Order)) == 0
    created = create(client, headers)
    assert created.status_code == 201, created.text
    order = created.json()
    assert order["subtotal_amount"] == "50.00" and order["discount_amount"] == "10.00"
    assert create(client, headers, "save20").json() == order
    assert create(client, headers, None).status_code == 409
    for _ in range(2):
        paid = client.post("/orders/" + order["id"] + "/pay", headers=headers, json={"outcome": "success"})
        assert paid.status_code == 200 and paid.json()["status"] == "PAID"
        assert paid.json()["payment_status"] == "SUCCEEDED" and paid.json()["paid_at"]
        assert paid.json()["total_amount"] == "40.00"
    assert backend.payments[order["id"]]["amount"] == "40.00"
    with session_factory() as session:
        assert session.get(CouponUsage, __import__("uuid").UUID(order["id"])).status == "CONSUMED"
        assert session.scalar(select(func.count()).select_from(CouponUsage)) == 1
    again = {**headers, "Idempotency-Key": "second-order"}
    assert create(client, again).status_code == 409


@pytest.mark.parametrize("finish", ["cancel", "failure", "reject"])
def test_coupon_use_released_only_after_confirmed_terminal_result(finish, client, headers, backend, session_factory):
    add_coupon(client, usage_limit=1)
    if finish == "reject":
        backend.reserve_mode = "out_of_stock"
        assert create(client, headers).status_code == 409
    else:
        order = create(client, headers).json()
        if finish == "cancel":
            backend.release_mode = "timeout"
            assert client.post("/orders/" + order["id"] + "/cancel", headers=headers).status_code == 503
            coupon = client.get("/orders/admin/coupons", headers=ADMIN).json()["items"][0]
            assert coupon["reserved_uses"] == 1 and coupon["remaining_uses"] == 0
            backend.release_mode = None
            response = client.post("/orders/" + order["id"] + "/cancel", headers=headers)
            assert response.json()["status"] == "CANCELLED"
        else:
            response = client.post("/orders/" + order["id"] + "/pay", headers=headers, json={"outcome": "failure"})
            assert response.json()["status"] == "PAYMENT_FAILED"
    with session_factory() as session:
        assert session.scalar(select(CouponUsage.status)) == "RELEASED"
    coupon = client.get("/orders/admin/coupons", headers=ADMIN).json()["items"][0]
    assert coupon["remaining_uses"] == 1 and coupon["reserved_uses"] == 0 and coupon["consumed_uses"] == 0


def test_unknown_reservation_retains_use_and_retries_same_snapshot(client, headers, backend, session_factory):
    coupon = add_coupon(client, usage_limit=1)
    backend.reserve_mode = "lost_response"
    assert create(client, headers).status_code == 503
    with session_factory() as session:
        assert session.scalar(select(CouponUsage.status)) == "RESERVED"
    other = {**authorization(OTHER_CUSTOMER), "Idempotency-Key": "other-order"}
    assert create(client, other).status_code == 409
    edited = client.put("/orders/admin/coupons/" + coupon["id"], headers=ADMIN, json=terms(value="30", usage_limit=1, is_active=False))
    assert edited.status_code == 200
    recovered = create(client, headers)
    assert recovered.status_code == 200 and recovered.json()["discount_amount"] == "10.00"
    assert backend.products[1]["stock"] == 3


@pytest.mark.parametrize("change,expected", [
    ({"is_active": False}, 409), ({"starts_at": "2099-01-01T00:00:00Z", "ends_at": "2099-02-01T00:00:00Z"}, 409),
    ({"starts_at": "2020-01-01T00:00:00Z", "ends_at": "2020-02-01T00:00:00Z"}, 409), ({"min_subtotal": "100"}, 409),
    ({"kind": "FIXED", "value": "50", "max_discount": None}, 409),
])
def test_ineligible_coupon_creates_no_order_or_stock_side_effect(change, expected, client, headers, backend, session_factory):
    add_coupon(client, **change)
    response = create(client, headers)
    assert response.status_code == expected
    assert backend.reservations == {}
    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Order)) == 0


@pytest.mark.parametrize("change", [
    {"value": "100"}, {"value": "-1"}, {"max_discount": "0"}, {"usage_limit": 0},
    {"per_customer_limit": 0}, {"coupon_code": "BAD CODE"}, {"starts_at": "2020-01-01T00:00:00"},
    {"starts_at": "2099-01-01T00:00:00Z", "ends_at": "2098-01-01T00:00:00Z"},
])
def test_invalid_coupon_terms(change, client):
    assert client.post("/orders/admin/coupons", headers=ADMIN, json=terms(**change)).status_code == 422


def test_cap_and_fixed_amount_are_decimal_and_admin_can_pause(client, headers):
    coupon = add_coupon(client, max_discount="3.33")
    result = client.post("/orders/coupons/preview", headers=headers, json={"coupon_code": "SAVE20"})
    assert result.json()["discount_amount"] == "3.33" and result.json()["total_amount"] == "46.67"
    assert client.post("/orders/admin/coupons", headers=ADMIN, json=terms(coupon_code="save20")).status_code == 409
    response = client.patch("/orders/admin/coupons/" + coupon["id"] + "/status", headers=ADMIN, json={"is_active": False})
    assert response.json()["state"] == "DISABLED"
    add_coupon(client, coupon_code="FIXED10", kind="FIXED", value="10.01", max_discount=None)
    result = client.post("/orders/coupons/preview", headers=headers, json={"coupon_code": "FIXED10"})
    assert result.json()["total_amount"] == "39.99"


def test_admin_permissions_and_forged_money(client, headers):
    for path in ("/orders/admin/coupons", "/orders/admin/revenue"):
        assert client.get(path).status_code == 401
        assert client.get(path, headers=headers).status_code == 403
    assert client.post("/orders/admin/coupons", headers=headers, json=terms()).status_code == 403
    assert client.post("/orders/checkout", headers=headers, json={"coupon_code": None, "total_amount": "1"}).status_code == 422


def insert_order(session, paid_at, *, total="87.66", discount="12.34", status="PAID", payment_status="SUCCEEDED", estimated=False):
    order = Order(customer_id=CUSTOMER, idempotency_key=str(uuid4()), status=status,
                  subtotal_amount=Decimal(total) + Decimal(discount), discount_amount=Decimal(discount), total_amount=Decimal(total),
                  currency="VND", payment_id=uuid4(), payment_status=payment_status, paid_at=paid_at,
                  paid_at_estimated=estimated, created_at=datetime(2020, 1, 1, tzinfo=timezone.utc))
    session.add(order)
    session.commit()


def test_revenue_uses_local_paid_time_not_created_or_http_status(client, session_factory):
    with session_factory() as session:
        insert_order(session, datetime(2026, 11, 15, 16, 59, 59, tzinfo=timezone.utc), total="999", discount="0")
        insert_order(session, datetime(2026, 11, 15, 17, tzinfo=timezone.utc))
        insert_order(session, datetime(2026, 11, 16, 10, tzinfo=timezone.utc), total="100", discount="0", status="PAYMENT_CONFIRMING")
        insert_order(session, datetime(2026, 11, 16, 10, tzinfo=timezone.utc), total="100", discount="0", status="PAYMENT_FAILED", payment_status="FAILED")
    response = client.get("/orders/admin/revenue", headers=ADMIN, params={"start_date": "2026-11-16", "end_date": "2026-11-18"})
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["summary"]["revenue_amount"] == "87.66" and report["summary"]["discount_amount"] == "12.34"
    assert report["summary"]["paid_orders"] == 1 and report["average_order_value"] == "87.66"
    assert len(report["points"]) == 3 and report["points"][1]["revenue_amount"] == "0"
    assert report["order_counts"] == {}
    assert report["timezone"] == "Asia/Ho_Chi_Minh"


@pytest.mark.parametrize("period,first", [("day", "2025-12-31"), ("week", "2025-12-29"), ("month", "2025-12-01"), ("year", "2025-01-01")])
def test_calendar_buckets_and_estimated_legacy_dates(period, first, client, session_factory):
    with session_factory() as session:
        insert_order(session, datetime(2025, 12, 31, 0, tzinfo=timezone.utc), estimated=True)
    result = client.get("/orders/admin/revenue", headers=ADMIN, params={"period": period, "start_date": "2025-12-31", "end_date": "2026-01-01"})
    assert result.status_code == 200, result.text
    report = result.json()
    assert report["points"][0]["period_start"] == first
    assert report["summary"]["estimated_paid_orders"] == 1 and report["summary"]["paid_orders"] == 1


def test_invalid_report_window_rejected(client):
    assert client.get("/orders/admin/revenue?start_date=2026-02-02&end_date=2026-01-01", headers=ADMIN).status_code == 422
    assert client.get("/orders/admin/revenue?period=hour", headers=ADMIN).status_code == 422


@pytest.mark.parametrize("change", [{"coupon_code": "DIFFERENT"}, {"kind": "FIXED", "max_discount": None}])
def test_coupon_code_and_kind_are_immutable(client, change):
    coupon = add_coupon(client)
    response = client.put("/orders/admin/coupons/" + coupon["id"], headers=ADMIN, json=terms(**change))
    assert response.status_code == 409


def test_usage_limit_cannot_be_lowered_below_existing_claims(client, headers):
    coupon = add_coupon(client, usage_limit=5, per_customer_limit=5)
    assert create(client, headers).status_code == 201
    assert create(client, {**headers, "Idempotency-Key": "another-key"}).status_code == 201
    response = client.put("/orders/admin/coupons/" + coupon["id"], headers=ADMIN, json=terms(usage_limit=1, per_customer_limit=5))
    assert response.status_code == 409
