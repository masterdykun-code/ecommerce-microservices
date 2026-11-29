from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
from uuid import UUID, uuid4

import httpx
import pytest

from app.clients import CommerceClient, get_commerce_client
from app.main import app
from app.models import Order
from app.operations import reconcile_order
from conftest import OTHER_CUSTOMER
from testsupport.security import authorization


@pytest.fixture
def gateway(client, backend, monkeypatch):
    monkeypatch.setenv("PAYMENT_PROVIDER","vnpay_sandbox")
    backend.products[1]["price"]="185000.00"
    backend.products[2]["price"]="10000.00"
    state={"sessions":{},"mode":None,"configured":True,"manual_queries":0}
    def handler(request):
        path=request.url.path
        if path=="/payments/config":return httpx.Response(200,json={"provider":"vnpay_sandbox","configured":state["configured"]})
        if path=="/internal/payments/vnpay/sessions":
            body=json.loads(request.content)
            record=state["sessions"].setdefault(body["order_id"],{
                **{key:body[key] for key in ("order_id","customer_id","amount","currency","expires_at")},
                "id":str(uuid4()),"provider":"vnpay_sandbox","status":"PENDING",
                "payment_url":"https://sandbox.vnpayment.vn/paymentv2/vpcpay.html?vnp_TxnRef=test"})
            if state["mode"]=="lost_response":
                state["mode"]=None
                raise httpx.ReadTimeout("Response lost after durable session creation",request=request)
            return httpx.Response(200,json=record)
        if path.startswith("/internal/payments/vnpay/orders/") and path.endswith("/reconcile"):
            state["manual_queries"]+=1
            if state["mode"]=="rate_limited":return httpx.Response(429,headers={"Retry-After":"43"})
            if state["mode"]=="unavailable":return httpx.Response(503)
            record=dict(state["sessions"][path.split('/')[-2]])
            if state["mode"]=="wrong_amount":record["amount"]="1"
            return httpx.Response(200,json=record)
        if path.startswith("/internal/payments/vnpay/orders/"):
            if state["mode"]=="unavailable":return httpx.Response(503)
            record=dict(state["sessions"][path.rsplit("/",1)[-1]])
            if state["mode"]=="wrong_amount":record["amount"]="1"
            if state["mode"]=="wrong_customer":record["customer_id"]=str(OTHER_CUSTOMER)
            if state["mode"]=="wrong_id":record["id"]=str(uuid4())
            if state["mode"]=="bad_redirect":record["payment_url"]="https://evil.example/pay"
            return httpx.Response(200,json=record)
        return backend(request)
    commerce=CommerceClient(transport=httpx.MockTransport(handler))
    app.dependency_overrides[get_commerce_client]=lambda:commerce
    state["client"]=commerce
    try:yield state
    finally:commerce.close()


def checkout(client,headers):
    response=client.post("/orders/checkout",headers=headers,json={})
    assert response.status_code==201
    return response.json()["id"]


def start(client,headers,order_id):
    return client.post(f"/orders/{order_id}/payment-session",headers={**headers,"X-Real-IP":"127.0.0.1"},json={})


def sync(client,headers,order_id):
    return client.post(f"/orders/{order_id}/payment-sync",headers=headers,json={})


@pytest.mark.parametrize("result,expected,stock,cart_count",[("SUCCEEDED","PAID",3,0),("FAILED","PAYMENT_FAILED",5,2)])
def test_authenticated_provider_result_controls_order_stock_and_cart(result,expected,stock,cart_count,client,headers,backend,gateway,session_factory):
    oid=checkout(client,headers)
    first=start(client,headers,oid)
    assert first.status_code==200 and first.json()["status"]=="PENDING"
    assert sync(client,headers,oid).json()["status"]=="PAYMENT_PENDING"
    assert len(backend.cart_items)==2
    gateway["sessions"][oid]["status"]=result
    gateway["sessions"][oid]["payment_url"]=None
    for _ in range(2):
        response=sync(client,headers,oid)
        assert response.status_code==200 and response.json()["status"]==expected
    with session_factory() as db:
        saved=db.get(Order,UUID(oid))
        assert saved.status==expected and saved.payment_status==result
        assert saved.payment_id==UUID(first.json()["id"]) and saved.total_amount==Decimal("380000")
        assert saved.payment_outcome is None
    assert backend.products[1]["stock"]==stock and len(backend.cart_items)==cart_count
    assert len(gateway["sessions"])==1


def test_timeout_after_session_commit_can_be_recovered_without_second_session(client,headers,backend,gateway,session_factory):
    oid=checkout(client,headers)
    gateway["mode"]="lost_response"
    assert start(client,headers,oid).status_code==503
    with session_factory() as db:
        saved=db.get(Order,UUID(oid))
        assert saved.status=="PAYMENT_PENDING" and saved.payment_status is None
    gateway["sessions"][oid]["status"]="SUCCEEDED"
    gateway["sessions"][oid]["payment_url"]=None
    with session_factory() as db:
        saved=db.get(Order,UUID(oid))
        result=reconcile_order(db,gateway["client"],saved.id,saved.customer_id)
        assert result.status=="PAID"
    assert len(gateway["sessions"])==1 and backend.cart_items==[]


@pytest.mark.parametrize("mode",["unavailable","wrong_amount","wrong_customer","wrong_id","bad_redirect"])
def test_dependency_failure_or_mismatched_data_cannot_mark_order_paid(mode,client,headers,backend,gateway,session_factory):
    oid=checkout(client,headers)
    start(client,headers,oid)
    gateway["mode"]=mode
    response=sync(client,headers,oid)
    assert response.status_code in (502,503)
    with session_factory() as db:
        saved=db.get(Order,UUID(oid))
        assert saved.status=="PAYMENT_PENDING" and saved.payment_status is None
    assert len(backend.cart_items)==2 and backend.reservations[oid]["status"]=="RESERVED"


def test_catalog_timeout_after_financial_success_keeps_result_and_recovers(client,headers,backend,gateway,session_factory):
    oid=checkout(client,headers);start(client,headers,oid)
    gateway["sessions"][oid]["status"]="SUCCEEDED"
    gateway["sessions"][oid]["payment_url"]=None
    backend.commit_mode="timeout"
    assert sync(client,headers,oid).status_code==503
    with session_factory() as db:
        saved=db.get(Order,UUID(oid))
        assert saved.status=="PAYMENT_CONFIRMING" and saved.payment_status=="SUCCEEDED"
    backend.commit_mode=None
    assert sync(client,headers,oid).json()["status"]=="PAID"
    assert backend.products[1]["stock"]==3 and backend.cart_items==[]


def test_missing_credentials_does_not_start_payment_and_client_cannot_choose_success(client,headers,gateway,session_factory):
    oid=checkout(client,headers)
    gateway["configured"]=False
    assert start(client,headers,oid).status_code==503
    assert client.post(f"/orders/{oid}/pay",headers=headers,json={"outcome":"success"}).status_code==403
    with session_factory() as db:assert db.get(Order,UUID(oid)).status=="PENDING_PAYMENT"
    assert gateway["sessions"]=={}


def test_payment_api_requires_order_owner_and_rejects_client_amount(client,headers,gateway):
    oid=checkout(client,headers)
    assert start(client,authorization(OTHER_CUSTOMER),oid).status_code==404
    assert client.post(f"/orders/{oid}/payment-session",headers=headers,json={"amount":"1"}).status_code==422
    assert client.post(f"/orders/{oid}/cancel",headers=headers).status_code==200
    assert start(client,headers,oid).status_code==409


def test_revenue_uses_provider_payment_time_instead_of_worker_retry_time(client,headers,gateway,session_factory):
    oid=checkout(client,headers);start(client,headers,oid)
    record=gateway["sessions"][oid]
    record.update(status="SUCCEEDED",payment_url=None,paid_at="2026-11-27T16:59:00Z",paid_at_estimated=False)
    response=sync(client,headers,oid)
    assert response.status_code==200 and response.json()["status"]=="PAID"
    assert response.json()["paid_at"]=="2026-11-27T16:59:00Z"
    with session_factory() as db:
        saved=db.get(Order,UUID(oid))
        assert saved.paid_at_estimated is False and saved.paid_at.day==27


@pytest.mark.parametrize("url,expected", [
    ("https://sandbox.vnpaytest.vn/paymentv2/vpcpay.html?vnp_TxnRef=test", 200),
    ("https://sandbox.vnpayment.vn/paymentv2/vpcpay.html?vnp_TxnRef=test", 200),
    ("https://sandbox.vnpaytest.vn.evil.example/paymentv2/vpcpay.html", 502),
    ("https://user@sandbox.vnpaytest.vn/paymentv2/vpcpay.html", 502),
    ("http://sandbox.vnpaytest.vn/paymentv2/vpcpay.html", 502),
    ("https://sandbox.vnpaytest.vn/other", 502),
])
def test_checkout_redirect_allows_official_hosts_only(url, expected, client, headers, gateway, session_factory):
    oid = checkout(client, headers)
    assert start(client, headers, oid).status_code == 200
    gateway["sessions"][oid]["payment_url"] = url
    response = start(client, headers, oid)
    assert response.status_code == expected
    with session_factory() as db:
        assert db.get(Order, UUID(oid)).status == "PAYMENT_PENDING"
