import jwt
import pytest
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.database import get_session
from app.main import app
from app.models import User
from app.security import password_hash
from testsupport.security import JWT_KEY


def test_review_names_are_private_and_exclude_contact_details(client, credentials, session_factory):
    user_id = client.post("/auth/register", json=credentials).json()["id"]
    path = "/internal/auth/review-names"
    assert client.post(path, json=[user_id]).status_code == 401
    headers = {"X-Internal-Token": "test-internal-token"}
    assert client.post(path, headers=headers, json=[user_id]).json() == {}
    with session_factory() as session:
        session.scalar(select(User)).full_name = "Nguyễn Minh An"
        session.commit()
    assert client.post(path, headers=headers, json=[user_id]).json() == {user_id: "Nguyễn Minh An"}
    assert client.post(path, headers=headers, json=[user_id] * 101).status_code == 422


def test_register_login_and_me_verify_database_password_hash_and_token(client, credentials, session_factory):
    response = client.post("/auth/register", json=credentials)
    assert response.status_code == 201
    user = response.json()
    assert user["role"] == "customer" and user["is_active"] is True
    assert "password" not in user and "password_hash" not in user
    with session_factory() as session:
        stored = session.scalar(select(User))
        assert str(stored.id) == user["id"] and stored.email == credentials["email"]
        assert stored.password_hash != credentials["password"]
        assert stored.password_hash.startswith("$argon2id$")
        assert password_hash.verify(credentials["password"], stored.password_hash)
    login = client.post("/auth/login", json=credentials)
    assert login.status_code == 200 and login.json()["expires_in"] == 1800
    assert login.headers["cache-control"] == "no-store"
    token = login.json()["access_token"]
    claims = jwt.decode(token, JWT_KEY, algorithms=["HS256"], audience="cloud-ecommerce", issuer="cloud-ecommerce-auth")
    assert claims["sub"] == user["id"] and claims["role"] == "customer"
    assert claims["exp"] - claims["iat"] == 1800
    assert "password" not in claims
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200 and me.json() == user


def test_email_is_normalized_and_case_variant_cannot_register_again(client, credentials, session_factory):
    mixed = dict(credentials, email=" Student@Example.COM ")
    assert client.post("/auth/register", json=mixed).json()["email"] == "student@example.com"
    assert client.post("/auth/register", json=credentials).status_code == 409
    assert client.post("/auth/login", json=mixed).status_code == 200
    with session_factory() as session:
        assert len(list(session.scalars(select(User)))) == 1


@pytest.mark.parametrize("changes", [
    {"role": "admin"}, {"is_active": True}, {"id": "11111111-1111-4111-8111-111111111111"},
    {"password": "tiny-123"}, {"password": "x" * 129}, {"email": "invalid"},
])
def test_invalid_registration_or_privilege_escalation_is_rejected(changes, client, credentials, session_factory):
    body = dict(credentials, **changes)
    response = client.post("/auth/register", json=body)
    assert response.status_code == 422
    assert body["password"] not in response.text
    with session_factory() as session:
        assert not list(session.scalars(select(User)))


def test_wrong_password_unknown_user_and_disabled_user_have_same_login_error(client, credentials, session_factory):
    assert client.post("/auth/register", json=credentials).status_code == 201
    wrong = client.post("/auth/login", json=dict(credentials, password="wrong"))
    unknown = client.post("/auth/login", json=dict(credentials, email="unknown@example.com"))
    with session_factory() as session:
        user = session.scalar(select(User))
        user.is_active = False
        session.commit()
    disabled = client.post("/auth/login", json=credentials)
    assert wrong.status_code == unknown.status_code == disabled.status_code == 401
    assert wrong.json() == unknown.json() == disabled.json()


def test_me_requires_bearer_not_user_header_and_checks_active_user(client, credentials, session_factory):
    user = client.post("/auth/register", json=credentials).json()
    token = client.post("/auth/login", json=credentials).json()["access_token"]
    assert client.get("/auth/me", headers={"X-User-ID": user["id"]}).status_code == 401
    with session_factory() as session:
        stored = session.scalar(select(User))
        stored.is_active = False
        session.commit()
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


@pytest.mark.parametrize("setting,value", [("JWT_SECRET_KEY", "short"), ("ACCESS_TOKEN_MINUTES", "0"), ("ACCESS_TOKEN_MINUTES", "bad")])
def test_misconfigured_signing_fails_closed(setting, value, client, credentials, monkeypatch):
    assert client.post("/auth/register", json=credentials).status_code == 201
    monkeypatch.setenv(setting, value)
    response = client.post("/auth/login", json=credentials)
    assert response.status_code == 503 and "access_token" not in response.json()


def test_health_reports_database_failure(client):
    assert client.get("/health").status_code == 200

    class BrokenSession:
        def execute(self, statement):
            raise SQLAlchemyError("offline")

        def rollback(self):
            pass

    app.dependency_overrides[get_session] = BrokenSession
    assert client.get("/health").status_code == 503


def test_admin_cli_creates_explicit_admin_without_promoting_existing_customer(
    client, credentials, session_factory, monkeypatch
):
    from app import create_admin

    monkeypatch.setattr(create_admin, "SessionLocal", session_factory)
    monkeypatch.setattr("sys.argv", ["create_admin", "--email", "admin@example.com"])
    monkeypatch.setattr(create_admin, "getpass", lambda prompt: credentials["password"])
    create_admin.main()
    with session_factory() as session:
        admin = session.scalar(select(User).where(User.email == "admin@example.com"))
        assert admin.role == "admin" and password_hash.verify(credentials["password"], admin.password_hash)
    login = client.post("/auth/login", json=dict(credentials, email="admin@example.com"))
    assert login.status_code == 200
    token = jwt.decode(login.json()["access_token"], JWT_KEY, algorithms=["HS256"], audience="cloud-ecommerce", issuer="cloud-ecommerce-auth")
    assert token["role"] == "admin"
    assert client.post("/auth/register", json=credentials).status_code == 201
    monkeypatch.setattr("sys.argv", ["create_admin", "--email", credentials["email"]])
    with pytest.raises(SystemExit):
        create_admin.main()
    with session_factory() as session:
        customer = session.scalar(select(User).where(User.email == credentials["email"]))
        assert customer.role == "customer"
