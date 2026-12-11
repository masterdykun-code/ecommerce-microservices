"""Isolated migration and concurrency checks; never touches live rows or external providers."""

from postgres_checks import run_check

PRELUDE = r"""
import os,sys,json,re,time,threading
from datetime import datetime,timedelta,timezone
from decimal import Decimal
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
from sqlalchemy import create_engine,text,select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from alembic.config import Config
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
name=sys.argv[1]
assert re.fullmatch(r"commerce_verify_[a-f0-9]{32}",name)
url=make_url(os.environ['DATABASE_URL']).set(database=name)
os.environ['DATABASE_URL']=url.render_as_string(hide_password=False)
os.environ['ORDER_EMAIL_ENABLED']='true'
os.environ['PAYMENT_PROVIDER']='vnpay_sandbox'
os.environ['VNPAY_TMN_CODE']='TESTSHOP'
os.environ['VNPAY_HASH_SECRET']='isolated-refund-secret-only'
os.environ['VNPAY_RETURN_URL']='http://localhost:8080/thanh-toan/ket-qua'
engine=create_engine(url)
factory=sessionmaker(bind=engine,autoflush=False,expire_on_commit=False)
config=Config('alembic.ini')
"""

PRODUCT = r"""
command.upgrade(config,'0005_admin_audit')
with engine.begin() as c:c.execute(text("INSERT INTO products (name,price,stock) VALUES ('Legacy',10000,5)"))
command.upgrade(config,'head')
from app.database import Base
from app.models import Product
from app.routers import reserve_stock,commit_stock_reservation,return_stock
from app.schemas import StockReservationCreate
from fastapi import Response,HTTPException
with factory() as db:
    old=db.get(Product,1)
    assert old.name=='Legacy' and old.stock==5 and old.price==10000 and old.sku=='MOC-000001' and old.is_active
    oid=uuid4()
    reserve_stock(StockReservationCreate(order_id=oid,items=[{'product_id':1,'quantity':2}]),Response(),session=db)
    commit_stock_reservation(oid,session=db)
def restock(_):
    with factory() as db:return return_stock(oid,session=db)['status']
with ThreadPoolExecutor(max_workers=8) as pool:states=list(pool.map(restock,range(8)))
assert states==['RETURNED']*8
with factory() as db:assert db.get(Product,1).stock==5
with engine.connect() as c:assert compare_metadata(MigrationContext.configure(c),Base.metadata)==[]
print(json.dumps({'service':'product','migration_preserves_stock_price':True,'concurrent_returns':8,'stock_restocked_once':True,'metadata_diff':0}))
engine.dispose()
"""

PAYMENT = r"""
command.upgrade(config,'0002_vnpay_sessions')
oid,cid,pid,actor,rid=uuid4(),uuid4(),uuid4(),uuid4(),uuid4()
with engine.begin() as c:
    c.execute(text("INSERT INTO payments (id,order_id,customer_id,idempotency_key,amount,currency,status) VALUES (:id,:oid,:cid,:key,10000,'VND','SUCCEEDED')"),{'id':pid,'oid':oid,'cid':cid,'key':'vnpay:'+oid.hex})
    c.execute(text("INSERT INTO payment_sessions (id,order_id,customer_id,amount,currency,status,client_ip,provider_transaction_id,response_code,created_at,expires_at) VALUES (:id,:oid,:cid,10000,'VND','SUCCEEDED','127.0.0.1','12345','00',now(),now()+interval '15 minutes')"),{'id':pid,'oid':oid,'cid':cid})
command.upgrade(config,'head')
from app.database import Base
from app.models import Payment,Refund
from app.refund_history import list_refunds
from app.main import app
with factory() as db:
    db.add(Refund(id=rid,order_id=oid,payment_id=pid,customer_id=cid,actor_id=actor,amount=10000,currency='VND',reason='Historical pending provider request',provider='vnpay_sandbox',status='PENDING',provider_request_id=uuid4().hex,last_error='REFUND_SERVICE_UNAVAILABLE'))
    db.commit()
    history=list_refunds(offset=0,limit=20,db=db)
    assert len(history)==1 and history[0]['status']=='PENDING'
    assert db.get(Payment,pid).status=='SUCCEEDED' and db.get(Payment,pid).amount==10000
assert '/internal/payments/refunds' not in app.openapi()['paths']
with engine.connect() as c:assert compare_metadata(MigrationContext.configure(c),Base.metadata)==[]
print(json.dumps({'service':'payment','legacy_payment_and_refund_preserved':True,'provider_refund_routes_retired':True,'real_refunds':0,'metadata_diff':0}))
engine.dispose()
"""

ORDER = r"""
command.upgrade(config,'0007_notifications_reconcile')
oid,cid,pid,rid,actor,old_refund_id=uuid4(),uuid4(),uuid4(),uuid4(),uuid4(),uuid4()
with engine.begin() as c:
    c.execute(text("INSERT INTO orders (id,customer_id,idempotency_key,status,total_amount,subtotal_amount,discount_amount,currency,payment_id,payment_status,cart_cleanup_status) VALUES (:id,:cid,:key,'PAID',10000,10000,0,'VND',:pid,'SUCCEEDED','APPLIED')"),{'id':oid,'cid':cid,'key':str(uuid4()),'pid':pid})
command.upgrade(config,'0008_commerce_operations')
with engine.begin() as c:
    c.execute(text("INSERT INTO return_requests (id,order_id,customer_id,kind,reason,status,amount,reviewed_by,stock_returned,refund_id,last_error) VALUES (:id,:oid,:cid,'CANCEL','Approved cancellation','REFUND_PENDING',10000,:actor,false,:ref,'REFUND_SERVICE_UNAVAILABLE')"),{'id':rid,'oid':oid,'cid':cid,'actor':actor,'ref':old_refund_id})
command.upgrade(config,'head')
from app.database import Base
from app.models import Order,OrderItem,ReturnRequest,NotificationOutbox
from app.returns import handle_return,ReturnAction
from commerce_security import Principal
from fastapi import HTTPException
with factory() as db:
    old=db.get(Order,oid);claim=db.get(ReturnRequest,rid)
    assert old.total_amount==10000 and old.shipping_fee==0 and old.payment_id==pid
    assert claim.status=='REFUND_PENDING' and claim.refund_id==old_refund_id and claim.refund_method is None
    db.add(OrderItem(order_id=oid,product_id=1,product_name='Legacy',quantity=1,unit_price=10000));db.commit()
lock=threading.Lock();stock_calls=[]
class Client:
    def return_stock(self,order,items):
        assert items==[{'product_id':1,'quantity':1}]
        with lock:stock_calls.append(order.id)
        time.sleep(.03)
payload=ReturnAction(action='refund',expected_status='REFUND_PENDING',note='Handled manually outside application',confirmed=True)
def action(_):
    with factory() as db:
        try:return handle_return(rid,payload,Principal(actor,'admin'),db,Client())['status']
        except HTTPException as error:return error.status_code
with ThreadPoolExecutor(max_workers=8) as pool:responses=list(pool.map(action,range(8)))
assert responses.count('REFUNDED')==1 and responses.count(409)==7 and not stock_calls
restock=ReturnAction(action='restock',expected_status='REFUNDED',note='Confirmed unsent stock')
def apply_stock(_):
    with factory() as db:
        try:return handle_return(rid,restock,Principal(actor,'admin'),db,Client())['restock_status']
        except HTTPException as error:return error.status_code
with ThreadPoolExecutor(max_workers=8) as pool:stock_responses=list(pool.map(apply_stock,range(8)))
assert 'APPLIED' in stock_responses and all(result in ('APPLIED',409) for result in stock_responses)
assert stock_calls==[oid]
with factory() as db:
    claim=db.get(ReturnRequest,rid)
    assert db.get(Order,oid).status=='PAID' and claim.status=='REFUNDED'
    assert claim.refund_method=='MANUAL' and claim.refund_confirmed_by==actor and claim.refund_id==old_refund_id
    assert db.query(NotificationOutbox).filter(NotificationOutbox.kind=='REFUND_SUCCEEDED').count()==1
with engine.connect() as c:assert compare_metadata(MigrationContext.configure(c),Base.metadata)==[]
print(json.dumps({'service':'order','legacy_total_and_provider_reference_preserved':True,'concurrent_manual_confirmations':8,'restocks':1,'success_notifications':1,'real_emails':0,'metadata_diff':0}))
engine.dispose()
"""

AUTH = r"""
command.upgrade(config,'0006_phone_change_email')
uid=uuid4()
with engine.begin() as c:c.execute(text("INSERT INTO users (id,email,password_hash) VALUES (:id,'preserved@example.test','not-a-real-hash')"),{'id':uid})
command.upgrade(config,'head')
from app.database import Base
from app.models import User
with factory() as db:assert db.get(User,uid).email=='preserved@example.test'
with engine.connect() as c:assert compare_metadata(MigrationContext.configure(c),Base.metadata)==[]
print(json.dumps({'service':'auth','user_preserved':True,'metadata_diff':0}))
engine.dispose()
"""

if __name__ == "__main__":
    for service, source in [
        ("product", PRODUCT),
        ("payment", PAYMENT),
        ("order", ORDER),
        ("auth", AUTH),
    ]:
        # Repeat commit/network/continuation contention; a single schedule can miss deadlocks.
        for _ in range(3 if service == "order" else 1):
            run_check(service, PRELUDE + source, fresh_container=True)
