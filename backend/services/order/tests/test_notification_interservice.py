"""Real SMTP sink, Auth lookup and atomic outbox across the six HTTP services."""
from uuid import UUID
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.clients import CommerceClient
from app.notification_worker import run_once
from test_interservice import live_services,customer_headers,admin_headers

ORDER_EMAIL_TEST_ENABLED=True


def test_order_payment_shipping_and_delivery_send_four_emails_once(live_services,monkeypatch):
    http,urls,paths=live_services
    customer,headers=customer_headers(http,urls)
    admin=admin_headers(http,urls)
    product=http.post(urls["product"]+"/products",headers=admin,json={"name":"Cốc gốm email test","price":"185000","stock":5}).json()
    assert http.put(urls["cart"]+f"/cart/items/{product['id']}",headers=headers,json={"quantity":2}).status_code==200
    shipping={"full_name":"Khách thử email","phone":"0901234567","address":"123 Nguyen Trai","city":"Ho Chi Minh"}
    order=http.post(urls["order"]+"/orders/checkout",headers=headers,json={"shipping":shipping}).json()
    oid=order["id"]
    assert http.post(urls["order"]+f"/orders/{oid}/pay",headers=headers,json={"outcome":"success"}).json()["status"]=="PAID"
    for previous,current in [("UNFULFILLED","PACKING"),("PACKING","SHIPPED"),("SHIPPED","DELIVERED")]:
        body={"expected_status":previous,"status":current}
        if current=="SHIPPED":body.update(courier="Mộc Express",tracking_number="TRACK-EMAIL-001")
        response=http.patch(urls["order"]+f"/orders/admin/{oid}/fulfillment",headers=admin,json=body)
        assert response.status_code==200,response.text
    detail=http.get(urls["order"]+f"/orders/admin/{oid}/reconciliation",headers=admin).json()
    assert len(detail["notifications"])==4 and all(row["status"]=="PENDING" for row in detail["notifications"])
    assert http.get(urls["order"]+f"/orders/admin/{oid}/reconciliation",headers=headers).status_code==403
    for key,value in {"ORDER_EMAIL_ENABLED":"true","STORE_PUBLIC_URL":"http://localhost:8080","SMTP_HOST":"127.0.0.1","SMTP_PORT":str(http.test_smtp_port),"SMTP_FROM":"shop@example.com","SMTP_USERNAME":"","SMTP_PASSWORD":"","SMTP_STARTTLS":"false","SMTP_SSL":"false"}.items():monkeypatch.setenv(key,value)
    engine=create_engine(f"sqlite+pysqlite:///{paths['order'].as_posix()}")
    factory=sessionmaker(bind=engine,expire_on_commit=False)
    commerce=CommerceClient();commerce.auth_url=http.test_internal_urls["auth"];commerce.internal_token="integration-test-token"
    before=len(http.test_deliveries)
    try:
        assert run_once(factory,commerce)==4
        assert run_once(factory,commerce)==0
    finally:commerce.close();engine.dispose()
    sent=http.test_deliveries[before:]
    assert len(sent)==4
    assert len({message["Message-ID"] for message in sent})==4
    assert any("được giao" in str(message["Subject"]) for message in sent)
    assert all("370.000" in message.get_body(preferencelist=("plain",)).get_content() for message in sent)
    refreshed=http.get(urls["order"]+f"/orders/admin/{oid}/reconciliation",headers=admin).json()
    assert all(row["status"]=="SENT" and row["attempts"]==1 for row in refreshed["notifications"])
    assert refreshed["order"]["status"]=="PAID" and refreshed["order"]["cart_cleanup_status"]=="APPLIED"
