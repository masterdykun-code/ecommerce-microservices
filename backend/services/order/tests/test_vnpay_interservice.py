"""Signed provider notifications across real HTTP services and separate databases."""
import hashlib
import hmac
import sqlite3
from urllib.parse import urlencode
from uuid import UUID

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.clients import CommerceClient
from app.worker import run_once
from test_interservice import live_services, customer_headers, admin_headers

PAYMENT_TEST_PROVIDER = "vnpay_sandbox"


def setup_order(http,urls):
    customer,headers=customer_headers(http,urls)
    response=http.post(urls["product"]+"/products",headers=admin_headers(http,urls),
        json={"name":"VNPAY integration product","price":"185000.00","stock":6})
    assert response.status_code==201
    product=response.json()
    assert any(row["id"]==product["id"] for row in http.get(urls["product"]+"/products").json())
    assert http.put(urls["cart"]+f"/cart/items/{product['id']}",headers=headers,json={"quantity":2}).status_code==200
    created=http.post(urls["order"]+"/orders/checkout",headers=headers,json={})
    assert created.status_code==201
    order=created.json()
    session=http.post(urls["order"]+f"/orders/{order['id']}/payment-session",headers=headers,json={})
    assert session.status_code==200, session.text
    return customer,headers,product,order,session.json()


def notification(record,success=True):
    values={"vnp_TmnCode":"INTEGRATION","vnp_TxnRef":UUID(record["id"]).hex,"vnp_Amount":"37000000",
            "vnp_ResponseCode":"00" if success else "24","vnp_TransactionStatus":"00" if success else "02",
            "vnp_TransactionNo":str(int(UUID(record["id"]).hex[:12],16)) if success else "0"}
    values["vnp_SecureHash"]=hmac.new(b"integration-sandbox-secret-only",urlencode(sorted(values.items())).encode(),hashlib.sha512).hexdigest()
    return values


def row(path,sql,args=()):
    with sqlite3.connect(path) as db:return db.execute(sql,args).fetchone()


@pytest.mark.parametrize("success",[True,False])
def test_gateway_callback_and_worker_verify_payment_order_inventory_and_cart(success,live_services):
    http,urls,paths=live_services
    customer,headers,product,order,record=setup_order(http,urls)
    oid,sid=UUID(order["id"]).hex,UUID(record["id"]).hex
    assert row(paths["payment"],"SELECT status FROM payment_sessions WHERE id=?",(sid,))==("PENDING",)
    assert row(paths["payment"],"SELECT COUNT(*) FROM payments WHERE order_id=?",(oid,))==(0,)
    assert row(paths["order"],"SELECT status FROM orders WHERE id=?",(oid,))==("PAYMENT_PENDING",)
    assert http.post(urls["order"]+f"/orders/{order['id']}/pay",headers=headers,json={"outcome":"success"}).status_code==403
    # Units added after checkout must remain after successful cart cleanup.
    assert http.put(urls["cart"]+f"/cart/items/{product['id']}",headers=headers,json={"quantity":3}).status_code==200
    params=notification(record,success)
    result=http.get(urls["payment"]+"/payments/vnpay/ipn",params=params)
    assert result.status_code==200 and result.json()["RspCode"]=="00"
    # No browser return is required: the worker settles the persisted provider result.
    engine=create_engine(f"sqlite+pysqlite:///{paths['order'].as_posix()}")
    factory=sessionmaker(bind=engine,expire_on_commit=False)
    commerce=CommerceClient()
    private=http.test_internal_urls
    commerce.cart_url,commerce.product_url,commerce.payment_url=private["cart"],private["product"],private["payment"]
    commerce.internal_token="integration-test-token"
    try:run_once(factory,commerce)
    finally:commerce.close();engine.dispose()
    status,payment_status,reservation,stock,quantity=("PAID","SUCCEEDED","COMMITTED",4,1) if success else ("PAYMENT_FAILED","FAILED","RELEASED",6,3)
    assert row(paths["order"],"SELECT status,payment_status,total_amount,payment_id FROM orders WHERE id=?",(oid,))==(status,payment_status,370000,sid)
    assert row(paths["payment"],"SELECT status,amount,customer_id FROM payments WHERE order_id=?",(oid,))==(payment_status,370000,customer.hex)
    assert row(paths["product"],"SELECT status FROM inventory_reservations WHERE order_id=?",(oid,))==(reservation,)
    assert row(paths["product"],"SELECT stock FROM products WHERE id=?",(product["id"],))==(stock,)
    cart=http.get(urls["cart"]+"/cart",headers=headers).json()
    assert next(item["quantity"] for item in cart["items"] if item["product_id"]==product["id"])==quantity
    assert http.get(urls["payment"]+"/payments/vnpay/ipn",params=params).json()["RspCode"]=="02"
    assert http.post(urls["order"]+f"/orders/{order['id']}/payment-sync",headers=headers,json={}).json()["status"]==status
    assert row(paths["payment"],"SELECT COUNT(*) FROM payments WHERE order_id=?",(oid,))==(1,)
    assert row(paths["product"],"SELECT stock FROM products WHERE id=?",(product["id"],))==(stock,)


def test_callback_survives_payment_api_restart_and_worker_commits_order(live_services):
    http, urls, paths = live_services
    if "payment_ipn" not in urls:
        pytest.skip("This scenario requires gateway and a separate IPN process")
    _, _, product, order, record = setup_order(http, urls)
    order_id = UUID(order["id"]).hex
    params = notification(record)
    http.test_stop_service("payment")
    try:
        assert http.get(urls["payment"] + "/health/payment").status_code == 503
        assert http.get(urls["product"] + "/health/product").status_code == 200
        result = http.get(urls["payment"] + "/payments/vnpay/ipn", params=params)
        assert result.status_code == 200 and result.json()["RspCode"] == "00"
        assert row(paths["payment"], "SELECT status FROM payments WHERE order_id=?", (order_id,)) == ("SUCCEEDED",)
        assert row(paths["order"], "SELECT status FROM orders WHERE id=?", (order_id,)) == ("PAYMENT_PENDING",)
        assert row(paths["product"], "SELECT status FROM inventory_reservations WHERE order_id=?", (order_id,)) == ("RESERVED",)
    finally:
        http.test_start_service("payment")

    private = http.test_internal_urls
    engine = create_engine(f"sqlite+pysqlite:///{paths['order'].as_posix()}")
    commerce = CommerceClient()
    commerce.cart_url, commerce.product_url, commerce.payment_url = (
        private["cart"], private["product"], private["payment"]
    )
    commerce.internal_token = "integration-test-token"
    try:
        run_once(sessionmaker(bind=engine, expire_on_commit=False), commerce)
    finally:
        commerce.close()
        engine.dispose()
    assert row(paths["order"], "SELECT status,payment_status FROM orders WHERE id=?", (order_id,)) == ("PAID", "SUCCEEDED")
    assert row(paths["product"], "SELECT status FROM inventory_reservations WHERE order_id=?", (order_id,)) == ("COMMITTED",)
    assert row(paths["product"], "SELECT stock FROM products WHERE id=?", (product["id"],)) == (4,)
    assert http.get(urls["payment"] + "/payments/vnpay/ipn", params=params).json()["RspCode"] == "02"
    assert row(paths["payment"], "SELECT count(*) FROM payments WHERE order_id=?", (order_id,)) == (1,)


def test_unsigned_browser_result_never_marks_paid(live_services):
    http,urls,paths=live_services
    customer,headers,product,order,record=setup_order(http,urls)
    params=notification(record)
    params["vnp_ResponseCode"]="24"
    response=http.get(urls["payment"]+"/payments/vnpay/ipn",params=params)
    assert response.status_code==200 and response.json()["RspCode"]=="97"
    synced=http.post(urls["order"]+f"/orders/{order['id']}/payment-sync",headers=headers,json={})
    assert synced.status_code==200 and synced.json()["status"]=="PAYMENT_PENDING"
    assert row(paths["payment"],"SELECT COUNT(*) FROM payments WHERE order_id=?",(UUID(order["id"]).hex,))==(0,)
    assert row(paths["product"],"SELECT status FROM inventory_reservations WHERE order_id=?",(UUID(order["id"]).hex,))==("RESERVED",)
