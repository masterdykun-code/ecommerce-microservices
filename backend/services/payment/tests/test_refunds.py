from datetime import datetime,timedelta,timezone
import hashlib,hmac
from uuid import UUID,uuid4
import httpx
import pytest
from app.models import Payment,PaymentSession,Refund
from app import refunds
from test_vnpay import gateway,session_body,create,notification,SECRET

FIELDS=("vnp_ResponseId","vnp_Command","vnp_ResponseCode","vnp_Message","vnp_TmnCode","vnp_TxnRef","vnp_Amount","vnp_BankCode","vnp_PayDate","vnp_TransactionNo","vnp_TransactionType","vnp_TransactionStatus","vnp_OrderInfo")

@pytest.fixture
def paid(client,headers,session_body,gateway):
    row=create(client,headers,session_body)
    assert client.get('/payments/vnpay/ipn',params=notification(row)).json()['RspCode']=='00'
    body={'id':str(uuid4()),'payment_id':row['id'],'order_id':row['order_id'],'customer_id':row['customer_id'],
          'actor_id':str(uuid4()),'amount':row['amount'],'currency':'VND','reason':'Full refund after approved return'}
    return row,body


def signed(row,**changes):
    result={'vnp_ResponseId':'refund-response','vnp_Command':'refund','vnp_ResponseCode':'00','vnp_Message':'Success',
        'vnp_TmnCode':'TESTSHOP','vnp_TxnRef':UUID(row['id']).hex,'vnp_Amount':'18500000','vnp_BankCode':'NCB',
        'vnp_PayDate':'20261128220000','vnp_TransactionNo':'888888','vnp_TransactionType':'02','vnp_TransactionStatus':'00',
        'vnp_OrderInfo':'Full refund'}
    result.update(changes)
    raw='|'.join(result.get(k,'') for k in FIELDS)
    result['vnp_SecureHash']=hmac.new(SECRET.encode(),raw.encode(),hashlib.sha512).hexdigest()
    return result


def provider(monkeypatch,body,*,timeout=False):
    calls=[]
    class FakeClient:
        def __init__(self,**kwargs):pass
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def post(self,url,json):
            calls.append(json.copy())
            if timeout:raise httpx.ReadTimeout('response lost after provider may have accepted refund')
            return httpx.Response(200,json=body,request=httpx.Request('POST',url))
    monkeypatch.setattr(refunds.httpx,'Client',FakeClient)
    monkeypatch.setattr(refunds.vnpay,'server_ip',lambda:'127.0.0.1')
    return calls


def test_signed_refund_is_once_and_keeps_original_payment(client,headers,paid,monkeypatch,session_factory):
    row,body=paid;calls=provider(monkeypatch,signed(row))
    for _ in range(2):
        response=client.post('/internal/payments/refunds',headers=headers,json=body)
        assert response.status_code==200 and response.json()['status']=='SUCCEEDED'
    assert len(calls)==1
    fields=('vnp_RequestId','vnp_Version','vnp_Command','vnp_TmnCode','vnp_TransactionType','vnp_TxnRef','vnp_Amount','vnp_TransactionNo','vnp_TransactionDate','vnp_CreateBy','vnp_CreateDate','vnp_IpAddr','vnp_OrderInfo')
    expected=hmac.new(SECRET.encode(),'|'.join(calls[0][k] for k in fields).encode(),hashlib.sha512).hexdigest()
    assert calls[0]['vnp_SecureHash']==expected
    with session_factory() as db:
        assert db.query(Refund).count()==1
        assert db.get(Payment,UUID(row['id'])).status=='SUCCEEDED'
        assert db.get(PaymentSession,UUID(row['id'])).provider_transaction_id=='987654321'


@pytest.mark.parametrize('mode',['unsigned99','pending','timeout','tampered','wrong_reference','failed'])
def test_uncertain_or_failed_refund_never_rewrites_paid_ledger_or_resubmits(mode,client,headers,paid,monkeypatch,session_factory):
    row,body=paid;result=signed(row)
    if mode=='unsigned99':result={'vnp_ResponseCode':'99','vnp_Message':'Unexpected error'}
    if mode=='pending':result=signed(row,vnp_TransactionStatus='05')
    if mode=='tampered':result['vnp_Amount']='1'
    if mode=='wrong_reference':result=signed(row,vnp_TxnRef=uuid4().hex)
    if mode=='failed':result=signed(row,vnp_TransactionStatus='09')
    calls=provider(monkeypatch,result,timeout=mode=='timeout')
    expected='FAILED' if mode=='failed' else 'PENDING'
    for _ in range(2):
        response=client.post('/internal/payments/refunds',headers=headers,json=body)
        assert response.status_code==200 and response.json()['status']==expected
    read=client.get('/internal/payments/refunds/'+body['id'],headers=headers,params={'customer_id':row['customer_id']})
    assert read.status_code==200 and read.json()['status']==expected
    assert len(calls)==1
    with session_factory() as db:assert db.get(Payment,UUID(row['id'])).status=='SUCCEEDED'


def test_refund_auth_and_binding_cannot_be_forged(client,headers,paid,monkeypatch,session_factory):
    row,body=paid;calls=provider(monkeypatch,signed(row))
    assert client.post('/internal/payments/refunds',json=body).status_code==401
    for change in ({'amount':'1.00'},{'payment_id':str(uuid4())},{'customer_id':str(uuid4())}):
        assert client.post('/internal/payments/refunds',headers=headers,json={**body,**change}).status_code==409
    assert not calls
    with session_factory() as db:assert db.query(Refund).count()==0
