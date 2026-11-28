"""Actual PostgreSQL row locks, receipt retries and cart unit boundaries in a disposable DB."""
from postgres_checks import run_check
SOURCE = r"""
from concurrent.futures import ThreadPoolExecutor
import os, sys, threading
from uuid import uuid4
from sqlalchemy import create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from app.database import Base
from app.models import CartItem, CartCompletion
from app.completion import complete_checkout
from app.schemas import CartCompletionRequest

engine=create_engine(make_url(os.environ['DATABASE_URL']).set(database=sys.argv[1]))
factory=sessionmaker(bind=engine,autoflush=False,expire_on_commit=False)
Base.metadata.create_all(engine)
customer,generation,order_id=uuid4(),uuid4(),uuid4()
payload=CartCompletionRequest(order_id=order_id,items=[{'product_id':1,'quantity':2,'generation':generation,'added_through':2}])
try:
    with factory() as db:
        db.add(CartItem(customer_id=customer,product_id=1,quantity=5,generation=generation,added_total=5,removed_total=0));db.commit()
    barrier=threading.Barrier(2)
    def consume(_):
        with factory() as db:
            barrier.wait(timeout=10)
            return complete_checkout(customer,payload,db)
    with ThreadPoolExecutor(max_workers=2) as executor:results=list(executor.map(consume,range(2)))
    assert results[0]==results[1] and results[0]['removed_items']==[{'product_id':1,'quantity':2}]
    with factory() as db:
        item=db.get(CartItem,(customer,1))
        assert item.quantity==3 and item.added_total==5 and item.removed_total==2
        assert len(list(db.scalars(select(CartCompletion))))==1
        assert complete_checkout(customer,payload,db)==results[0]
    with factory() as db:
        overlapping=payload.model_copy(update={'order_id':uuid4()})
        assert complete_checkout(customer,overlapping,db)['removed_items']==[]
        assert db.get(CartItem,(customer,1)).quantity==3
    with factory() as db:
        item=db.get(CartItem,(customer,1));db.delete(item);db.commit()
        db.add(CartItem(customer_id=customer,product_id=1,quantity=4));db.commit()
        new_order=payload.model_copy(update={'order_id':uuid4()})
        assert complete_checkout(customer,new_order,db)['removed_items']==[]
        assert db.get(CartItem,(customer,1)).quantity==4
    print('PASS PostgreSQL: simultaneous cleanup requests remove only two purchased units, persist one receipt and preserve three later-added units.')
    print('PASS PostgreSQL: replay, overlapping snapshots and delete/re-add preserve the actual new cart quantities.')
finally:engine.dispose()
"""
if __name__=='__main__':run_check('cart',SOURCE)
