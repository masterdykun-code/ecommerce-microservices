import importlib.util
from copy import deepcopy
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "checkout_audit", ROOT / "backend/testsupport/check_live_checkout_state.py"
)
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


@pytest.fixture
def data():
    return {
        "order": {
            "orders": [
                {
                    "id": "order-1",
                    "customer_id": "customer",
                    "status": "PAID",
                    "payment_id": "payment-1",
                    "payment_status": "SUCCEEDED",
                    "subtotal": "185000",
                    "discount": "18500",
                    "shipping_fee": "25000",
                    "total": "191500",
                    "currency": "VND",
                    "cleanup": "APPLIED",
                    "items": [{"product_id": 1, "quantity": 1, "price": "185000"}],
                }
            ],
            "returns": {},
        },
        "payment": [
            {
                "id": "payment-1",
                "order_id": "order-1",
                "customer_id": "customer",
                "amount": "191500",
                "currency": "VND",
                "status": "SUCCEEDED",
            }
        ],
        "product": {
            "stocks": [4],
            "reservations": {
                "order-1": {"status": "COMMITTED", "items": [{"product_id": 1, "quantity": 1}]}
            },
        },
        "cart": {
            "receipts": {
                "order-1": {
                    "customer_id": "customer",
                    "removed_items": [{"product_id": 1, "quantity": 1}],
                }
            },
            "quantities": [],
        },
    }


def returned(data, status="REFUNDED"):
    data["product"]["reservations"]["order-1"]["status"] = "RETURNED"
    data["order"]["returns"]["order-1"] = {
        "customer_id": "customer",
        "status": status,
        "amount": "191500",
        "stock_returned": True,
        "refund_method": "MANUAL" if status == "REFUNDED" else None,
        "refund_confirmed_by": "admin" if status == "REFUNDED" else None,
        "refunded_at": "2026-11-29T00:00:00Z" if status == "REFUNDED" else None,
    }


def test_audit_includes_shipping_and_manual_returns(data):
    assert audit.validate(data)["paid"] == 1
    returned(data)
    assert audit.validate(data)["refunded"] == 1
    assert data["order"]["orders"][0]["status"] == "PAID"


def test_pending_cart_cleanup_and_uncertain_refund_are_valid(data):
    data["order"]["orders"][0]["cleanup"] = "PENDING"
    data["cart"]["receipts"].clear()
    assert audit.validate(data)["cart_pending"] == 1
    returned(data, "REFUND_PENDING")
    assert audit.validate(data)["refunded"] == 0


@pytest.mark.parametrize("status", ["PAYMENT_FAILED", "CANCELLED"])
def test_failed_or_cancelled_orders_require_released_stock_and_unchanged_cart(data, status):
    order = data["order"]["orders"][0]
    order["status"] = status
    order["cleanup"] = "NOT_REQUIRED"
    order["payment_status"] = "FAILED" if status == "PAYMENT_FAILED" else None
    data["product"]["reservations"]["order-1"]["status"] = "RELEASED"
    data["cart"]["receipts"].clear()
    if status == "PAYMENT_FAILED":
        data["payment"][0]["status"] = "FAILED"
    else:
        data["payment"].clear()
    assert audit.validate(data)["failed" if status == "PAYMENT_FAILED" else "cancelled"] == 1


@pytest.mark.parametrize(
    "kind,message",
    [
        ("shipping", "amount breakdown"),
        ("payment_owner", "payment binding"),
        ("payment_amount", "payment amount"),
        ("missing_payment", "missing payment"),
        ("returned_without_claim", "matching return"),
        ("manual_actor", "manual refund actor"),
        ("refund_amount", "return owner or amount"),
        ("cart_owner", "cart receipt owner"),
        ("over_removed", "cart removed more"),
        ("negative_stock", "negative product stock"),
        ("no_receipt", "missing paid cart receipt"),
    ],
)
def test_audit_rejects_data_mismatches_instead_of_treating_paid_as_success(data, kind, message):
    if kind == "shipping":
        data["order"]["orders"][0]["shipping_fee"] = "0"
    if kind == "payment_owner":
        data["payment"][0]["customer_id"] = "other"
    if kind == "payment_amount":
        data["payment"][0]["amount"] = "185000"
    if kind == "missing_payment":
        data["payment"].clear()
    if kind == "returned_without_claim":
        data["product"]["reservations"]["order-1"]["status"] = "RETURNED"
    if kind in ("manual_actor", "refund_amount"):
        returned(data)
        data["order"]["returns"]["order-1"][
            "refund_confirmed_by" if kind == "manual_actor" else "amount"
        ] = None if kind == "manual_actor" else "1"
    if kind == "cart_owner":
        data["cart"]["receipts"]["order-1"]["customer_id"] = "other"
    if kind == "over_removed":
        data["cart"]["receipts"]["order-1"]["removed_items"][0]["quantity"] = 2
    if kind == "negative_stock":
        data["product"]["stocks"] = [-1]
    if kind == "no_receipt":
        data["cart"]["receipts"].clear()
    with pytest.raises(ValueError, match=message):
        audit.validate(data)


def test_audit_is_read_only_and_does_not_mutate_input(data):
    before = deepcopy(data)
    audit.validate(data)
    assert data == before
