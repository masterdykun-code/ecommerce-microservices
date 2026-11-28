from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import hmac
from types import SimpleNamespace
from urllib.parse import parse_qs, urlencode, urlsplit
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import select

from app import vnpay
from app.models import Payment, PaymentSession
from testsupport.security import authorization

SECRET = "sandbox-test-signing-key-not-a-real-credential"


@pytest.fixture
def gateway(monkeypatch):
    monkeypatch.setenv("PAYMENT_PROVIDER", "vnpay_sandbox")
    monkeypatch.setenv("VNPAY_TMN_CODE", "TESTSHOP")
    monkeypatch.setenv("VNPAY_HASH_SECRET", SECRET)
    monkeypatch.setenv("VNPAY_RETURN_URL", "http://localhost:8080/thanh-toan/ket-qua")


@pytest.fixture
def session_body():
    return {"order_id":str(uuid4()), "customer_id":str(uuid4()), "amount":"185000.00", "currency":"VND",
            "expires_at":(datetime.now(timezone.utc)+timedelta(minutes=30)).isoformat(), "client_ip":"127.0.0.1"}


def create(client, headers, body):
    response = client.post("/internal/payments/vnpay/sessions", headers=headers, json=body)
    assert response.status_code == 200, response.text
    return response.json()


def notification(record, **changes):
    params = {"vnp_TmnCode":"TESTSHOP", "vnp_TxnRef":UUID(record["id"]).hex,
        "vnp_Amount":"18500000", "vnp_ResponseCode":"00", "vnp_TransactionStatus":"00",
        "vnp_TransactionNo":"987654321", "vnp_OrderInfo":"Thanh toan don hang"}
    params.update(changes)
    # Independent protocol signing fixture, including space encoding and sorted keys.
    text = urlencode(sorted(params.items()))
    params["vnp_SecureHash"] = hmac.new(SECRET.encode(), text.encode(), hashlib.sha512).hexdigest()
    return params


def test_signed_session_has_server_amount_timezone_expiry_and_idempotency(client, headers, session_body, gateway, session_factory):
    first = create(client, headers, session_body)
    again = create(client, headers, session_body)
    assert first["id"] == again["id"] and first["payment_url"] == again["payment_url"]
    url = urlsplit(first["payment_url"])
    assert url.scheme == "https" and url.netloc == "sandbox.vnpayment.vn"
    params={key:values[0] for key,values in parse_qs(url.query).items()}
    signature=params.pop("vnp_SecureHash")
    expected=hmac.new(SECRET.encode(),urlencode(sorted(params.items())).encode(),hashlib.sha512).hexdigest()
    assert signature == expected and params["vnp_Amount"] == "18500000"
    assert params["vnp_TxnRef"] == UUID(first["id"]).hex
    created=datetime.strptime(params["vnp_CreateDate"],"%Y%m%d%H%M%S").replace(tzinfo=vnpay.VN_TIME)
    expired=datetime.strptime(params["vnp_ExpireDate"],"%Y%m%d%H%M%S").replace(tzinfo=vnpay.VN_TIME)
    assert timedelta(minutes=14) < expired-created <= timedelta(minutes=15)
    assert abs((created-datetime.now(timezone.utc)).total_seconds())<5
    with session_factory() as db:
        assert db.query(PaymentSession).count()==1 and db.query(Payment).count()==0
    changed=client.post("/internal/payments/vnpay/sessions",headers=headers,json={**session_body,"amount":"200000"})
    assert changed.status_code==409
    assert SECRET not in str(client.get("/payments/config").json())


@pytest.mark.parametrize("changes,expected", [({},"SUCCEEDED"),({"vnp_ResponseCode":"24","vnp_TransactionStatus":"02","vnp_TransactionNo":"0"},"FAILED")])
def test_verified_result_is_durable_and_repeat_has_one_ledger_record(changes,expected,client,headers,session_body,gateway,session_factory):
    record=create(client,headers,session_body)
    params=notification(record,**changes)
    first=client.get("/payments/vnpay/ipn",params=params)
    assert first.status_code==200 and first.json()["RspCode"]=="00"
    assert client.get("/payments/vnpay/ipn",params=params).json()["RspCode"]=="02"
    with session_factory() as db:
        saved=db.get(PaymentSession,UUID(record["id"]))
        ledger=db.query(Payment).one()
        assert saved.status==ledger.status==expected and saved.confirmed_at
        assert ledger.amount==Decimal("185000.00") and ledger.customer_id==UUID(session_body["customer_id"])
        assert saved.id==ledger.id and ledger.order_id==UUID(session_body["order_id"])


@pytest.mark.parametrize("change,result", [
    ({"vnp_Amount":"100"},"04"), ({"vnp_TmnCode":"OTHER"},"01"),
    ({"vnp_TxnRef":uuid4().hex},"01"), ({"vnp_CurrCode":"USD"},"04"),
    ({"vnp_ResponseCode":"00","vnp_TransactionStatus":"01"},"99"),
    ({"vnp_TransactionNo":"0"},"99"),
])
def test_signed_but_mismatched_or_pending_results_do_not_mark_paid(change,result,client,headers,session_body,gateway,session_factory):
    record=create(client,headers,session_body)
    assert client.get("/payments/vnpay/ipn",params=notification(record,**change)).json()["RspCode"]==result
    with session_factory() as db:
        assert db.get(PaymentSession,UUID(record["id"])).status=="PENDING"
        assert db.query(Payment).count()==0


def test_forgery_and_duplicate_query_keys_are_rejected(client,headers,session_body,gateway,session_factory):
    record=create(client,headers,session_body)
    params=notification(record)
    forged={**params,"vnp_Amount":"1"}
    assert client.get("/payments/vnpay/ipn",params=forged).json()["RspCode"]=="97"
    duplicate=list(params.items())+[("vnp_Amount","18500000")]
    assert client.get("/payments/vnpay/ipn",params=duplicate).json()["RspCode"]=="97"
    with session_factory() as db: assert db.query(Payment).count()==0


def test_terminal_success_never_downgrades_on_late_conflicting_notification(client,headers,session_body,gateway,session_factory):
    record=create(client,headers,session_body)
    client.get("/payments/vnpay/ipn",params=notification(record))
    conflicting=notification(record,vnp_ResponseCode="24",vnp_TransactionStatus="02")
    assert client.get("/payments/vnpay/ipn",params=conflicting).json()["RspCode"]=="99"
    with session_factory() as db:
        assert db.get(PaymentSession,UUID(record["id"])).status=="SUCCEEDED"
        assert db.query(Payment).one().status=="SUCCEEDED"
        assert db.get(PaymentSession,UUID(record["id"])).last_error


def test_provider_transaction_cannot_pay_two_orders(client,headers,session_body,gateway,session_factory):
    first=create(client,headers,session_body)
    second=create(client,headers,{**session_body,"order_id":str(uuid4())})
    assert client.get("/payments/vnpay/ipn",params=notification(first)).json()["RspCode"]=="00"
    assert client.get("/payments/vnpay/ipn",params=notification(second)).json()["RspCode"]=="99"
    with session_factory() as db:
        assert db.query(Payment).count()==1
        assert db.get(PaymentSession,UUID(second["id"])).status=="PENDING"


def test_session_ownership_and_no_browser_return_confirmation(client,headers,session_body,gateway,session_factory):
    record=create(client,headers,session_body)
    url="/payments/vnpay/sessions/"+record["id"]
    assert client.get(url).status_code==401
    assert client.get(url,headers=authorization(uuid4())).status_code==404
    own=client.get(url,headers=authorization(UUID(session_body["customer_id"])),params={"vnp_ResponseCode":"00"})
    assert own.status_code==200 and own.json()["status"]=="PENDING"
    assert client.post("/internal/payments/vnpay/sessions",json=session_body).status_code==401
    with session_factory() as db: assert db.query(Payment).count()==0


def test_missing_configuration_and_mock_disabled(client,headers,session_body,gateway,payload,monkeypatch,session_factory):
    monkeypatch.delenv("VNPAY_HASH_SECRET")
    assert client.get("/payments/config").json()["configured"] is False
    assert client.post("/internal/payments/vnpay/sessions",headers=headers,json=session_body).status_code==503
    assert client.post("/internal/payments",headers=headers,json=payload).status_code==403
    with session_factory() as db: assert db.query(PaymentSession).count()==db.query(Payment).count()==0


def test_expiry_alone_does_not_establish_failure(client,headers,session_body,gateway,session_factory,monkeypatch):
    record=create(client,headers,session_body)
    with session_factory() as db:
        saved=db.get(PaymentSession,UUID(record["id"]))
        saved.expires_at=datetime.now(timezone.utc)-timedelta(minutes=1)
        db.commit()
    def unavailable(record):
        from fastapi import HTTPException
        raise HTTPException(503,"Provider unavailable")
    monkeypatch.setattr(vnpay,"query_transaction",unavailable)
    response=client.get("/internal/payments/vnpay/orders/"+session_body["order_id"],headers=headers,params={"customer_id":session_body["customer_id"]})
    assert response.status_code==503
    with session_factory() as db:
        assert db.get(PaymentSession,UUID(record["id"])).status=="PENDING"
        assert db.query(Payment).count()==0
    # A late valid success remains recoverable because stock was not released on timeout.
    assert client.get("/payments/vnpay/ipn",params=notification(record)).json()["RspCode"]=="00"


@pytest.mark.parametrize("amount", ["4999", "10000000000", "NaN", "5000.001"])
def test_unsupported_gateway_amounts_never_create_session(amount,client,headers,session_body,gateway,session_factory):
    assert client.post("/internal/payments/vnpay/sessions",headers=headers,json={**session_body,"amount":amount}).status_code==422
    with session_factory() as db: assert db.query(PaymentSession).count()==0


def test_querydr_requires_signature_and_verifies_binding(monkeypatch,gateway):
    record=SimpleNamespace(id=uuid4(),created_at=datetime.now(timezone.utc),client_ip="127.0.0.1")
    result={"vnp_ResponseId":"response123", "vnp_Command":"querydr", "vnp_ResponseCode":"00", "vnp_Message":"Success",
            "vnp_TmnCode":"TESTSHOP", "vnp_TxnRef":record.id.hex,"vnp_Amount":"18500000", "vnp_TransactionType":"01",
            "vnp_TransactionStatus":"00","vnp_TransactionNo":"12345"}
    fields=("vnp_ResponseId","vnp_Command","vnp_ResponseCode","vnp_Message","vnp_TmnCode","vnp_TxnRef","vnp_Amount",
            "vnp_BankCode","vnp_PayDate","vnp_TransactionNo","vnp_TransactionType","vnp_TransactionStatus","vnp_OrderInfo","vnp_PromotionCode","vnp_PromotionAmount")
    data="|".join(result.get(key,"") for key in fields)
    result["vnp_SecureHash"]=hmac.new(SECRET.encode(),data.encode(),hashlib.sha512).hexdigest()
    requests=[]
    class FakeClient:
        def __init__(self,**kwargs): pass
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def post(self,url,json):
            requests.append(json)
            return httpx.Response(200,json=result,request=httpx.Request("POST",url))
    monkeypatch.setattr(vnpay.httpx,"Client",FakeClient)
    assert vnpay.query_transaction(record)["vnp_TransactionStatus"]=="00"
    sent=requests[-1]
    signed=sent.pop("vnp_SecureHash")
    assert signed==hmac.new(SECRET.encode(),"|".join(sent.values()).encode(),hashlib.sha512).hexdigest()
    result["vnp_Amount"]="1"
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as failure:vnpay.query_transaction(record)
    assert failure.value.status_code==503


def test_provider_payment_date_is_preserved_in_utc(client,headers,session_body,gateway,session_factory):
    record=create(client,headers,session_body)
    response=client.get("/payments/vnpay/ipn",params=notification(record,vnp_PayDate="20261128235958"))
    assert response.json()["RspCode"]=="00"
    own=client.get("/payments/vnpay/sessions/"+record["id"],headers=authorization(UUID(session_body["customer_id"]))).json()
    assert own["paid_at"]=="2026-11-28T16:59:58" or own["paid_at"]=="2026-11-28T16:59:58Z"
    assert own["paid_at_estimated"] is False
