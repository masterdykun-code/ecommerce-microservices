"""Verify retry backoff cannot starve ready orders in a real temporary PostgreSQL DB."""
from postgres_checks import run_check
SOURCE = r"""
import os,sys
from datetime import datetime,timezone,timedelta
from types import SimpleNamespace
from uuid import uuid4
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from app.database import Base
from app.models import Order
from app import worker
engine=create_engine(make_url(os.environ['DATABASE_URL']).set(database=sys.argv[1]))
factory=sessionmaker(bind=engine,expire_on_commit=False)
Base.metadata.create_all(engine)
try:
    older=datetime(2026,1,1,tzinfo=timezone.utc)
    with factory() as db:
        orders=[Order(customer_id=uuid4(),idempotency_key='deferred-'+str(n),status='CHECKOUT_PENDING',subtotal_amount=1,total_amount=1,updated_at=older) for n in range(100)]
        ready=Order(customer_id=uuid4(),idempotency_key='new-ready-order',status='CHECKOUT_PENDING',subtotal_amount=1,total_amount=1,updated_at=older+timedelta(seconds=1))
        db.add_all([*orders,ready]);db.flush()
        ids=[o.id for o in orders];ready_id=ready.id;db.commit()
    schedule=worker.RetrySchedule(clock=lambda:0)
    for oid in ids:schedule.failed(oid)
    visited=[]
    def recover(db,client,oid,customer):
        visited.append(oid)
        order=db.get(Order,oid);order.status='CANCELLED';order.cart_cleanup_status='NOT_REQUIRED';db.commit()
        return SimpleNamespace(status='CANCELLED',cart_cleanup_status='NOT_REQUIRED')
    worker.reconcile_order=recover
    assert worker.run_once(factory,object(),retries=schedule)==1
    assert visited==[ready_id]
    with factory() as db:
        assert db.get(Order,ready_id).status=='CANCELLED'
        assert all(db.get(Order,oid).status=='CHECKOUT_PENDING' for oid in ids)
    print('PASS PostgreSQL: 100 deferred retries do not hide a newer ready order; only the ready order was processed and persisted.')
finally:engine.dispose()
"""
if __name__=='__main__':run_check('order',SOURCE)
