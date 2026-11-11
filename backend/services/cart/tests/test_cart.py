import httpx
import pytest
from fastapi import HTTPException

from app.catalog import CatalogClient
from app.models import CartItem
from testsupport.security import authorization


def headers(customer_id):
    return authorization(customer_id)


def test_set_cart_item_and_repeat_is_idempotent(client, db_session, customer_id):
    response = client.put(
        "/cart/items/1", headers=headers(customer_id), json={"quantity": 3}
    )
    assert response.status_code == 200
    assert response.json()["product_id"] == 1
    assert response.json()["quantity"] == 3

    repeated = client.put(
        "/cart/items/1", headers=headers(customer_id), json={"quantity": 3}
    )
    assert repeated.status_code == 200
    assert repeated.json()["quantity"] == 3

    stored = db_session.get(CartItem, (customer_id, 1))
    assert stored is not None
    assert stored.quantity == 3


def test_set_item_rejects_quantity_above_catalog_stock(client, db_session, customer_id):
    response = client.put(
        "/cart/items/1", headers=headers(customer_id), json={"quantity": 6}
    )
    assert response.status_code == 409
    assert db_session.get(CartItem, (customer_id, 1)) is None


def test_set_item_rejects_out_of_stock_or_missing_product(client, db_session, customer_id):
    out_of_stock = client.put(
        "/cart/items/2", headers=headers(customer_id), json={"quantity": 1}
    )
    missing = client.put(
        "/cart/items/999", headers=headers(customer_id), json={"quantity": 1}
    )

    assert out_of_stock.status_code == 409
    assert missing.status_code == 404
    assert db_session.query(CartItem).count() == 0


def test_cart_is_isolated_by_customer_and_can_be_cleared(
    client, customer_id, other_customer_id
):
    for owner in (customer_id, other_customer_id):
        response = client.put(
            "/cart/items/1", headers=headers(owner), json={"quantity": 2}
        )
        assert response.status_code == 200

    cleared = client.delete("/cart", headers=headers(customer_id))
    assert cleared.status_code == 204
    own_cart = client.get("/cart", headers=headers(customer_id))
    other_cart = client.get("/cart", headers=headers(other_customer_id))
    assert own_cart.status_code == 200 and own_cart.json()["items"] == []
    assert len(other_cart.json()["items"]) == 1


def test_remove_item_and_missing_item(client, customer_id):
    created = client.put(
        "/cart/items/1", headers=headers(customer_id), json={"quantity": 1}
    )
    assert created.status_code == 200
    removed = client.delete("/cart/items/1", headers=headers(customer_id))
    missing = client.delete("/cart/items/1", headers=headers(customer_id))
    assert removed.status_code == 204
    assert missing.status_code == 404


def test_invalid_quantity_and_missing_identity_are_rejected(client, customer_id):
    invalid = client.put(
        "/cart/items/1", headers=headers(customer_id), json={"quantity": 0}
    )
    no_identity = client.get("/cart")
    assert invalid.status_code == 422
    assert no_identity.status_code == 401


def test_health_checks_database(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_product_service_timeout_becomes_service_unavailable(monkeypatch):
    def timeout(*args, **kwargs):
        raise httpx.TimeoutException("catalog timeout")

    monkeypatch.setattr("app.catalog.httpx.get", timeout)
    with pytest.raises(HTTPException) as error:
        CatalogClient().get_product(1)
    assert error.value.status_code == 503


def test_spoofed_user_header_cannot_access_another_cart(client, customer_id, other_customer_id, db_session):
    fake = {**headers(customer_id), "X-User-ID": str(other_customer_id)}
    assert client.put("/cart/items/1", headers=fake, json={"quantity": 1}).status_code == 200
    cart = client.get("/cart", headers=fake)
    assert cart.json()["customer_id"] == str(customer_id)
    assert db_session.get(CartItem, (customer_id, 1)) is not None
    assert db_session.get(CartItem, (other_customer_id, 1)) is None
    assert client.get("/cart", headers={"X-User-ID": str(customer_id)}).status_code == 401


def test_internal_cart_requires_internal_token(client, customer_id):
    path = f"/internal/carts/{customer_id}"
    assert client.get(path, headers=headers(customer_id)).status_code == 401
    response = client.get(path, headers={"X-Internal-Token": "test-internal-token"})
    assert response.status_code == 200 and response.json()["customer_id"] == str(customer_id)
