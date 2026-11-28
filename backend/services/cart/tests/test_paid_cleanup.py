from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import select

from app.models import CartCompletion, CartItem
from testsupport.security import authorization

INTERNAL={'X-Internal-Token':'test-internal-token'}


def put(client,customer,quantity):
    response=client.put('/cart/items/1',headers=authorization(customer),json={'quantity':quantity})
    assert response.status_code==200,response.text


def snapshot(client,customer):
    line=client.get(f'/internal/carts/{customer}',headers=INTERNAL).json()['items'][0]
    return {key:line[key] for key in ('product_id','quantity','generation','added_through')}


def complete(client,customer,payload):
    return client.post(f'/internal/carts/{customer}/complete-checkout',headers=INTERNAL,json=payload)


def quantity(client,customer):
    items=client.get('/cart',headers=authorization(customer)).json()['items']
    return sum(item['quantity'] for item in items)


def test_paid_cleanup_is_atomic_idempotent_and_rejects_changed_payload(client,customer_id,db_session):
    put(client,customer_id,2);line=snapshot(client,customer_id)
    payload={'order_id':str(uuid4()),'items':[line]}
    result=complete(client,customer_id,payload)
    assert result.status_code==200 and result.json()['removed_items']==[{'product_id':1,'quantity':2}]
    assert quantity(client,customer_id)==0
    put(client,customer_id,1)
    assert complete(client,customer_id,payload).json()==result.json()
    assert quantity(client,customer_id)==1
    assert complete(client,customer_id,{**payload,'items':[{**line,'quantity':1}]}).status_code==409
    assert len(list(db_session.scalars(select(CartCompletion))))==1


def test_preserves_units_added_after_checkout_and_overlapping_snapshot(client,customer_id):
    put(client,customer_id,2);line=snapshot(client,customer_id)
    put(client,customer_id,5)
    first=complete(client,customer_id,{'order_id':str(uuid4()),'items':[line]})
    assert first.json()['removed_items'][0]['quantity']==2 and quantity(client,customer_id)==3
    second=complete(client,customer_id,{'order_id':str(uuid4()),'items':[line]})
    assert second.json()['removed_items']==[] and quantity(client,customer_id)==3


def test_removed_then_added_units_are_not_mistaken_for_original_units(client,customer_id):
    put(client,customer_id,3);line=snapshot(client,customer_id)
    put(client,customer_id,1);put(client,customer_id,4)
    result=complete(client,customer_id,{'order_id':str(uuid4()),'items':[line]})
    assert result.json()['removed_items']==[{'product_id':1,'quantity':1}]
    assert quantity(client,customer_id)==3


def test_delete_readd_creates_new_generation_and_preserves_new_cart(client,customer_id):
    put(client,customer_id,2);line=snapshot(client,customer_id)
    assert client.delete('/cart/items/1',headers=authorization(customer_id)).status_code==204
    put(client,customer_id,3)
    assert snapshot(client,customer_id)['generation']!=line['generation']
    assert complete(client,customer_id,{'order_id':str(uuid4()),'items':[line]}).json()['removed_items']==[]
    assert quantity(client,customer_id)==3


def test_legacy_reconciliation_only_touches_unchanged_preorder_lines(client,customer_id,db_session):
    put(client,customer_id,3)
    cutoff=datetime.now(timezone.utc)+timedelta(seconds=1)
    payload={'order_id':str(uuid4()),'items':[{'product_id':1,'quantity':1}],'legacy_before':cutoff.isoformat()}
    assert complete(client,customer_id,payload).json()['removed_items']==[{'product_id':1,'quantity':1}]
    assert quantity(client,customer_id)==2
    with db_session.begin():
        item=db_session.get(CartItem,(customer_id,1));item.updated_at=cutoff+timedelta(seconds=2)
    result=complete(client,customer_id,{**payload,'order_id':str(uuid4())})
    assert result.json()['removed_items']==[] and quantity(client,customer_id)==2


def test_cleanup_requires_internal_auth_and_complete_snapshot(client,customer_id):
    path=f'/internal/carts/{customer_id}/complete-checkout'
    payload={'order_id':str(uuid4()),'items':[{'product_id':1,'quantity':1}]}
    assert client.post(path,headers=authorization(customer_id),json=payload).status_code==401
    assert client.post(path,headers=INTERNAL,json=payload).status_code==422
