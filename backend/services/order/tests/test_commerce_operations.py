from datetime import datetime,timedelta,timezone
from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID,uuid4
import json
import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from app.clients import CommerceClient,get_commerce_client
from app.main import app
from app.models import Order,ReturnRequest,NotificationOutbox,AdminAudit
from app.notification_admin import hold_before
from app.notification_worker import run_once
from conftest import CUSTOMER,OTHER_CUSTOMER
from testsupport.security import authorization

ADDRESS={"full_name":"Test Buyer","phone":"+84912508413","address":"123 Test Street","city":"Ha Noi"}
ADMIN=authorization(uuid4(),"admin")

@pytest.mark.parametrize('price,fee', [('499999','25000'),('500000','0'),('500001','0')])
def test_shipping_quote_and_checkout_match_and_snapshot_policy(price,fee,client,headers,backend,monkeypatch):
    backend.cart_items=[{'product_id':1,'quantity':1}]
    backend.products[1]['price']=price
    quoted=client.post('/orders/quote',headers=headers,json={})
    assert quoted.status_code==200,quoted.text
    assert Decimal(quoted.json()['shipping_fee'])==Decimal(fee)
    created=client.post('/orders/checkout',headers=headers,json={'shipping':ADDRESS})
    assert created.status_code==201,created.text
    saved=created.json()
    assert Decimal(saved['shipping_fee'])==Decimal(fee)
    assert Decimal(saved['total_amount'])==Decimal(price)+Decimal(fee)
    monkeypatch.setenv('SHIPPING_FEE','99000')
    monkeypatch.setenv('FREE_SHIPPING_THRESHOLD','999999999')
    again=client.post('/orders/checkout',headers=headers,json={'shipping':ADDRESS})
    assert again.status_code==200 and again.json()['total_amount']==saved['total_amount']


@pytest.mark.parametrize('changes', [
    {'status':'PAID'},
    {'status':'PAID','payment_status':'SUCCEEDED'},
    {'status':'PAID','payment_status':'FAILED','payment_id':uuid4()},
    {'status':'PAYMENT_FAILED','payment_status':'SUCCEEDED','payment_id':uuid4()},
    {'cart_cleanup_status':'UNKNOWN'},
    {'cart_cleanup_status':'APPLIED'},
    {'fulfillment_status':'SHIPPED'},
    {'payment_provider':'unknown'},
])
def test_database_refuses_invalid_order_state(session_factory,changes):
    values={'id':uuid4(),'customer_id':CUSTOMER,'idempotency_key':str(uuid4()),'status':'PENDING_PAYMENT',
            'subtotal_amount':Decimal('100'),'discount_amount':Decimal('0'),'shipping_fee':Decimal('0'),
            'total_amount':Decimal('100'),'currency':'VND',**changes}
    with session_factory() as db:
        db.add(Order(**values))
        with pytest.raises(IntegrityError):db.commit()
        db.rollback()


def test_failed_purchase_reorders_as_new_order_without_rewriting_history(client,headers,backend,session_factory):
    original=client.post('/orders/checkout',headers=headers,json={}).json()
    failed=client.post('/orders/'+original['id']+'/pay',headers=headers,json={'outcome':'failure'}).json()
    assert failed['status']=='PAYMENT_FAILED'
    backend.products[1]['price']='30.00'
    retry_headers={**headers,'Idempotency-Key':str(uuid4())}
    result=client.post('/orders/'+original['id']+'/reorder',headers=retry_headers,json={})
    assert result.status_code==201,result.text
    new=result.json()
    assert new['id']!=original['id'] and new['replaces_order_id']==original['id']
    assert new['total_amount']=='70.10' and new['status']=='PENDING_PAYMENT'
    again=client.post('/orders/'+original['id']+'/reorder',headers=retry_headers,json={})
    assert again.status_code==200 and again.json()['id']==new['id']
    with session_factory() as db:
        old=db.get(Order,UUID(original['id']))
        assert old.status=='PAYMENT_FAILED' and old.payment_id==UUID(failed['payment_id'])
        assert db.query(Order).count()==2
    assert len(backend.payments)==1


@pytest.fixture
def return_backend(client,backend):
    state={'refunds':{},'mode':None}
    def handler(request):
        path=request.url.path
        if path.endswith('/return'):
            receipt=backend.reservations.get(path.split('/')[-2])
            if not receipt:return httpx.Response(404)
            if receipt['status']=='COMMITTED':
                for line in receipt['items']:backend.products[line['product_id']]['stock']+=line['quantity']
                receipt['status']='RETURNED'
            return httpx.Response(200,json=receipt)
        if path=='/internal/payments/refunds':
            body=json.loads(request.content)
            if state['mode']=='unavailable':return httpx.Response(503)
            record=state['refunds'].setdefault(body['id'],{**body,'status':'PENDING' if state['mode']=='pending' else 'SUCCEEDED','provider':'mock','last_error':None})
            if state['mode']=='lost_response':
                state['mode']=None
                raise httpx.ReadTimeout('refund response lost',request=request)
            if state['mode']=='wrong_amount':return httpx.Response(200,json={**record,'amount':'0.01'})
            return httpx.Response(200,json=record)
        if path.startswith('/internal/payments/refunds/'):
            return httpx.Response(200,json=state['refunds'][path.rsplit('/',1)[-1]])
        return backend(request)
    commerce=CommerceClient(transport=httpx.MockTransport(handler))
    app.dependency_overrides[get_commerce_client]=lambda:commerce
    try:yield state
    finally:commerce.close()


def paid_order(client,headers):
    created=client.post('/orders/checkout',headers=headers,json={})
    assert created.status_code==201,created.text
    oid=created.json()['id']
    paid=client.post('/orders/'+oid+'/pay',headers=headers,json={'outcome':'success'})
    assert paid.status_code==200 and paid.json()['status']=='PAID'
    return paid.json()


def claim(client,headers,order,kind='CANCEL'):
    response=client.post('/orders/'+order['id']+'/returns',headers={**headers,'Idempotency-Key':str(uuid4())},json={'kind':kind,'reason':'Please check this purchase and return request.'})
    assert response.status_code==201,response.text
    return response.json()


def action(client,row,kind):
    response=client.post('/orders/admin/returns/'+row['id']+'/action',headers=ADMIN,json={'action':kind,'expected_status':row['status'],'note':'Checked the order and returned goods.'})
    assert response.status_code==200,response.text
    return response.json()


def test_cancel_after_paid_restocks_and_refunds_once_without_erasing_payment(client,headers,backend,return_backend,session_factory):
    order=paid_order(client,headers)
    row=claim(client,headers,order)
    assert backend.products[1]['stock']==3
    approved=action(client,row,'approve')
    assert approved['status']=='APPROVED' and not return_backend['refunds']
    done=action(client,approved,'refund')
    assert done['status']=='REFUNDED' and done['stock_returned']
    assert backend.products[1]['stock']==5 and len(return_backend['refunds'])==1
    with session_factory() as db:
        saved=db.get(Order,UUID(order['id']))
        assert saved.status=='PAID' and saved.payment_status=='SUCCEEDED'
        assert saved.cart_cleanup_status=='APPLIED' and not backend.cart_items
        assert db.get(ReturnRequest,UUID(row['id'])).refunded_at
        assert db.query(AdminAudit).count()==2
    repeat=client.post('/orders/admin/returns/'+done['id']+'/action',headers=ADMIN,json={'action':'refund','expected_status':'APPROVED','note':'Old repeated request'})
    assert repeat.status_code==409 and backend.products[1]['stock']==5 and len(return_backend['refunds'])==1


@pytest.mark.parametrize('mode',['pending','lost_response','unavailable','wrong_amount'])
def test_uncertain_refund_preserves_order_and_stock_receipt(mode,client,headers,backend,return_backend,session_factory):
    order=paid_order(client,headers)
    approved=action(client,claim(client,headers,order),'approve')
    return_backend['mode']=mode
    result=action(client,approved,'refund')
    assert result['status']=='REFUND_PENDING'
    with session_factory() as db:
        saved=db.get(Order,UUID(order['id']))
        assert saved.status=='PAID' and saved.payment_status=='SUCCEEDED'
        assert db.get(ReturnRequest,UUID(result['id'])).stock_returned
    assert backend.products[1]['stock']==5
    return_backend['mode']=None
    if mode!='pending':
        resumed=action(client,result,'refund')
        assert resumed['status']=='REFUNDED' and backend.products[1]['stock']==5
        assert len(return_backend['refunds'])==1


def test_return_requires_delivery_and_received_goods_before_refund(client,headers,backend,return_backend,session_factory):
    order=paid_order(client,headers)
    response=client.post('/orders/'+order['id']+'/returns',headers={**headers,'Idempotency-Key':str(uuid4())},json={'kind':'RETURN','reason':'Want to return delivered goods'})
    assert response.status_code==409
    with session_factory() as db:
        saved=db.get(Order,UUID(order['id']))
        saved.fulfillment_status='DELIVERED';saved.delivered_at=datetime.now(timezone.utc);db.commit()
    row=claim(client,headers,order,'RETURN')
    approved=action(client,row,'approve')
    invalid=client.post('/orders/admin/returns/'+row['id']+'/action',headers=ADMIN,json={'action':'refund','expected_status':'APPROVED','note':'Tried to skip receipt of goods'})
    assert invalid.status_code==409 and not return_backend['refunds']
    received=action(client,approved,'received')
    done=action(client,received,'refund')
    assert done['status']=='REFUNDED' and backend.products[1]['stock']==5


def test_return_ownership_and_shipping_cannot_bypass_pending_cancellation(client,headers,return_backend):
    order=paid_order(client,headers)
    other={**authorization(OTHER_CUSTOMER),'Idempotency-Key':str(uuid4())}
    assert client.post('/orders/'+order['id']+'/returns',headers=other,json={'kind':'CANCEL','reason':'Unauthorized return request'}).status_code==404
    row=claim(client,headers,order)
    assert client.post('/orders/admin/returns/'+row['id']+'/action',headers=headers,json={'action':'approve','expected_status':'REQUESTED','note':'Unauthorized customer action'}).status_code==403
    response=client.patch('/orders/admin/'+order['id']+'/fulfillment',headers=ADMIN,json={'status':'PACKING','expected_status':'UNFULFILLED'})
    assert response.status_code==409


def test_hold_old_mail_keeps_records_and_only_sends_new_events(client,headers,monkeypatch,session_factory):
    monkeypatch.setenv('ORDER_EMAIL_ENABLED','true')
    order=client.post('/orders/checkout',headers=headers,json={}).json()
    cutoff=datetime.now(timezone.utc)
    with session_factory() as db:
        old=db.query(NotificationOutbox).one();old.created_at=cutoff-timedelta(minutes=2)
        new=NotificationOutbox(id=uuid4(),order_id=UUID(order['id']),customer_id=CUSTOMER,kind='PAYMENT_SUCCEEDED',payload={'kind':'PAYMENT_SUCCEEDED'},status='PENDING',attempts=0,created_at=cutoff+timedelta(seconds=1),available_at=cutoff)
        db.add(new);db.commit();new_id=new.id;old_id=old.id
        assert hold_before(db,cutoff)['held']==1 and db.get(NotificationOutbox,old_id).status=='PENDING'
        assert hold_before(db,cutoff,apply=True)['held']==1
    class Contact:
        def notification_contact(self,customer_id):return SimpleNamespace(email='sink@example.test',eligible=True)
    sent=[]
    assert run_once(session_factory,Contact(),lambda recipient,event,payload:sent.append(event))==1
    assert sent==[new_id]
    with session_factory() as db:
        assert db.get(NotificationOutbox,old_id).status=='HELD'
        assert db.get(NotificationOutbox,new_id).status=='SENT'
        assert db.query(NotificationOutbox).count()==2


def test_return_window_expired_and_invalid_policy_fail_closed(client, headers, return_backend, session_factory, monkeypatch):
    order=paid_order(client,headers)
    with session_factory() as db:
        saved=db.get(Order,UUID(order['id']))
        saved.fulfillment_status='DELIVERED'
        saved.delivered_at=datetime.now(timezone.utc)-timedelta(days=8)
        db.commit()
    response=client.post('/orders/'+order['id']+'/returns',headers={**headers,'Idempotency-Key':str(uuid4())},json={'kind':'RETURN','reason':'Returned outside allowed window'})
    assert response.status_code==409
    monkeypatch.setenv('RETURN_WINDOW_DAYS','invalid')
    assert client.get('/orders/return-policy').status_code==503
