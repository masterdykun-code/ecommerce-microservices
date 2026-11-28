import time
from uuid import UUID

import jwt
import pytest


JWT_KEY = "unit-test-jwt-key-at-least-64-bytes-long-for-security-test-validation"
INTERNAL_TOKEN = "test-internal-token"


@pytest.fixture(autouse=True)
def security_environment(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", JWT_KEY)
    monkeypatch.setenv("JWT_ISSUER", "cloud-ecommerce-auth")
    monkeypatch.setenv("JWT_AUDIENCE", "cloud-ecommerce")
    monkeypatch.setenv("INTERNAL_API_TOKEN", INTERNAL_TOKEN)
    monkeypatch.setenv("ACCESS_TOKEN_MINUTES", "30")
    monkeypatch.setenv("EMAIL_VERIFICATION_REQUIRED", "false")
    monkeypatch.setenv("REQUIRE_SHIPPING_ADDRESS", "false")
    monkeypatch.setenv("REQUIRE_ACCOUNT_PHONE", "false")
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("PAYMENT_PROVIDER", "mock")
    monkeypatch.setenv("ORDER_EMAIL_ENABLED", "false")
    monkeypatch.delenv("AUTH_SESSION_CHECK_URL", raising=False)


def claims(user_id: UUID, role="customer") -> dict:
    now = int(time.time())
    return {"sub": str(user_id), "role": role, "iat": now, "exp": now + 1800,
            "iss": "cloud-ecommerce-auth", "aud": "cloud-ecommerce"}


def authorization(user_id: UUID, role="customer") -> dict[str, str]:
    return {"Authorization": "Bearer " + jwt.encode(claims(user_id, role), JWT_KEY, algorithm="HS256")}
