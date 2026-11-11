import os
import secrets
from dataclasses import dataclass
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
    return Principal(user_id=user_id, role=role)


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
