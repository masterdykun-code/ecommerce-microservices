from uuid import UUID, uuid4

from sqlalchemy import select

from app.models import AuthAudit, AuthSession, User
from app.security import password_hash
from testsupport.security import INTERNAL_TOKEN, authorization


CUSTOMERS = "/auth/admin/customers"
AUDIT = "/auth/admin/audit"


def sign_in(client, credentials):
    response = client.post("/auth/login", json=credentials)
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def setup_admin(client, session_factory, password):
    email = "customer-admin@example.com"
    with session_factory() as session:
        admin = User(email=email, password_hash=password_hash.hash(password), role="admin")
        session.add(admin)
        session.commit()
        admin_id = admin.id
    return admin_id, sign_in(client, {"email": email, "password": password})


def test_customer_search_filters_admins_and_only_returns_needed_fields(
    client, session_factory, credentials
):
    admin_id, admin = setup_admin(client, session_factory, credentials["password"])
    with session_factory() as session:
        session.add_all(
            [
                User(
                    email="active@example.com",
                    full_name="Nguyễn Minh",
                    phone="+84901234567",
                    password_hash="unused",
                    is_email_verified=True,
                ),
                User(
                    email="locked@example.com",
                    full_name="Nguyễn An",
                    password_hash="unused",
                    is_active=False,
                ),
            ]
        )
        session.commit()
    assert client.get(CUSTOMERS).status_code == 401
    assert client.get(CUSTOMERS, headers=authorization(uuid4())).status_code == 403
    assert client.get(CUSTOMERS, headers=authorization(admin_id, "admin")).status_code == 401
    response = client.get(CUSTOMERS, headers=admin, params={"limit": 1})
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    first = response.json()
    second = client.get(CUSTOMERS, headers=admin, params={"limit": 1, "offset": 1}).json()
    assert first["has_more"] and not second["has_more"]
    assert {first["items"][0]["email"], second["items"][0]["email"]} == {
        "active@example.com",
        "locked@example.com",
    }
    for term in ("Nguyễn", "090 123 4567", "ACTIVE@EXAMPLE.COM"):
        row = client.get(
            CUSTOMERS, headers=admin, params={"search": term, "active": "true"}
        ).json()["items"][0]
        assert row["email"] == "active@example.com" and row["is_email_verified"]
        assert set(row) == {
            "id",
            "email",
            "full_name",
            "phone",
            "is_active",
            "is_email_verified",
            "created_at",
        }
    assert client.get(CUSTOMERS, headers=admin, params={"search": "%"}).json()["items"] == []


def test_lock_revoke_unlock_and_audit(client, session_factory, credentials):
    admin_id, admin = setup_admin(client, session_factory, credentials["password"])
    customer_id = client.post("/auth/register", json=credentials).json()["id"]
    first, second = (sign_in(client, credentials) for _ in range(2))
    path = f"{CUSTOMERS}/{customer_id}/status"
    lock = {"is_active": False, "reason": "  Yêu cầu hỗ trợ từ khách hàng  "}
    assert client.patch(path, headers=first, json=lock).status_code == 403
    assert client.get(AUDIT, headers=first).status_code == 403
    assert (
        client.patch(f"{CUSTOMERS}/{admin_id}/status", headers=admin, json=lock).status_code == 404
    )
    assert client.patch(path, headers=admin, json={**lock, "reason": "    "}).status_code == 422
    assert client.patch(path, headers=admin, json={**lock, "is_active": "false"}).status_code == 422
    for _ in range(2):
        result = client.patch(path, headers=admin, json=lock)
        assert result.status_code == 200 and result.json()["is_active"] is False
    assert client.post("/auth/login", json=credentials).status_code == 401
    assert client.get("/auth/me", headers=first).status_code == 401
    with session_factory() as session:
        assert session.get(User, UUID(customer_id)).is_active is False
        sessions = session.scalars(
            select(AuthSession).where(AuthSession.user_id == UUID(customer_id))
        ).all()
        assert len(sessions) == 2 and all(record.revoked for record in sessions)
        audit = session.scalars(select(AuthAudit).where(AuthAudit.actor_id == admin_id)).all()
        assert [(row.user_id, row.event, row.note) for row in audit] == [
            (UUID(customer_id), "CUSTOMER_LOCKED", "Yêu cầu hỗ trợ từ khách hàng")
        ]

    unlock = {"is_active": True, "reason": "Đã xác minh lại thông tin"}
    assert client.patch(path, headers=admin, json=unlock).json()["is_active"] is True
    assert (
        client.post(
            "/internal/auth/introspect",
            headers={"X-Internal-Token": INTERNAL_TOKEN},
            json={"token": second["Authorization"].split()[1]},
        ).status_code
        == 401
    )
    assert client.get("/auth/me", headers=sign_in(client, credentials)).status_code == 200
    events = client.get(AUDIT, headers=admin).json()
    assert {row["action"] for row in events} == {"CUSTOMER_LOCKED", "CUSTOMER_UNLOCKED"}
    assert {row["target_id"] for row in events} == {customer_id}
    assert {row["actor_id"] for row in events} == {str(admin_id)}
    assert client.post("/auth/logout", headers=admin).status_code == 204
    assert client.get(AUDIT, headers=admin).status_code == 401
    assert client.patch(path, headers=admin, json=lock).status_code == 401
