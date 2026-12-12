import os
import secrets
import time

import jwt
from commerce_security import jwt_settings
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import User
from app.security import password_hash

COOKIE = "google_nonce"


def configuration(response):
    client_id = os.getenv("GOOGLE_CLIENT_ID", "")
    if not client_id:
        return {"client_id": None, "nonce": None}
    nonce = secrets.token_urlsafe(32)
    key, _, _ = jwt_settings()
    proof = jwt.encode(
        {"nonce": nonce, "aud": "google-nonce", "exp": int(time.time()) + 300},
        key,
        algorithm="HS256",
    )
    response.set_cookie(
        COOKIE,
        proof,
        max_age=300,
        httponly=True,
        samesite="lax",
        secure=os.getenv("AUTH_COOKIE_SECURE", "false").lower() == "true",
        path="/auth/google",
    )
    response.headers["Cache-Control"] = "no-store"
    return {"client_id": client_id, "nonce": nonce}


def verify_google_token(credential, client_id):
    from google.auth.transport.requests import Request
    from google.oauth2 import id_token

    try:

        class BoundedRequest(Request):
            def __call__(self, url, method="GET", body=None, headers=None, timeout=5, **kwargs):
                return super().__call__(
                    url, method=method, body=body, headers=headers, timeout=5, **kwargs
                )

        return id_token.verify_oauth2_token(credential, BoundedRequest(), audience=client_id)
    except ValueError as error:
        raise HTTPException(401, "Thông tin đăng nhập Google không hợp lệ.") from error
    except Exception as error:
        # Network/certificate retrieval failures are not a successful login.
        raise HTTPException(503, "Chưa kết nối được Google. Vui lòng thử lại.") from error


def identity(request, payload):
    client_id = os.getenv("GOOGLE_CLIENT_ID", "")
    if not client_id:
        raise HTTPException(503, "Đăng nhập Google chưa được cấu hình.")
    key, _, _ = jwt_settings()
    try:
        proof = jwt.decode(
            request.cookies.get(COOKIE, ""), key, algorithms=["HS256"], audience="google-nonce"
        )
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Phiên đăng nhập Google đã hết hạn. Vui lòng thử lại.")
    claims = verify_google_token(payload.credential.get_secret_value(), client_id)
    if (
        claims.get("iss") not in ("accounts.google.com", "https://accounts.google.com")
        or claims.get("aud") != client_id
        or not secrets.compare_digest(str(claims.get("nonce", "")), proof["nonce"])
        or claims.get("email_verified") is not True
        or not claims.get("sub")
    ):
        raise HTTPException(401, "Thông tin đăng nhập Google không hợp lệ.")
    email = str(claims.get("email", "")).strip().lower()
    # Google is not authoritative for arbitrary third-party email addresses.
    if not email or (not email.endswith("@gmail.com") and not claims.get("hd")):
        raise HTTPException(400, "Hãy đăng ký và xác thực email này bằng mã trước khi sử dụng.")
    from pydantic import TypeAdapter, EmailStr

    try:
        email = str(TypeAdapter(EmailStr).validate_python(email))
    except ValueError:
        raise HTTPException(401, "Thông tin đăng nhập Google không hợp lệ.")
    return str(claims["sub"]), email


def google_user(session, subject, email):
    user = session.scalar(select(User).where(User.google_sub == subject).with_for_update())
    if user is None:
        if session.scalar(select(User.id).where(User.email == email)) is not None:
            raise HTTPException(
                409,
                "Email đã có tài khoản. Hãy đăng nhập bằng mật khẩu, mở Bảo mật tài khoản để liên kết Google.",
            )
        user = User(
            email=email,
            google_sub=subject,
            is_email_verified=True,
            password_hash=password_hash.hash(secrets.token_urlsafe(48)),
            role="customer",
        )
        session.add(user)
        try:
            session.flush()
        except IntegrityError:
            session.rollback()
            raise HTTPException(409, "Tài khoản vừa thay đổi. Vui lòng đăng nhập lại.")
    if not user.is_active:
        raise HTTPException(401, "Tài khoản không khả dụng.")
    return user
