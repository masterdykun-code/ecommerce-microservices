from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4
import pytest
from app import vnpay
from app.models import Payment, PaymentSession
from test_vnpay import gateway, session_body, create, notification, SECRET
from testsupport.security import authorization


@pytest.fixture
def admin():return authorization(uuid4(),"admin")


def test_admin_list_filters_paginates_and_excludes_signed_urls(client,headers,session_body,gateway,admin,session_factory):
    first=create(client,headers,session_body)
    second=create(client,headers,{**session_body,"order_id":str(uuid4())})
    third=create(client,headers,{**session_body,"order_id":str(uuid4())})
    client.get("/payments/vnpay/ipn",params=notification(first))
    client.get("/payments/vnpay/ipn",params=notification(second,vnp_ResponseCode="24",vnp_TransactionStatus="02",vnp_TransactionNo="0"))
    with session_factory() as db:
        db.get(PaymentSession,UUID(third["id"])).expires_at=datetime.now(timezone.utc)-timedelta(minutes=1)
        db.commit()
    response=client.get("/payments/admin/sessions?limit=1",headers=admin)
    assert response.status_code==200
    data=response.json()
    assert data["total"]==3 and len(data["items"])==1
    assert data["summary"]=={"PENDING":1,"SUCCEEDED":1,"FAILED":1,"attention":1}
    assert "payment_url" not in response.text and SECRET not in response.text and "client_ip" not in response.text
    filtered=client.get("/payments/admin/sessions?status=SUCCEEDED&search=987654321",headers=admin).json()
    assert filtered["total"]==1 and filtered["items"][0]["id"]==first["id"]
    flagged=client.get("/payments/admin/sessions?attention=true",headers=admin).json()
    assert flagged["total"]==1 and flagged["items"][0]["id"]==third["id"]
    assert client.get("/payments/admin/sessions?search=%25",headers=admin).json()["total"]==0
    assert client.get("/payments/admin/sessions?status=PAID",headers=admin).status_code==422
    assert client.get("/payments/admin/sessions?since=2026-01-01T00:00:00",headers=admin).status_code==422


def test_admin_access_cannot_be_spoofed(client,headers,session_body,gateway):
    record=create(client,headers,session_body)
    for path in ("/payments/admin/sessions","/payments/admin/sessions/"+record["id"]):
        assert client.get(path).status_code==401
        customer=authorization(UUID(session_body["customer_id"]))
        assert client.get(path,headers={**customer,"X-Role":"admin"}).status_code==403


def test_manual_reconciliation_endpoint_has_been_removed(client,headers,session_body,gateway):
    record=create(client,headers,session_body)
    response=client.post("/internal/payments/vnpay/orders/"+session_body["order_id"]+"/reconcile",headers=headers,params={"customer_id":session_body["customer_id"]})
    assert response.status_code==404
