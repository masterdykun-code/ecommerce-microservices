import io
from uuid import uuid4

from PIL import Image
from sqlalchemy import select

from app.models import StockAdjustment


def test_stale_admin_stock_snapshot_cannot_restore_reserved_units(client, db_session):
    product = client.post("/products", json={"name": "Stock test", "price": "100", "stock": 10}).json()
    order_id = str(uuid4())
    reserved = client.post("/internal/stock/reservations", json={"order_id": order_id, "items": [{"product_id": product["id"], "quantity": 2}]})
    assert reserved.status_code == 201
    path = f"/products/{product['id']}"
    assert client.get(path).json()["stock"] == 8
    stale = client.patch(path, json={"description": "Changed", "stock": 10, "expected_stock_version": product["stock_version"]})
    assert stale.status_code == 409
    assert client.patch(path, json={"description": "Changed"}).status_code == 200
    current = client.get(path).json()
    assert current["stock"] == 8 and current["description"] == "Changed"
    assert client.patch(path, json={"stock": 10}).status_code == 422
    adjusted = client.patch(path+"/stock", json={"stock": 9, "expected_stock_version": current["stock_version"]})
    assert adjusted.status_code == 200 and adjusted.json()["stock"] == 9
    audit = db_session.scalar(select(StockAdjustment))
    assert audit.before == 8 and audit.after == 9 and audit.actor_id is not None


def test_upload_validates_actual_image_and_is_retrievable(client, tmp_path, monkeypatch):
    monkeypatch.setenv("MEDIA_ROOT", str(tmp_path))
    stream = io.BytesIO(); Image.new("RGB", (20,20), "green").save(stream, format="PNG")
    uploaded = client.post("/products/media", files={"file": ("../../test.png", stream.getvalue(), "image/png")})
    assert uploaded.status_code == 201
    url = uploaded.json()["image_url"]
    retrieved = client.get(url)
    assert retrieved.status_code == 200 and retrieved.headers["content-type"] == "image/webp"
    assert Image.open(io.BytesIO(retrieved.content)).size == (20,20)
    assert len(list(tmp_path.iterdir())) == 1
    assert client.post("/products/media", files={"file": ("fake.png", b"<svg onload='alert(1)'/>", "image/png")}).status_code == 422
    assert client.post("/products/media", files={"file": ("large.jpg", b"0"*(5*1024*1024+1), "image/jpeg")}).status_code == 413
    assert client.get('/products/media/not-a-generated-image.webp').status_code == 404


def test_admin_audit_retains_deleted_target_and_hides_from_customer(client, test_session_factory):
    from fastapi.testclient import TestClient
    from app.main import app
    from testsupport.security import authorization
    product = client.post('/products',json={'name':'Audited product','price':'100','stock':1}).json()
    assert client.delete(f"/products/{product['id']}").status_code == 204
    history = client.get('/products/admin/audit').json()
    assert {item['action'] for item in history} == {'PRODUCT_CREATED','PRODUCT_ARCHIVED'}
    assert all(item['target_id'] == str(product['id']) for item in history)
    assert client.get('/products/admin/audit',headers=authorization(uuid4())).status_code == 403
