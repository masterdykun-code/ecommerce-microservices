import json
import urllib.request
import urllib.error

import os
import secrets
from dataclasses import dataclass
from .observability import request_headers
from typing import Literal
from uuid import UUID

import jwt
from fastapi import Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer


bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Principal:
    user_id: UUID
    role: Literal["customer", "admin"]
    session_id: UUID | None = None


def jwt_settings() -> tuple[str, str, str]:
    key = os.getenv("JWT_SECRET_KEY", "")
    issuer = os.getenv("JWT_ISSUER", "cloud-ecommerce-auth")
    audience = os.getenv("JWT_AUDIENCE", "cloud-ecommerce")
    if len(key.encode()) < 32 or not issuer or not audience:
        raise HTTPException(status_code=503, detail="JWT authentication is not configured")
    return key, issuer, audience


def unauthorized() -> HTTPException:
    return HTTPException(status_code=401, detail="Invalid or expired access token",
                         headers={"WWW-Authenticate": "Bearer"})


def get_principal(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> Principal:
    if credentials is None:
        raise unauthorized()
    key, issuer, audience = jwt_settings()
    try:
        claims = jwt.decode(
            credentials.credentials, key, algorithms=["HS256"], issuer=issuer, audience=audience,
            options={"require": ["sub", "role", "iat", "exp", "iss", "aud"]},
        )
        user_id = UUID(claims["sub"])
        role = claims["role"]
        if role not in ("customer", "admin"):
            raise ValueError("Unknown role")
        if type(claims["iat"]) is not int or type(claims["exp"]) is not int or claims["exp"] <= claims["iat"]:
            raise ValueError("Invalid token lifetime")
    except (jwt.InvalidTokenError, ValueError, TypeError, KeyError) as error:
        raise unauthorized() from error
    session_id = None
    if claims.get("jti"):
        try:
            session_id = UUID(claims["jti"])
        except (ValueError, TypeError):
            raise unauthorized()
    session_url = os.getenv("AUTH_SESSION_CHECK_URL", "")
    if session_url:
        if session_id is None:
            raise unauthorized()
        request = urllib.request.Request(session_url,
            data=json.dumps({"token": credentials.credentials}).encode(), method="POST",
            headers={"Content-Type": "application/json", "X-Internal-Token": os.getenv("INTERNAL_API_TOKEN", ""), **request_headers()})
        try:
            with urllib.request.urlopen(request, timeout=3) as response:
                state = json.load(response)
        except urllib.error.HTTPError as error:
            if error.code == 401:
                raise unauthorized()
            raise HTTPException(503, "Authentication service is unavailable") from error
        except (OSError, ValueError) as error:
            raise HTTPException(503, "Authentication service is unavailable") from error
        if not isinstance(state, dict):
            raise HTTPException(503, "Authentication service returned invalid session data")
        if state.get("active") is not True or state.get("user_id") != str(user_id) or state.get("role") != role:
            raise unauthorized()
    return Principal(user_id=user_id, role=role, session_id=session_id)


def get_customer_id(principal: Principal = Depends(get_principal)) -> UUID:
    return principal.user_id


def require_admin(principal: Principal = Depends(get_principal)) -> Principal:
    if principal.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator role required")
    return principal


def require_internal_token(x_internal_token: str = Header(default="", alias="X-Internal-Token")) -> None:
    expected = os.getenv("INTERNAL_API_TOKEN", "")
    if not expected:
        raise HTTPException(status_code=503, detail="Internal API authentication is not configured")
    if not secrets.compare_digest(x_internal_token.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Invalid internal API token")
