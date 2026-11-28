from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import jwt
from commerce_security import jwt_settings, unauthorized

from app.models import AuthAudit, AuthSession, User
from app.recovery import utc
from app.security import issue_token


def create_token(session, user, response):
    session_id = uuid4()
    token, lifetime = issue_token(user.id, user.role, session_id)
    session.add(
        AuthSession(
            id=session_id,
            user_id=user.id,
            expires_at=datetime.now(timezone.utc) + timedelta(seconds=lifetime),
        )
    )
    session.add(AuthAudit(user_id=user.id, event="LOGIN"))
    session.commit()
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return {"access_token": token, "token_type": "bearer", "expires_in": lifetime}


def inspect_token(session, token):
    key, issuer, audience = jwt_settings()
    try:
        claims = jwt.decode(
            token,
            key,
            algorithms=["HS256"],
            issuer=issuer,
            audience=audience,
            options={"require": ["sub", "role", "jti", "exp", "iat"]},
        )
        record = session.get(AuthSession, UUID(claims["jti"]))
        user = session.get(User, UUID(claims["sub"]))
    except (jwt.InvalidTokenError, ValueError, TypeError, KeyError):
        raise unauthorized()
    if (
        record is None
        or record.revoked
        or utc(record.expires_at) <= datetime.now(timezone.utc)
        or user is None
        or not user.is_active
        or record.user_id != user.id
        or user.role != claims["role"]
    ):
        raise unauthorized()
    return {"active": True, "user_id": str(user.id), "role": user.role}
