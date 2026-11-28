from types import SimpleNamespace
from uuid import uuid4
import httpx

from app import worker
from app.clients import CommerceClient
from app.models import Order
from test_payment_flow import checkout,pay


def test_heartbeat_continues_during_a_long_batch(session_factory,monkeypatch):
    with session_factory() as db:
        for index in range(100):db.add(Order(customer_id=uuid4(),idempotency_key=str(index),status='CHECKOUT_PENDING',subtotal_amount=1,total_amount=1))
        db.commit()
    clock=[0];pulses=[]
    def slow(*args):
        clock[0]+=3
        return SimpleNamespace(status='PAID',cart_cleanup_status='APPLIED')
    monkeypatch.setattr(worker,'reconcile_order',slow)
    assert worker.run_once(session_factory,object(),heartbeat=lambda:pulses.append(clock[0]))==100
    assert clock[0]==300 and max(right-left for left,right in zip(pulses,pulses[1:]))<=3


def test_pending_cart_recovery_is_not_counted_as_complete_and_backoff_prevents_busy_retry(client,headers,backend,session_factory):
    order_id=checkout(client,headers);backend.cart_cleanup_mode='timeout'
    assert pay(client,headers,order_id).json()['cart_cleanup_status']=='PENDING'
    clock=[0];schedule=worker.RetrySchedule(clock=lambda:clock[0])
    commerce=CommerceClient(transport=httpx.MockTransport(backend))
    try:
        assert worker.run_once(session_factory,commerce,retries=schedule)==0
        before=len(backend.calls)
        assert worker.run_once(session_factory,commerce,retries=schedule)==0
        assert len(backend.calls)==before
        clock[0]=6;backend.cart_cleanup_mode=None
        assert worker.run_once(session_factory,commerce,retries=schedule)==1
        assert not schedule.pending and len(backend.payments)==1
    finally:commerce.close()


def test_a_full_deferred_batch_does_not_starve_new_ready_orders(session_factory,monkeypatch):
    from datetime import datetime,timezone,timedelta
    older=datetime(2026,1,1,tzinfo=timezone.utc)
    with session_factory() as db:
        orders=[Order(customer_id=uuid4(),idempotency_key='deferred-'+str(index),status='CHECKOUT_PENDING',subtotal_amount=1,total_amount=1,updated_at=older) for index in range(100)]
        ready=Order(customer_id=uuid4(),idempotency_key='ready-after-deferred',status='CHECKOUT_PENDING',subtotal_amount=1,total_amount=1,updated_at=older+timedelta(seconds=1))
        db.add_all([*orders,ready]);db.flush()
        deferred_ids=[o.id for o in orders];ready_id=ready.id;db.commit()
    schedule=worker.RetrySchedule(clock=lambda:0)
    for oid in deferred_ids:schedule.failed(oid)
    visited=[]
    def complete(session,client,oid,customer):
        visited.append(oid)
        return SimpleNamespace(status='PAID',cart_cleanup_status='APPLIED')
    monkeypatch.setattr(worker,'reconcile_order',complete)
    assert worker.run_once(session_factory,object(),retries=schedule)==1
    assert visited==[ready_id]
