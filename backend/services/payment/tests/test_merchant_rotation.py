"""Merchant rotation must preserve the old receipt and reject cross-merchant settlement."""

from datetime import datetime, timezone
import hashlib
import hmac
from types import SimpleNamespace
from urllib.parse import urlencode, urlsplit
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import select

from app import vnpay
from app.models import Payment, PaymentSession
from test_vnpay import SECRET, create, gateway, session_body

NEW_SECRET = "new-sandbox-signing-key-test-only"


def rotate(monkeypatch):
    monkeypatch.setenv("VNPAY_LEGACY_TMN_CODE", "TESTSHOP")
    monkeypatch.setenv("VNPAY_LEGACY_HASH_SECRET", SECRET)
    monkeypatch.setenv("VNPAY_TMN_CODE", "NEWSHOP")
    monkeypatch.setenv("VNPAY_HASH_SECRET", NEW_SECRET)
    monkeypatch.setenv("VNPAY_PAYMENT_URL", "https://sandbox.vnpaytest.vn/paymentv2/vpcpay.html")


def receipt(record, terminal, secret, transaction):
    values = {
        "vnp_TmnCode": terminal,
        "vnp_TxnRef": UUID(record["id"]).hex,
        "vnp_Amount": "18500000",
        "vnp_ResponseCode": "00",
        "vnp_TransactionStatus": "00",
        "vnp_TransactionNo": transaction,
    }
    values["vnp_SecureHash"] = hmac.new(
        secret.encode(), urlencode(sorted(values.items())).encode(), hashlib.sha512
    ).hexdigest()
    return values


def test_rotation_keeps_each_merchant_and_late_notifications_idempotent(
    client, headers, session_body, gateway, monkeypatch, session_factory
):
    old = create(client, headers, session_body)
    rotate(monkeypatch)
    replay = create(client, headers, session_body)
    assert replay["id"] == old["id"] and replay["payment_url"] == old["payment_url"]
    new = create(client, headers, {**session_body, "order_id": str(uuid4())})
    assert urlsplit(new["payment_url"]).hostname == "sandbox.vnpaytest.vn"
    for record, code, key, tx in [
        (old, "TESTSHOP", SECRET, "100001"),
        (new, "NEWSHOP", NEW_SECRET, "100002"),
    ]:
        signed = receipt(record, code, key, tx)
        assert client.get("/payments/vnpay/ipn", params=signed).json()["RspCode"] == "00"
        assert client.get("/payments/vnpay/ipn", params=signed).json()["RspCode"] == "02"
    with session_factory() as db:
        assert db.get(PaymentSession, UUID(old["id"])).merchant_code == "TESTSHOP"
        assert db.get(PaymentSession, UUID(new["id"])).merchant_code == "NEWSHOP"
        payments = list(db.scalars(select(Payment)))
        assert len(payments) == 2 and all(p.status == "SUCCEEDED" for p in payments)
        assert sum(p.amount for p in payments) == 370000


def test_new_merchant_cannot_settle_old_session_even_with_its_valid_signature(
    client, headers, session_body, gateway, monkeypatch, session_factory
):
    old = create(client, headers, session_body)
    rotate(monkeypatch)
    assert (
        client.get(
            "/payments/vnpay/ipn", params=receipt(old, "NEWSHOP", NEW_SECRET, "100003")
        ).json()["RspCode"]
        == "01"
    )
    forged = receipt(old, "TESTSHOP", NEW_SECRET, "100003")
    assert client.get("/payments/vnpay/ipn", params=forged).json()["RspCode"] == "97"
    with session_factory() as db:
        assert db.get(PaymentSession, UUID(old["id"])).status == "PENDING"
        assert db.query(Payment).count() == 0


def test_missing_old_key_keeps_old_session_pending(
    client, headers, session_body, gateway, monkeypatch, session_factory
):
    old = create(client, headers, session_body)
    rotate(monkeypatch)
    monkeypatch.delenv("VNPAY_LEGACY_HASH_SECRET")
    assert (
        client.get("/payments/vnpay/ipn", params=receipt(old, "TESTSHOP", SECRET, "100004")).json()[
            "RspCode"
        ]
        == "01"
    )
    with session_factory() as db:
        assert db.get(PaymentSession, UUID(old["id"])).status == "PENDING"
        assert db.query(Payment).count() == 0


@pytest.mark.parametrize(
    "name,url",
    [
        ("VNPAY_PAYMENT_URL", "https://sandbox.vnpaytest.vn.evil.example/paymentv2/vpcpay.html"),
        ("VNPAY_PAYMENT_URL", "https://user@sandbox.vnpaytest.vn/paymentv2/vpcpay.html"),
        ("VNPAY_PAYMENT_URL", "http://sandbox.vnpaytest.vn/paymentv2/vpcpay.html"),
        ("VNPAY_PAYMENT_URL", "https://sandbox.vnpaytest.vn/paymentv2/vpcpay.html?redirect=evil"),
        ("VNPAY_QUERY_URL", "https://evil.example/merchant_webapi/api/transaction"),
        ("VNPAY_QUERY_URL", "https://sandbox.vnpaytest.vn/other"),
    ],
)
def test_untrusted_endpoint_cannot_receive_signed_credentials(
    name, url, client, headers, session_body, gateway, monkeypatch, session_factory
):
    monkeypatch.setenv(name, url)
    assert client.get("/payments/config").json()["configured"] is False
    assert (
        client.post(
            "/internal/payments/vnpay/sessions", headers=headers, json=session_body
        ).status_code
        == 503
    )
    with session_factory() as db:
        assert db.query(PaymentSession).count() == 0


def test_querydr_uses_original_merchant_key_after_rotation(gateway, monkeypatch):
    rotate(monkeypatch)
    monkeypatch.setenv(
        "VNPAY_LEGACY_QUERY_URL", "https://sandbox.vnpaytest.vn/merchant_webapi/api/transaction"
    )
    record = SimpleNamespace(
        id=uuid4(),
        merchant_code="TESTSHOP",
        created_at=datetime.now(timezone.utc),
        provider_transaction_id=None,
    )
    captured = []

    class Provider:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def post(self, url, json):
            captured.append((url, dict(json)))
            return httpx.Response(
                200, json={"vnp_ResponseCode": "99"}, request=httpx.Request("POST", url)
            )

    monkeypatch.setattr(vnpay.httpx, "Client", Provider)
    with pytest.raises(vnpay.QueryError):
        vnpay.query_transaction(record)
    url, sent = captured[0]
    assert url == "https://sandbox.vnpaytest.vn/merchant_webapi/api/transaction"
    assert sent["vnp_TmnCode"] == "TESTSHOP"
    signature = sent.pop("vnp_SecureHash")
    assert (
        signature
        == hmac.new(SECRET.encode(), "|".join(sent.values()).encode(), hashlib.sha512).hexdigest()
    )
