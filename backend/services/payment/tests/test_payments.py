from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.database import get_session
from app.main import app
from app.models import Payment
from testsupport.security import authorization


@pytest.mark.parametrize("outcome,expected", [("success", "SUCCEEDED"), ("failure", "FAILED")])
def test_payment_is_persisted_and_repeated_request_returns_same_record(
    outcome, expected, client, headers, payload, session_factory
):
    payload["outcome"] = outcome
    first = client.post("/internal/payments", headers=headers, json=payload)
    assert first.status_code == 201
    assert first.json()["status"] == expected
    repeated = client.post("/internal/payments", headers=headers, json=payload)
    assert repeated.status_code == 200
    assert repeated.json() == first.json()
    with session_factory() as session:
        rows = list(session.scalars(select(Payment)))
        assert len(rows) == 1
        assert rows[0].status == expected and rows[0].amount == Decimal("24.50")
        assert rows[0].currency == "VND"


@pytest.mark.parametrize("field,value", [
    ("amount", "1.00"), ("outcome", "failure"),
    ("customer_id", str(uuid4())), ("order_id", str(uuid4())),
])
def test_reusing_key_with_changed_payment_is_rejected(field, value, client, headers, payload, session_factory):
    assert client.post("/internal/payments", headers=headers, json=payload).status_code == 201
    changed = dict(payload, **{field: value})
    assert client.post("/internal/payments", headers=headers, json=changed).status_code == 409
    with session_factory() as session:
        rows = list(session.scalars(select(Payment)))
        assert len(rows) == 1 and rows[0].amount == Decimal("24.50") and rows[0].status == "SUCCEEDED"


def test_new_key_for_same_order_cannot_create_second_payment(client, headers, payload, session_factory):
    first = client.post("/internal/payments", headers=headers, json=payload)
    assert first.status_code == 201
    different = dict(headers, **{"Idempotency-Key": str(uuid4())})
    assert client.post("/internal/payments", headers=different, json=payload).status_code == 409
    with session_factory() as session:
        assert len(list(session.scalars(select(Payment)))) == 1


@pytest.mark.parametrize("field,value", [
    ("amount", "0"), ("amount", "-1"), ("amount", "1.001"), ("amount", "NaN"),
    ("currency", "USD"), ("outcome", "paid"), ("card_number", "not-accepted"),
])
def test_invalid_payment_is_rejected_without_persisting(field, value, client, headers, payload, session_factory):
    response = client.post("/internal/payments", headers=headers, json=dict(payload, **{field: value}))
    assert response.status_code == 422
    with session_factory() as session:
        assert not list(session.scalars(select(Payment)))


def test_internal_create_requires_token_and_public_read_is_scoped_to_customer(client, headers, payload):
    assert client.post("/internal/payments", json=payload).status_code == 401
    wrong = dict(headers, **{"X-Internal-Token": "wrong"})
    assert client.post("/internal/payments", headers=wrong, json=payload).status_code == 401
    created = client.post("/internal/payments", headers=headers, json=payload).json()
    url = f"/payments/{created['id']}"
    own = client.get(url, headers=authorization(payload["customer_id"]))
    assert own.status_code == 200 and own.json()["id"] == created["id"]
    assert client.get(url, headers=authorization(uuid4())).status_code == 404
    assert client.get(url, headers={"X-User-ID": payload["customer_id"]}).status_code == 401


def test_missing_token_configuration_fails_closed(client, headers, payload, monkeypatch):
    monkeypatch.delenv("INTERNAL_API_TOKEN")
    assert client.post("/internal/payments", headers=headers, json=payload).status_code == 503


def test_health_checks_database(client):
    healthy = client.get("/health")
    assert healthy.status_code == 200 and healthy.json()["database"] == "ok"

    class UnavailableSession:
        def execute(self, statement):
            raise SQLAlchemyError("offline")

        def rollback(self):
            pass

    app.dependency_overrides[get_session] = UnavailableSession
    assert client.get("/health").status_code == 503
