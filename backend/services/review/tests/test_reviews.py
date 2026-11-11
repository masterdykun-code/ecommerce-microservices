from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.database import get_session
from app.main import app
from app.models import Review
from conftest import CUSTOMER, OTHER
from testsupport.security import authorization


def create(client, headers, product_id=1, rating=5):
    return client.post("/reviews", headers=headers, json={"product_id": product_id, "rating": rating, "comment": " Good product "})


def test_create_persists_customer_and_purchase_proof_without_exposing_order_reference(client, headers, backend, session_factory):
    response = create(client, headers)
    assert response.status_code == 201
    body = response.json()
    assert body["customer_id"] == str(CUSTOMER) and body["verified_purchase"] is True
    assert body["rating"] == 5 and body["comment"] == "Good product"
    assert "verified_order_id" not in body and "order_id" not in body
    with session_factory() as session:
        review = session.get(Review, UUID(body["id"]))
        assert review.customer_id == CUSTOMER and review.verified_order_id == backend.order_id
        assert review.product_id == 1 and review.rating == 5
    assert client.get(f"/reviews/{body['id']}").json() == body


def test_repeat_create_is_conflict_and_does_not_reverify_or_add_a_second_row(client, headers, backend, session_factory):
    assert create(client, headers).status_code == 201
    calls = len(backend.calls)
    repeated = create(client, headers)
    assert repeated.status_code == 409 and len(backend.calls) == calls
    with session_factory() as session:
        assert len(list(session.scalars(select(Review)))) == 1


@pytest.mark.parametrize("mode,expected", [
    ("not_paid", 403), ("missing_product", 404),
    ("catalog_timeout", 503), ("order_timeout", 503), ("catalog_500", 503), ("order_500", 503),
    ("wrong_product", 502), ("wrong_customer", 502), ("wrong_proof_product", 502),
    ("no_order_reference", 502), ("ambiguous_proof", 502), ("non_boolean", 502),
    ("invalid_data", 502), ("unexpected_status", 502),
])
def test_http_success_is_not_enough_to_prove_a_paid_purchase(mode, expected, client, headers, backend, session_factory):
    backend.mode = mode
    assert create(client, headers).status_code == expected
    with session_factory() as session:
        assert not list(session.scalars(select(Review)))


@pytest.mark.parametrize("changes", [
    {"rating": 0}, {"rating": 6}, {"rating": True}, {"rating": 4.0}, {"rating": "4"},
    {"product_id": 0}, {"product_id": True}, {"comment": "x" * 2001},
    {"customer_id": str(OTHER)}, {"verified_order_id": str(uuid4())}, {"verified_purchase": True},
])
def test_invalid_input_and_client_supplied_identity_or_proof_are_rejected(changes, client, headers, session_factory):
    payload = {"product_id": 1, "rating": 5, **changes}
    assert client.post("/reviews", headers=headers, json=payload).status_code == 422
    with session_factory() as session:
        assert not list(session.scalars(select(Review)))


def test_summary_and_public_pagination_recompute_after_update_and_delete(client, headers):
    first = create(client, headers, rating=5).json()
    second = create(client, authorization(OTHER), rating=4).json()
    assert create(client, headers, product_id=2, rating=1).status_code == 201
    summary = client.get("/reviews/summary", params={"product_id": 1}).json()
    assert summary["total_reviews"] == 2 and Decimal(summary["average_rating"]) == Decimal("4.50")
    page = client.get("/reviews", params={"product_id": 1, "offset": 0, "limit": 1})
    assert page.status_code == 200 and len(page.json()) == 1 and page.json()[0]["product_id"] == 1
    assert client.patch(f"/reviews/{first['id']}", headers=headers, json={"rating": 2, "comment": None}).status_code == 200
    assert Decimal(client.get("/reviews/summary?product_id=1").json()["average_rating"]) == Decimal("3.00")
    assert client.delete(f"/reviews/{second['id']}", headers=authorization(OTHER)).status_code == 204
    assert client.get("/reviews/summary?product_id=1").json()["total_reviews"] == 1
    assert client.delete(f"/reviews/{first['id']}", headers=headers).status_code == 204
    assert client.get("/reviews/summary?product_id=1").json() == {"product_id": 1, "total_reviews": 0, "average_rating": None}


def test_ownership_and_admin_moderation_cannot_rewrite_another_customers_review(client, headers, session_factory):
    first = create(client, headers).json()
    path = f"/reviews/{first['id']}"
    spoofed = {**authorization(OTHER), "X-User-ID": str(CUSTOMER), "X-Role": "admin"}
    assert client.patch(path, headers=spoofed, json={"rating": 1}).status_code == 404
    assert client.delete(path, headers=spoofed).status_code == 404
    admin = authorization(uuid4(), "admin")
    assert client.patch(path, headers=admin, json={"rating": 1}).status_code == 404
    with session_factory() as session:
        assert session.get(Review, UUID(first["id"])).rating == 5
    assert client.delete(path, headers=admin).status_code == 204
    assert client.get(path).status_code == 404
    with session_factory() as session:
        assert session.get(Review, UUID(first["id"])) is None


def test_reads_and_owner_edits_do_not_depend_on_catalog_or_order_availability(client, headers, backend):
    first = create(client, headers).json()
    calls = len(backend.calls)
    backend.mode = "catalog_timeout"
    path = f"/reviews/{first['id']}"
    updated = client.patch(path, headers=headers, json={"comment": "   "})
    assert updated.status_code == 200 and updated.json()["comment"] is None
    assert client.get("/reviews?product_id=1").status_code == 200
    assert client.get("/reviews/summary?product_id=1").status_code == 200
    assert client.delete(path, headers=headers).status_code == 204
    assert len(backend.calls) == calls


@pytest.mark.parametrize("payload", [{}, {"rating": None}, {"rating": 6}, {"product_id": 2}, {"customer_id": str(OTHER)}])
def test_invalid_patch_cannot_change_identity_or_product(payload, client, headers):
    first = create(client, headers).json()
    assert client.patch(f"/reviews/{first['id']}", headers=headers, json=payload).status_code == 422
    assert client.get(f"/reviews/{first['id']}").json() == first


def test_missing_identity_and_invalid_query_are_rejected(client):
    assert client.post("/reviews", headers={"X-User-ID": str(CUSTOMER)}, json={"product_id": 1, "rating": 5}).status_code == 401
    assert client.get("/reviews").status_code == 422
    assert client.get("/reviews?product_id=0").status_code == 422
    assert client.get("/reviews?product_id=1&limit=101").status_code == 422
    assert client.get("/reviews/not-a-uuid").status_code == 422
    assert client.get(f"/reviews/{uuid4()}").status_code == 404


def test_database_constraints_guard_against_invalid_rating_and_duplicate_identity(session_factory):
    def row(rating):
        return Review(customer_id=CUSTOMER, product_id=1, rating=rating, verified_order_id=uuid4())

    with session_factory() as session:
        session.add(row(0))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
        session.add(row(5))
        session.commit()
        session.add(row(4))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
        assert len(list(session.scalars(select(Review)))) == 1


def test_health_reports_database_failure(client):
    assert client.get("/health").json() == {"status": "ok", "database": "ok"}

    class BrokenSession:
        def execute(self, statement):
            raise SQLAlchemyError("offline")

        def rollback(self):
            pass

    app.dependency_overrides[get_session] = BrokenSession
    response = client.get("/health")
    assert response.status_code == 503 and response.json()["database"] == "unavailable"
