import time
from uuid import uuid4

import jwt
import pytest
from commerce_security import get_customer_id, get_principal, require_admin, require_internal_token
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from testsupport.security import JWT_KEY, authorization, claims


app = FastAPI()


@app.get("/identity")
def identity(user_id=Depends(get_customer_id)):
    return {"id": str(user_id)}


@app.get("/admin", dependencies=[Depends(require_admin)])
def admin():
    return {"ok": True}


@app.get("/internal", dependencies=[Depends(require_internal_token)])
def internal():
    return {"ok": True}


@pytest.fixture
def client():
    with TestClient(app) as client:
        yield client


def test_user_header_and_internal_token_cannot_replace_bearer(client):
    user_id, fake_id = uuid4(), uuid4()
    assert client.get("/identity", headers={"X-User-ID": str(fake_id)}).status_code == 401
    assert client.get("/identity", headers={"X-Internal-Token": "test-internal-token"}).status_code == 401
    response = client.get("/identity", headers={**authorization(user_id), "X-User-ID": str(fake_id)})
    assert response.status_code == 200 and response.json()["id"] == str(user_id)


@pytest.mark.parametrize("claim", ["sub", "role", "iat", "exp", "iss", "aud"])
def test_required_claims_cannot_be_omitted(claim, client):
    payload = claims(uuid4())
    del payload[claim]
    token = jwt.encode(payload, JWT_KEY, algorithm="HS256")
    response = client.get("/identity", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401 and response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("change", [
    {"exp": int(time.time()) - 10}, {"iat": int(time.time()) + 300},
    {"aud": "other-system"}, {"iss": "other-auth"}, {"role": "superadmin"},
    {"sub": "not-a-uuid"}, {"exp": "9999999999"}, {"iat": True},
])
def test_invalid_expired_or_malformed_claims_are_rejected(change, client):
    token = jwt.encode(dict(claims(uuid4()), **change), JWT_KEY, algorithm="HS256")
    assert client.get("/identity", headers={"Authorization": f"Bearer {token}"}).status_code == 401


@pytest.mark.parametrize("key,algorithm", [("wrong-signing-key-at-least-32-bytes-long", "HS256"), (JWT_KEY, "HS384")])
def test_wrong_signature_or_unapproved_algorithm_is_rejected(key, algorithm, client):
    token = jwt.encode(claims(uuid4()), key, algorithm=algorithm)
    assert client.get("/identity", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_customer_cannot_become_admin_through_headers(client):
    forged = {**authorization(uuid4()), "X-Role": "admin", "X-User-ID": str(uuid4())}
    assert client.get("/admin", headers=forged).status_code == 403
    assert client.get("/admin", headers=authorization(uuid4(), "admin")).status_code == 200


def test_internal_routes_require_separate_token_and_fail_closed(client, monkeypatch):
    assert client.get("/internal", headers=authorization(uuid4(), "admin")).status_code == 401
    assert client.get("/internal", headers={"X-Internal-Token": "test-internal-token"}).status_code == 200
    monkeypatch.delenv("INTERNAL_API_TOKEN")
    assert client.get("/internal", headers={"X-Internal-Token": "test-internal-token"}).status_code == 503


@pytest.mark.parametrize("state,expected", [("active", 200), ("revoked", 401), ("offline", 503), ("malformed", 503)])
def test_session_introspection_fails_closed_and_checks_identity(state, expected, client, monkeypatch):
    import io
    import json
    import urllib.request
    import urllib.error
    user_id = uuid4()
    payload = dict(claims(user_id), jti=str(uuid4()))
    token = jwt.encode(payload, JWT_KEY, algorithm="HS256")
    monkeypatch.setenv("AUTH_SESSION_CHECK_URL", "http://auth.test/internal/auth/introspect")
    class Reply(io.BytesIO):
        pass
    def inspect(request, timeout):
        assert timeout == 3
        assert json.loads(request.data)["token"] == token
        assert request.get_header("X-internal-token") == "test-internal-token"
        if state == "revoked":
            raise urllib.error.HTTPError(request.full_url,401,"revoked",None,None)
        if state == "offline":
            raise urllib.error.URLError("unavailable")
        body = [] if state == "malformed" else {"active":True,"user_id":str(user_id),"role":"customer"}
        return Reply(json.dumps(body).encode())
    monkeypatch.setattr(urllib.request,"urlopen",inspect)
    assert client.get('/identity',headers={"Authorization":"Bearer "+token}).status_code == expected
