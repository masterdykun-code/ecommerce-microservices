from datetime import datetime, timedelta, timezone
from email import policy
from email.parser import BytesParser
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from app.models import AdminAudit, NotificationOutbox, Order
from app.notification_delivery import DeliveryError, render, send_event
from app.notification_worker import claim, run_once
from app.notifications import enqueue
from testsupport.security import authorization


@pytest.fixture
def notification_order(client,headers,monkeypatch):
    monkeypatch.setenv("ORDER_EMAIL_ENABLED","true")
    response=client.post("/orders/checkout",headers=headers,json={})
    assert response.status_code==201,response.text
    return UUID(response.json()["id"])


class Contacts:
    def __init__(self,eligible=True):self.eligible=eligible
    def notification_contact(self,customer_id):return SimpleNamespace(customer_id=customer_id,email="customer@example.com",eligible=self.eligible)


def due(factory):
    with factory() as db:
        for row in db.scalars(select(NotificationOutbox).where(NotificationOutbox.status=="PENDING")):
            row.available_at=datetime.now(timezone.utc)-timedelta(seconds=1)
        db.commit()


def test_payment_events_are_unique_and_worker_does_not_modify_financial_data(client,headers,notification_order,session_factory):
    oid=notification_order
    response=client.post(f"/orders/{oid}/pay",headers=headers,json={"outcome":"success"})
    assert response.status_code==200 and response.json()["status"]=="PAID"
    client.post(f"/orders/{oid}/pay",headers=headers,json={"outcome":"success"})
    with session_factory() as db:
        order=db.get(Order,oid)
        enqueue(db,order,"ORDER_PLACED");enqueue(db,order,"PAYMENT_SUCCEEDED");db.commit()
        assert sorted(db.scalars(select(NotificationOutbox.kind)).all())==["ORDER_PLACED","PAYMENT_SUCCEEDED"]
    sent=[]
    assert run_once(session_factory,Contacts(),lambda *args:sent.append(args))==2
    assert run_once(session_factory,Contacts(),lambda *args:sent.append(args))==0
    assert len(sent)==2 and all(event[0]=="customer@example.com" for event in sent)
    with session_factory() as db:
        assert all(row.status=="SENT" and row.attempts==1 and row.sent_at for row in db.scalars(select(NotificationOutbox)))
        assert db.get(Order,oid).status=="PAID" and db.get(Order,oid).cart_cleanup_status=="APPLIED"


def test_outbox_and_order_changes_rollback_together(notification_order,session_factory):
    with session_factory() as db:
        order=db.get(Order,notification_order)
        order.fulfillment_status="SHIPPED"
        enqueue(db,order,"ORDER_SHIPPED")
        db.rollback()
    with session_factory() as db:
        assert db.get(Order,notification_order).fulfillment_status=="UNFULFILLED"
        assert db.query(NotificationOutbox).count()==1


def test_smtp_failure_is_retried_and_credentials_are_never_stored(notification_order,session_factory):
    def unavailable(*args):raise RuntimeError("SMTP_PASSWORD=private-secret")
    assert run_once(session_factory,Contacts(),unavailable)==0
    with session_factory() as db:
        row=db.query(NotificationOutbox).one()
        assert row.status=="PENDING" and row.attempts==1 and row.last_error=="DELIVERY_DEPENDENCY_FAILED"
        assert "private-secret" not in row.last_error
        assert db.get(Order,notification_order).status=="PENDING_PAYMENT"
    sent=[]
    assert run_once(session_factory,Contacts(),lambda *args:sent.append(args))==0
    due(session_factory)
    assert run_once(session_factory,Contacts(),lambda *args:sent.append(args))==1
    with session_factory() as db:assert db.query(NotificationOutbox).one().attempts==2


def test_retry_limit_dead_letter_and_admin_only_manual_retry(notification_order,client,session_factory,headers):
    def unavailable(*args):raise DeliveryError("SMTP_DELIVERY_FAILED")
    for _ in range(6):
        due(session_factory);run_once(session_factory,Contacts(),unavailable,limit=1)
    with session_factory() as db:
        row=db.query(NotificationOutbox).one();event_id=row.id
        assert row.status=="DEAD" and row.attempts==6
    body={"note":"Đã sửa SMTP và kiểm tra cấu hình."}
    path=f"/orders/admin/notifications/{event_id}/retry"
    assert client.post(path,headers=headers,json=body).status_code==403
    admin=authorization(uuid4(),"admin")
    response=client.post(path,headers=admin,json=body)
    assert response.status_code==200 and response.json()["status"]=="PENDING" and response.json()["attempts"]==0
    assert run_once(session_factory,Contacts(),lambda *args:None)==1
    assert client.post(path,headers=admin,json=body).status_code==409
    with session_factory() as db:
        audit=db.query(AdminAudit).one()
        assert audit.action=="NOTIFICATION_RETRY" and audit.note==body["note"]
        assert db.get(Order,notification_order).status=="PENDING_PAYMENT"


def test_expired_lease_is_recovered_but_active_lease_is_not_claimed_twice(notification_order,session_factory):
    now=datetime.now(timezone.utc)
    first=claim(session_factory,now)
    assert first and claim(session_factory,now) is None
    second=claim(session_factory,now+timedelta(seconds=121))
    assert second["id"]==first["id"] and second["token"]!=first["token"]
    with session_factory() as db:assert db.query(NotificationOutbox).one().attempts==2


def test_unverified_recipient_never_receives_order_mail(notification_order,session_factory):
    sent=[]
    assert run_once(session_factory,Contacts(False),lambda *args:sent.append(args))==0
    assert sent==[]
    with session_factory() as db:
        row=db.query(NotificationOutbox).one()
        assert row.status=="DEAD" and row.last_error=="RECIPIENT_UNAVAILABLE"


@pytest.mark.parametrize("outcome,kind,state",[("failure","PAYMENT_FAILED","PAYMENT_FAILED"),(None,"ORDER_CANCELLED","CANCELLED")])
def test_failure_and_cancellation_events_match_saved_state(outcome,kind,state,client,headers,notification_order,session_factory):
    path=f"/orders/{notification_order}/"+("pay" if outcome else "cancel")
    response=client.post(path,headers=headers,json={"outcome":outcome} if outcome else None)
    assert response.status_code==200 and response.json()["status"]==state
    with session_factory() as db:assert set(db.scalars(select(NotificationOutbox.kind)))=={"ORDER_PLACED",kind}


@pytest.mark.parametrize("kind",["ORDER_PLACED","PAYMENT_SUCCEEDED","PAYMENT_FAILED","ORDER_CANCELLED","ORDER_SHIPPED","ORDER_DELIVERED"])
def test_all_templates_escape_html_and_keep_plain_text(kind,notification_order,session_factory,monkeypatch):
    monkeypatch.setenv("STORE_PUBLIC_URL","http://localhost:8080")
    with session_factory() as db:payload=dict(db.query(NotificationOutbox).one().payload)
    payload["kind"]=kind;payload["items"][0]["name"]='<img src=x onerror="bad()">'
    payload.update(courier="Mộc Express",tracking_number="TRACK001")
    subject,plain,html=render(payload)
    assert "Mộc" in subject and "50.00" not in plain
    assert "<img" not in html and "&lt;img" in html
    assert "TRACK001" in plain and "TRACK001" in html and "http://localhost:8080/don-hang" in html


def test_smtp_delivery_is_multipart_and_message_id_is_stable(notification_order,session_factory,monkeypatch):
    with session_factory() as db:
        row=db.query(NotificationOutbox).one();payload,event_id=row.payload,row.id
    for key,value in {"SMTP_HOST":"smtp.test","SMTP_FROM":"shop@example.com","SMTP_USERNAME":"test-user","SMTP_PASSWORD":"test-secret","SMTP_STARTTLS":"true","SMTP_SSL":"false"}.items():monkeypatch.setenv(key,value)
    delivered=[];calls=[]
    class FakeSMTP:
        def __init__(self,*args,**kwargs):pass
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def starttls(self,**kwargs):calls.append("tls")
        def login(self,*args):calls.append("login")
        def send_message(self,message):delivered.append(BytesParser(policy=policy.default).parsebytes(message.as_bytes()));return {}
    monkeypatch.setattr("app.notification_delivery.smtplib.SMTP",FakeSMTP)
    for _ in range(2):send_event("customer@example.com",event_id,payload)
    assert delivered[0]["Message-ID"]==delivered[1]["Message-ID"]
    assert calls==["tls","login","tls","login"]
    for message in delivered:
        assert message.get_content_type()=="multipart/alternative"
        assert "Mộc" in message.get_body(preferencelist=("plain",)).get_content()
        assert "<html" in message.get_body(preferencelist=("html",)).get_content()
        assert "test-secret" not in message.as_string()


def test_stopping_worker_does_not_claim_another_email(notification_order,session_factory):
    sent=[]
    assert run_once(session_factory,Contacts(),lambda *args:sent.append(args),cancelled=lambda:True)==0
    with session_factory() as db:
        row=db.query(NotificationOutbox).one()
        assert row.status=="PENDING" and row.attempts==0
    assert sent==[]
