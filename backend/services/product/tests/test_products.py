from sqlalchemy.exc import SQLAlchemyError
from uuid import uuid4

from app.database import get_session
from app.main import app
from app.models import InventoryMovement, Product


def create_product(client, **overrides):
    payload = {
        "name": "Mechanical Keyboard",
        "description": "Compact keyboard",
        "price": "89.90",
        "stock": 10,
    }
    payload.update(overrides)
    return client.post("/products", json=payload)


def reserve_inventory(client, order_id, items):
    return client.post(
        "/internal/stock/reservations",
        json={"order_id": str(order_id), "items": items},
    )


def test_create_list_search_and_get_product(client):
    created = create_product(client)
    assert created.status_code == 201
    product = created.json()
    assert product["name"] == "Mechanical Keyboard"
    assert product["price"] == "89.90"
    assert product["stock"] == 10

    listed = client.get("/products")
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    searched = client.get("/products/search", params={"q": "keyboard"})
    assert searched.status_code == 200
    assert searched.json()[0]["id"] == product["id"]
    assert client.get(f"/products/{product['id']}").json()["name"] == "Mechanical Keyboard"


def test_search_query_parameter_and_pagination(client):
    create_product(client, name="Blue Mug")
    create_product(client, name="Red Mug")
    create_product(client, name="Desk Lamp")

    result = client.get("/products", params={"search": "mug", "offset": 1, "limit": 1})
    assert result.status_code == 200
    assert len(result.json()) == 1
    assert "Mug" in result.json()[0]["name"]


def test_create_rejects_invalid_price_and_negative_stock(client):
    assert create_product(client, price="0").status_code == 422
    assert create_product(client, price="-1").status_code == 422
    assert create_product(client, stock=-1).status_code == 422


def test_update_and_stock_management_reject_negative_inventory(client):
    product = create_product(client).json()
    product_id = product["id"]

    updated = client.patch(f"/products/{product_id}", json={"name": "Updated Keyboard", "price": "99.00"})
    assert updated.status_code == 200
    assert updated.json()["name"] == "Updated Keyboard"
    assert updated.json()["price"] == "99.00"

    assert client.patch(f"/products/{product_id}/stock", json={"stock": 0, "expected_stock_version": product["stock_version"]}).json()["stock"] == 0
    assert client.patch(f"/products/{product_id}/stock", json={"stock": -1}).status_code == 422
    assert client.patch(f"/products/{product_id}", json={"stock": -1}).status_code == 422

    replaced = client.put(
        f"/products/{product_id}",
        json={"name": "Replacement", "description": None, "price": "10.00", "stock": 3, "expected_stock_version": 1},
    )
    assert replaced.status_code == 200
    assert replaced.json()["name"] == "Replacement"
    assert replaced.json()["stock"] == 3


def test_update_rejects_empty_patch_and_missing_product(client):
    product = create_product(client).json()
    assert client.patch(f"/products/{product['id']}", json={}).status_code == 422
    assert client.patch("/products/999", json={"stock": 2, "expected_stock_version": 0}).status_code == 404


def test_internal_stock_consumption_is_atomic_and_never_negative(client, db_session):
    product = create_product(client, stock=2).json()
    product_id = product["id"]

    consumed = client.post(
        "/internal/stock/consume",
        json={"product_id": product_id, "quantity": 2},
        headers={"Idempotency-Key": "order-line-1"},
    )
    assert consumed.status_code == 200
    assert consumed.json()["stock"] == 0
    assert db_session.get(Product, product_id).stock == 0
    assert db_session.get(InventoryMovement, "order-line-1").quantity == 2

    repeated = client.post(
        "/internal/stock/consume",
        json={"product_id": product_id, "quantity": 2},
        headers={"Idempotency-Key": "order-line-1"},
    )
    assert repeated.status_code == 200
    assert repeated.json()["stock"] == 0

    reused_key = client.post(
        "/internal/stock/consume",
        json={"product_id": product_id, "quantity": 1},
        headers={"Idempotency-Key": "order-line-1"},
    )
    assert reused_key.status_code == 409

    insufficient = client.post(
        "/internal/stock/consume",
        json={"product_id": product_id, "quantity": 1},
        headers={"Idempotency-Key": "order-line-2"},
    )
    assert insufficient.status_code == 409
    assert client.get(f"/products/{product_id}").json()["stock"] == 0
    assert db_session.get(Product, product_id).stock == 0
    assert db_session.get(InventoryMovement, "order-line-2") is None

    assert client.post(
        "/internal/stock/consume",
        json={"product_id": 999, "quantity": 1},
        headers={"Idempotency-Key": "order-line-3"},
    ).status_code == 404
    assert client.post(
        "/internal/stock/consume",
        json={"product_id": product_id, "quantity": 0},
        headers={"Idempotency-Key": "order-line-4"},
    ).status_code == 422


def test_stock_reservation_commit_is_idempotent(client, db_session):
    product = create_product(client, stock=5).json()
    order_id = uuid4()
    items = [
        {"product_id": product["id"], "quantity": 1},
        {"product_id": product["id"], "quantity": 1},
    ]

    reserved = reserve_inventory(client, order_id, items)
    assert reserved.status_code == 201
    assert reserved.json()["status"] == "RESERVED"
    assert reserved.json()["items"] == [{"product_id": product["id"], "quantity": 2}]
    assert client.get(f"/products/{product['id']}").json()["stock"] == 3

    replayed = reserve_inventory(client, order_id, items)
    assert replayed.status_code == 200
    assert replayed.json()["status"] == "RESERVED"
    assert client.get(f"/products/{product['id']}").json()["stock"] == 3

    different_payload = reserve_inventory(
        client, order_id, [{"product_id": product["id"], "quantity": 1}]
    )
    assert different_payload.status_code == 409

    committed = client.post(f"/internal/stock/reservations/{order_id}/commit")
    assert committed.status_code == 200
    assert committed.json()["status"] == "COMMITTED"
    assert client.post(f"/internal/stock/reservations/{order_id}/commit").json()["status"] == "COMMITTED"
    assert client.post(f"/internal/stock/reservations/{order_id}/release").status_code == 409

    db_session.expire_all()
    assert db_session.get(Product, product["id"]).stock == 3
    from app.models import InventoryReservation, InventoryReservationItem

    assert db_session.get(InventoryReservation, order_id).status == "COMMITTED"
    reservation_item = db_session.get(InventoryReservationItem, (order_id, product["id"]))
    assert reservation_item.quantity == 2


def test_stock_reservation_release_restores_inventory_once(client, db_session):
    product = create_product(client, stock=4).json()
    order_id = uuid4()
    items = [{"product_id": product["id"], "quantity": 3}]

    assert reserve_inventory(client, order_id, items).status_code == 201
    assert client.get(f"/products/{product['id']}").json()["stock"] == 1

    released = client.post(f"/internal/stock/reservations/{order_id}/release")
    assert released.status_code == 200
    assert released.json()["status"] == "RELEASED"
    assert client.get(f"/products/{product['id']}").json()["stock"] == 4

    repeated_release = client.post(f"/internal/stock/reservations/{order_id}/release")
    assert repeated_release.status_code == 200
    assert repeated_release.json()["status"] == "RELEASED"
    assert client.get(f"/products/{product['id']}").json()["stock"] == 4
    assert client.post(f"/internal/stock/reservations/{order_id}/commit").status_code == 409

    db_session.expire_all()
    assert db_session.get(Product, product["id"]).stock == 4


def test_multi_product_reservation_is_all_or_nothing(client, db_session):
    available = create_product(client, name="Available", stock=5).json()
    low_stock = create_product(client, name="Low stock", stock=1).json()
    order_id = uuid4()

    result = reserve_inventory(
        client,
        order_id,
        [
            {"product_id": available["id"], "quantity": 2},
            {"product_id": low_stock["id"], "quantity": 2},
        ],
    )
    assert result.status_code == 409
    assert client.get(f"/products/{available['id']}").json()["stock"] == 5
    assert client.get(f"/products/{low_stock['id']}").json()["stock"] == 1

    db_session.expire_all()
    from app.models import InventoryReservation

    assert db_session.get(InventoryReservation, order_id) is None
    assert db_session.get(Product, available["id"]).stock == 5


def test_active_reservation_prevents_product_deletion(client):
    product = create_product(client, stock=2).json()
    order_id = uuid4()
    result = reserve_inventory(
        client,
        order_id,
        [{"product_id": product["id"], "quantity": 1}],
    )
    assert result.status_code == 201
    assert client.delete(f"/products/{product['id']}").status_code == 409

    released = client.post(f"/internal/stock/reservations/{order_id}/release")
    assert released.status_code == 200
    assert client.delete(f"/products/{product['id']}").status_code == 204


def test_delete_and_not_found_statuses(client):
    product = create_product(client).json()
    product_id = product["id"]

    deleted = client.delete(f"/products/{product_id}")
    assert deleted.status_code == 204
    assert client.get(f"/products/{product_id}").status_code == 404
    assert client.delete(f"/products/{product_id}").status_code == 404
    assert client.get("/products/0").status_code == 422


def test_health_checks_database_connection(client):
    result = client.get("/health")
    assert result.status_code == 200
    assert result.json() == {"status": "ok", "database": "ok"}


def test_health_reports_database_failure(client):
    class BrokenSession:
        def execute(self, statement):
            raise SQLAlchemyError("database unavailable")

        def rollback(self):
            pass

    def broken_session():
        yield BrokenSession()

    app.dependency_overrides[get_session] = broken_session
    result = client.get("/health")
    assert result.status_code == 503
    assert result.json() == {"status": "unhealthy", "database": "unavailable"}
