from uuid import uuid4
import pytest
from app.models import Product,InventoryReservation


def product(client,**fields):
    response=client.post("/products",json={"name":"Lifecycle","price":"185000","stock":5,**fields})
    assert response.status_code==201,response.text
    return response.json()


def test_sku_is_normalized_unique_and_survives_archive(client,test_session_factory):
    item=product(client,sku=" mug-001 ")
    assert item["sku"]=="MUG-001"
    assert client.post("/products",json={"name":"Other","price":"10","sku":"mug-001"}).status_code==409
    assert client.delete(f"/products/{item['id']}").status_code==204
    assert client.get('/products').json()==[]
    assert client.get('/products/search?q=Lifecycle').json()==[]
    assert client.get(f"/products/{item['id']}").json()['is_active'] is False
    assert client.get('/products/admin/list').json()[0]['sku']=='MUG-001'
    with test_session_factory() as db:assert db.get(Product,item['id']).stock==5
    response=client.patch(f"/products/{item['id']}",json={"is_active":True})
    assert response.status_code==200 and len(client.get('/products').json())==1


@pytest.mark.parametrize('sku',["ab","bad sku","<script>","x"*41])
def test_bad_sku_is_rejected(client,sku):
    assert client.post('/products',json={'name':'Bad','price':'100','sku':sku}).status_code==422


def test_archived_product_cannot_get_new_hold_but_existing_purchase_can_finish(client,test_session_factory):
    item=product(client);oid=uuid4()
    payload={'order_id':str(oid),'items':[{'product_id':item['id'],'quantity':2}]}
    assert client.post('/internal/stock/reservations',json=payload).status_code==201
    assert client.delete(f"/products/{item['id']}").status_code==204
    other={**payload,'order_id':str(uuid4())}
    assert client.post('/internal/stock/reservations',json=other).status_code==409
    assert client.post(f'/internal/stock/reservations/{oid}/commit').status_code==200
    for _ in range(2):
        returned=client.post(f'/internal/stock/reservations/{oid}/return')
        assert returned.status_code==200 and returned.json()['status']=='RETURNED'
    with test_session_factory() as db:
        assert db.get(Product,item['id']).stock==5
        assert db.get(InventoryReservation,oid).status=='RETURNED'
    assert client.post(f'/internal/stock/reservations/{oid}/commit').status_code==409
    assert client.post(f'/internal/stock/reservations/{oid}/release').status_code==409
    assert client.get(f"/products/{item['id']}").json()['stock']==5


def test_return_cannot_release_an_unpaid_hold(client):
    item=product(client);oid=uuid4()
    client.post('/internal/stock/reservations',json={'order_id':str(oid),'items':[{'product_id':item['id'],'quantity':1}]})
    assert client.post(f'/internal/stock/reservations/{oid}/return').status_code==409
    assert client.get(f"/products/{item['id']}").json()['stock']==4
    assert client.post('/internal/stock/consume',json={'product_id':item['id'],'quantity':1}).status_code==404


def test_partial_return_records_only_saleable_quantity_and_rejects_changes(client):
    first = product(client)
    second = product(client)
    order_id = uuid4()
    items = [{"product_id": item["id"], "quantity": 2} for item in [first, second]]
    path = f"/internal/stock/reservations/{order_id}"
    assert client.post("/internal/stock/reservations", json={"order_id": str(order_id), "items": items}).status_code == 201
    assert client.post(path + "/commit").status_code == 200
    partial = [{"product_id": first["id"], "quantity": 1}]
    for _ in range(2):
        response = client.post(path + "/return", json={"items": partial})
        assert response.status_code == 200
        assert response.json()["items"] == items
        assert response.json()["restocked_items"] == partial
    assert client.post(path + "/return", json={"items": items}).status_code == 409
    assert client.get(f"/products/{first['id']}").json()["stock"] == 4
    assert client.get(f"/products/{second['id']}").json()["stock"] == 3
