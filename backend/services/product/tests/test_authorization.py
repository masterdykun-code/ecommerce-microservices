from uuid import uuid4

import pytest

from testsupport.security import authorization


@pytest.mark.parametrize("method,path,body", [
    ("POST", "/products", {"name": "Forbidden", "price": "1.00", "stock": 1}),
    ("PUT", "/products/1", {"name": "Forbidden", "price": "1.00", "stock": 1}),
    ("PATCH", "/products/1", {"name": "Forbidden"}),
    ("PATCH", "/products/1/stock", {"stock": 100}),
    ("DELETE", "/products/1", None),
])
def test_customer_cannot_mutate_products(method, path, body, client):
    response = client.request(method, path, headers=authorization(uuid4()), json=body)
    assert response.status_code == 403


def test_browsing_is_public_but_spoofed_admin_header_does_not_allow_writes(client):
    client.headers.pop("Authorization")
    assert client.get("/products").status_code == 200
    response = client.post("/products", headers={"X-Role": "admin", "X-User-ID": str(uuid4())},
                           json={"name": "Spoofed", "price": "1.00", "stock": 1})
    assert response.status_code == 401


@pytest.mark.parametrize("path,body", [
    ("/internal/stock/consume", {"product_id": 1, "quantity": 1}),
    ("/internal/stock/reservations", {"order_id": str(uuid4()), "items": [{"product_id": 1, "quantity": 1}]}),
    (f"/internal/stock/reservations/{uuid4()}/commit", None),
    (f"/internal/stock/reservations/{uuid4()}/release", None),
])
def test_admin_bearer_does_not_replace_internal_token(path, body, client):
    client.headers.pop("X-Internal-Token")
    response = client.post(path, headers={"Idempotency-Key": "test"}, json=body)
    assert response.status_code == 401
