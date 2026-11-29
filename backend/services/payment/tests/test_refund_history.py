from uuid import UUID, uuid4
from app.models import Payment, Refund
from app import vnpay
from test_vnpay import gateway, session_body, create, notification
from testsupport.security import authorization


def test_retired_refund_routes_cannot_send_or_query_provider(client, headers, monkeypatch):
    monkeypatch.setattr(
        vnpay,
        "query_transaction",
        lambda *_: (_ for _ in ()).throw(AssertionError("No provider calls")),
    )
    assert client.post("/internal/payments/refunds", headers=headers, json={}).status_code == 404
    assert (
        client.get("/internal/payments/refunds/" + str(uuid4()), headers=headers).status_code == 404
    )


def test_admin_reads_original_provider_refund_history_without_mutation(
    client, headers, gateway, session_body, session_factory, monkeypatch
):
    row = create(client, headers, session_body)
    assert client.get("/payments/vnpay/ipn", params=notification(row)).json()["RspCode"] == "00"
    rid = uuid4()
    with session_factory() as db:
        db.add(
            Refund(
                id=rid,
                payment_id=UUID(row["id"]),
                order_id=UUID(row["order_id"]),
                customer_id=UUID(row["customer_id"]),
                actor_id=uuid4(),
                amount=row["amount"],
                currency="VND",
                reason="Historical pending request",
                provider="vnpay_sandbox",
                status="PENDING",
                provider_request_id=uuid4().hex,
                last_error="REFUND_SERVICE_UNAVAILABLE",
            )
        )
        db.commit()
    monkeypatch.setattr(
        vnpay,
        "query_transaction",
        lambda *_: (_ for _ in ()).throw(AssertionError("Read history must not call provider")),
    )
    assert client.get("/payments/admin/refunds").status_code == 401
    assert client.get("/payments/admin/refunds", headers=authorization(uuid4())).status_code == 403
    response = client.get("/payments/admin/refunds", headers=authorization(uuid4(), "admin"))
    assert response.status_code == 200 and response.json()[0]["id"] == str(rid)
    assert response.json()[0]["status"] == "PENDING"
    with session_factory() as db:
        assert db.get(Refund, rid).last_error == "REFUND_SERVICE_UNAVAILABLE"
        assert db.get(Payment, UUID(row["id"])).status == "SUCCEEDED"
