from datetime import datetime, timedelta, timezone
from uuid import UUID

import jwt
import pytest
from sqlalchemy import select

from app import google_auth, mail
from app.models import AuthAudit, AuthSession, EmailCode, User
from app.recovery import code_key
from app.security import password_hash


@pytest.fixture
def delivery(monkeypatch):
    messages = []
    monkeypatch.setenv("SMTP_HOST", "smtp.test")
    monkeypatch.setenv("SMTP_FROM", "shop@example.com")
    monkeypatch.setattr(mail, "send_code", lambda email, code, purpose: messages.append((email, code, purpose)))
    return messages


def register(client, credentials):
    assert client.post("/auth/register", json=credentials).status_code == 201


def test_verification_required_single_use_and_code_is_hashed(client, credentials, session_factory, monkeypatch, delivery):
    monkeypatch.setenv("EMAIL_VERIFICATION_REQUIRED", "true")
    register(client, credentials)
    assert client.post("/auth/login", json=credentials).status_code == 403
    sent = client.post("/auth/email/request-code", json={"email": credentials["email"]})
    assert sent.status_code == 202
    code = delivery[-1][1]
    assert code not in sent.text
    with session_factory() as db:
        stored = db.get(EmailCode, code_key(credentials["email"], "verify"))
        assert stored.code_hash != code and len(stored.code_hash) == 64
        assert not db.scalar(select(User)).is_email_verified
    body = {"email": credentials["email"], "code": code}
    verified = client.post("/auth/email/verify", json=body)
    assert verified.status_code == 200 and verified.json()["is_email_verified"] is True
    assert client.post("/auth/email/verify", json=body).status_code == 400
    assert client.post("/auth/login", json=credentials).status_code == 200


def test_reset_changes_real_hash_rejects_old_password_and_revokes_all_sessions(client, credentials, session_factory, delivery):
    register(client, credentials)
    tokens = [client.post("/auth/login", json=credentials).json()["access_token"] for _ in range(2)]
    assert client.post("/auth/password/request-code", json={"email": credentials["email"]}).status_code == 202
    code = delivery[-1][1]
    new_password = "Changed-password-12345"
    result = client.post("/auth/password/reset", json={"email": credentials["email"], "code": code, "password": new_password})
    assert result.status_code == 200 and "access_token" not in result.json()
    assert client.post("/auth/login", json=credentials).status_code == 401
    assert client.post("/auth/login", json={**credentials, "password": new_password}).status_code == 200
    for token in tokens:
        assert client.get("/auth/me", headers={"Authorization": "Bearer "+token}).status_code == 401
        assert client.post("/internal/auth/introspect", headers={"X-Internal-Token": "test-internal-token"}, json={"token": token}).status_code == 401
    with session_factory() as db:
        user = db.scalar(select(User))
        assert password_hash.verify(new_password, user.password_hash)
        assert len(list(db.scalars(select(AuthSession).where(AuthSession.revoked.is_(True))))) == 2
        assert db.scalar(select(AuthAudit).where(AuthAudit.event == "PASSWORD_RESET"))
    assert client.post("/auth/password/reset", json={"email": credentials["email"], "code": code, "password": new_password}).status_code == 400


def test_reset_requires_registered_email_and_resend_is_throttled(client, credentials, session_factory, delivery):
    register(client, credentials)
    known = client.post("/auth/password/request-code", json={"email": credentials["email"]})
    unknown = client.post("/auth/password/request-code", json={"email": "unknown@example.com"})
    assert known.status_code == 202 and unknown.status_code == 404
    assert len(delivery) == 1
    with session_factory() as db:
        assert db.get(EmailCode, code_key("unknown@example.com", "reset")) is None
    assert client.post("/auth/password/request-code", json={"email": credentials["email"]}).status_code == 429
    assert client.post("/auth/password/request-code", json={"email": "unknown@example.com"}).status_code == 404


@pytest.mark.parametrize("condition", ["expired", "attempts", "wrong-purpose"])
def test_invalid_codes_cannot_change_password(condition, client, credentials, session_factory, delivery):
    register(client, credentials)
    route = "email" if condition == "wrong-purpose" else "password"
    assert client.post(f"/auth/{route}/request-code", json={"email": credentials["email"]}).status_code == 202
    code = delivery[-1][1]
    if condition == "expired":
        with session_factory() as db:
            db.get(EmailCode, code_key(credentials["email"], "reset")).expires_at = datetime.now(timezone.utc)-timedelta(seconds=1)
            db.commit()
    if condition == "attempts":
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(5):
            assert client.post("/auth/password/reset", json={"email": credentials["email"], "code": wrong, "password": "New-password-12345"}).status_code == 400
    assert client.post("/auth/password/reset", json={"email": credentials["email"], "code": code, "password": "New-password-12345"}).status_code == 400
    assert client.post("/auth/login", json=credentials).status_code == 200


def test_logout_revokes_current_session_only(client, credentials):
    register(client, credentials)
    tokens = [client.post("/auth/login", json=credentials).json()["access_token"] for _ in range(2)]
    headers = {"Authorization": "Bearer "+tokens[0]}
    assert client.post("/auth/logout", headers=headers).status_code == 204
    assert client.get("/auth/me", headers=headers).status_code == 401
    assert client.get("/auth/me", headers={"Authorization": "Bearer "+tokens[1]}).status_code == 200
    assert client.post("/internal/auth/introspect", json={"token": tokens[1]}).status_code == 401


@pytest.fixture
def google_identity(client, monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "client.apps.googleusercontent.com")
    config = client.get("/auth/google/config")
    assert config.status_code == 200
    claims = {"sub": "google-123", "email": "student@gmail.com", "email_verified": True,
        "iss": "https://accounts.google.com", "aud": "client.apps.googleusercontent.com", "nonce": config.json()["nonce"]}
    monkeypatch.setattr(google_auth, "verify_google_token", lambda credential, client_id: claims)
    return claims


def test_google_new_user_persists_subject_and_session(client, google_identity, session_factory):
    result = client.post("/auth/google", json={"credential": "verified-by-test-adapter"})
    assert result.status_code == 200
    with session_factory() as db:
        user = db.scalar(select(User))
        assert user.google_sub == "google-123" and user.is_email_verified and user.role == "customer"
    assert client.get("/auth/me", headers={"Authorization": "Bearer "+result.json()["access_token"]}).status_code == 200
    # Consumed browser nonce cookie cannot be replayed.
    assert client.post("/auth/google", json={"credential": "verified-by-test-adapter"}).status_code == 401


@pytest.mark.parametrize("field,value", [("aud", "other-client"), ("iss", "evil.example"), ("nonce", "wrong"), ("email_verified", False), ("sub", "")])
def test_google_rejects_invalid_claims(field, value, client, google_identity, session_factory):
    google_identity[field] = value
    assert client.post("/auth/google", json={"credential": "bad"}).status_code == 401
    with session_factory() as db:
        assert not list(db.scalars(select(User)))


def test_google_does_not_silently_link_existing_email(client, google_identity, credentials, session_factory):
    account = {**credentials, "email": google_identity["email"]}
    register(client, account)
    assert client.post("/auth/google", json={"credential": "good"}).status_code == 409
    token = client.post("/auth/login", json=account).json()["access_token"]
    assert client.post("/auth/google/link", headers={"Authorization": "Bearer "+token}, json={"credential": "good"}).status_code == 200
    with session_factory() as db:
        assert db.scalar(select(User)).google_sub == google_identity["sub"]


def test_missing_smtp_fails_closed_without_code_leak(client, credentials, monkeypatch):
    monkeypatch.delenv("SMTP_HOST", raising=False)
    register(client, credentials)
    assert client.post("/auth/password/request-code", json={"email": credentials["email"]}).status_code == 503
