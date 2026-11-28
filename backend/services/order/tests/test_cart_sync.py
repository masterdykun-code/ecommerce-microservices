from uuid import UUID

import pytest

from app.models import Order
from test_payment_flow import checkout, pay


@pytest.mark.parametrize('mode',['timeout','unavailable','lost_response','invalid'])
def test_cart_failure_never_reverses_paid_order_and_retry_cleans_once(mode,client,headers,backend,session_factory):
    order_id=checkout(client,headers)
    backend.cart_cleanup_mode=mode
    result=pay(client,headers,order_id)
    assert result.status_code==200,result.text
    assert result.json()['status']=='PAID' and result.json()['cart_cleanup_status']=='PENDING'
    assert backend.products[1]['stock']==3 and backend.reservations[order_id]['status']=='COMMITTED'
    with session_factory() as db:
        order=db.get(Order,UUID(order_id))
        assert order.payment_id is not None and order.cart_cleanup_error
        assert all(item.cart_generation and item.cart_added_through==item.quantity for item in order.items)
    backend.cart_cleanup_mode=None
    replay=pay(client,headers,order_id).json()
    assert replay['status']=='PAID' and replay['cart_cleanup_status']=='APPLIED'
    assert replay['cart_cleanup_error'] is None and replay['cart_synced_at']
    assert len(backend.payments)==1 and len(backend.cart_completions)==1 and not backend.cart_items
    assert backend.products[1]['stock']==3
    assert pay(client,headers,order_id).json()==replay


def test_failed_payment_retains_cart_and_restores_inventory(client,headers,backend):
    order_id=checkout(client,headers)
    cart=[dict(item) for item in backend.cart_items]
    result=pay(client,headers,order_id,'failure').json()
    assert result['status']=='PAYMENT_FAILED' and result['cart_cleanup_status']=='NOT_REQUIRED'
    assert backend.cart_items==cart and not backend.cart_completions
    assert backend.products[1]['stock']==5


@pytest.mark.parametrize('mode,status',[('mismatch',409),('unavailable',503),('timeout',503),('wrong-customer',502),('wrong-phone',502),('invalid',502)])
def test_new_checkout_requires_matching_saved_shipping_phone(mode,status,client,headers,backend,session_factory,monkeypatch):
    monkeypatch.setenv('REQUIRE_ACCOUNT_PHONE','true')
    backend.phone_mode=mode
    response=client.post('/orders/checkout',headers=headers,json={'shipping':{'full_name':'Test Customer','phone':'0901234567','address':'123 Nguyen Trai','city':'Ho Chi Minh'}})
    assert response.status_code==status,response.text
    assert not backend.reservations and backend.products[1]['stock']==5
    with session_factory() as db:assert db.query(Order).count()==0


def test_new_checkout_accepts_saved_canonical_phone(client,headers,backend,monkeypatch):
    monkeypatch.setenv('REQUIRE_ACCOUNT_PHONE','true')
    response=client.post('/orders/checkout',headers=headers,json={'shipping':{'full_name':'Test Customer','phone':'0901234567','address':'123 Nguyen Trai','city':'Ho Chi Minh'}})
    assert response.status_code==201,response.text
    assert response.json()['shipping']['phone']=='+84901234567'


def test_worker_recovers_paid_cart_outage_without_new_payment(client,headers,backend,session_factory):
    import httpx
    from app.clients import CommerceClient
    from app.worker import run_once
    order_id=checkout(client,headers);backend.cart_cleanup_mode='timeout'
    assert pay(client,headers,order_id).json()['cart_cleanup_status']=='PENDING'
    backend.cart_cleanup_mode=None
    commerce=CommerceClient(transport=httpx.MockTransport(backend))
    try:
        run_once(session_factory,commerce);run_once(session_factory,commerce)
    finally:commerce.close()
    with session_factory() as db:
        order=db.get(Order,UUID(order_id))
        assert order.status=='PAID' and order.cart_cleanup_status=='APPLIED'
    assert not backend.cart_items and len(backend.payments)==1 and len(backend.cart_completions)==1
    assert backend.products[1]['stock']==3
