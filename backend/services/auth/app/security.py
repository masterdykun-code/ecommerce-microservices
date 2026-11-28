import os
from datetime import datetime, timezone
from uuid import UUID

import jwt
from commerce_security import jwt_settings
from fastapi import HTTPException
from pwdlib import PasswordHash


password_hash = PasswordHash.recommended()
# Unknown accounts still perform a password verification instead of returning immediately.
dummy_hash = password_hash.hash("dummy-password-used-only-for-timing")


def issue_token(user_id: UUID, role: str, session_id: UUID | None = None) -> tuple[str, int]:
    key, issuer, audience = jwt_settings()
    try:
        lifetime = int(os.getenv("ACCESS_TOKEN_MINUTES", "30"))
    except ValueError as error:
        raise HTTPException(
            status_code=503, detail="Access token lifetime is not configured correctly"
        ) from error
    if not 1 <= lifetime <= 60:
        raise HTTPException(
            status_code=503, detail="Access token lifetime must be between 1 and 60 minutes"
        )
    now = int(datetime.now(timezone.utc).timestamp())
    token = jwt.encode(
        {
            "sub": str(user_id),
            "role": role,
            "jti": str(session_id) if session_id else None,
            "iat": now,
            "exp": now + lifetime * 60,
            "iss": issuer,
            "aud": audience,
        },
        key,
        algorithm="HS256",
    )
    return token, lifetime * 60
