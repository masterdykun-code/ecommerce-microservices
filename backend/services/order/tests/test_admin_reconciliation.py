from uuid import uuid4
from app.models import PaymentReconciliation
from test_vnpay_flow import gateway,checkout,start
from testsupport.security import authorization


def test_admin_payment_detail_is_read_only_and_customer_is_denied(client,headers,gateway,session_factory):
    oid=checkout(client,headers);start(client,headers,oid)
    admin=authorization(uuid4(),"admin")
    path=f"/orders/admin/{oid}/reconciliation"
    assert client.get(path,headers=headers).status_code==403
    result=client.get(path,headers=admin)
    assert result.status_code==200 and result.json()["order"]["status"]=="PAYMENT_PENDING"
    assert gateway["manual_queries"]==0
    with session_factory() as db:assert db.query(PaymentReconciliation).count()==0


def test_retired_manual_payment_action_is_not_exposed(client,headers,gateway):
    oid=checkout(client,headers);start(client,headers,oid)
    response=client.post(f"/orders/admin/{oid}/reconcile-payment",headers=authorization(uuid4(),"admin"),json={"note":"Old manual action"})
    assert response.status_code==404
