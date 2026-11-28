import logging
import math
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from commerce_security import jwt_settings
from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import mail
from app.models import AuthAudit, AuthSession, EmailCode, User
from app.security import password_hash

GENERIC = {
    "message": "Nếu email phù hợp với yêu cầu, mã xác nhận sẽ được gửi. Vui lòng kiểm tra hộp thư."
}


def utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def code_key(email, purpose):
    return hashlib.sha256(f"{purpose}:{email}".encode()).hexdigest()


def digest(email, purpose, code):
    key, _, _ = jwt_settings()
    return hmac.new(key.encode(), f"{purpose}:{email}:{code}".encode(), hashlib.sha256).hexdigest()


def throttle(seconds, message):
    return HTTPException(
        429,
        message,
        headers={
            "Retry-After": str(max(1, math.ceil(seconds))),
            "X-Email-Delivery": mail.delivery_mode(),
        },
    )


def request_code(session: Session, email: str, purpose: str):
    if purpose == "reset":
        registered = session.scalar(
            select(User).where(User.email == email, User.is_active.is_(True))
        )
        if registered is None:
            raise HTTPException(
                404, "Email này chưa được đăng ký. Vui lòng kiểm tra lại hoặc tạo tài khoản."
            )
    mail.mail_settings()
    now = datetime.now(timezone.utc)
    key = code_key(email, purpose)
    record = session.scalar(select(EmailCode).where(EmailCode.key == key).with_for_update())
    if record is None:
        record = EmailCode(
            key=key,
            email=email,
            purpose=purpose,
            expires_at=now,
            requested_at=now - timedelta(minutes=2),
            window_start=now,
            sent_count=0,
            attempts=0,
        )
        session.add(record)
        try:
            session.flush()
        except IntegrityError:
            session.rollback()
            raise throttle(60, "Vui lòng chờ một phút trước khi gửi lại mã.")
    if utc(record.requested_at) + timedelta(seconds=60) > now:
        raise throttle(
            (utc(record.requested_at) + timedelta(seconds=60) - now).total_seconds(),
            "Vui lòng chờ hết thời gian trước khi gửi lại mã.",
        )
    if utc(record.window_start) + timedelta(hours=1) <= now:
        record.window_start, record.sent_count = now, 0
    if record.sent_count >= 6:
        raise throttle(
            (utc(record.window_start) + timedelta(hours=1) - now).total_seconds(),
            "Đã đạt giới hạn gửi mã. Vui lòng thử lại sau.",
        )
    code = f"{secrets.randbelow(1000000):06d}"
    record.reset_token_hash, record.reset_expires_at = None, None
    record.code_hash = digest(email, purpose, code)
    record.expires_at, record.requested_at = now + timedelta(minutes=10), now
    record.sent_count += 1
    record.attempts = 0
    user = session.scalar(select(User).where(User.email == email))
    eligible = (
        user is not None and user.is_active and (purpose == "reset" or not user.is_email_verified)
    )
    # Unknown/ineligible emails receive the same response and share the same limits.
    if not eligible:
        record.code_hash = None
    session.commit()
    if eligible:
        try:
            mail.send_code(email, code, purpose)
        except HTTPException:
            # Keep the cooldown but invalidate an undelivered code.
            session.execute(
                update(EmailCode)
                .where(EmailCode.key == key, EmailCode.code_hash == digest(email, purpose, code))
                .values(code_hash=None)
            )
            session.commit()
            logging.getLogger(__name__).warning("SMTP delivery failed; code invalidated")
            raise HTTPException(
                503,
                "Chưa gửi được mã xác nhận. Vui lòng thử lại sau.",
                headers={
                    "Retry-After": "60",
                    "X-Email-Delivery": mail.delivery_mode(),
                },
            )
    message = (
        {"message": "Mã xác nhận đã được gửi đến email đã đăng ký."}
        if purpose == "reset"
        else GENERIC
    )
    return {**message, "retry_after": 60, "expires_in": 600, "delivery_mode": mail.delivery_mode()}


def consume_code(session: Session, email: str, purpose: str, code: str):
    record = session.scalar(
        select(EmailCode).where(EmailCode.key == code_key(email, purpose)).with_for_update()
    )
    valid = (
        record is not None
        and record.code_hash is not None
        and record.attempts < 5
        and utc(record.expires_at) > datetime.now(timezone.utc)
    )
    if not valid or not hmac.compare_digest(record.code_hash, digest(email, purpose, code)):
        if record is not None:
            record.attempts += 1
            if record.attempts >= 5:
                record.code_hash = None
            session.commit()  # Failed attempts survive HTTP error/rollback.
        raise HTTPException(400, "Mã xác nhận không hợp lệ hoặc đã hết hạn.")
    user = session.scalar(select(User).where(User.email == email).with_for_update())
    if user is None or not user.is_active:
        raise HTTPException(400, "Mã xác nhận không hợp lệ hoặc đã hết hạn.")
    record.code_hash = None
    return user


def finish_reset(session: Session, user: User, password: str):
    user.password_hash = password_hash.hash(password)
    user.is_email_verified = True
    record = session.get(EmailCode, code_key(user.email, "reset"))
    record.code_hash, record.reset_token_hash, record.reset_expires_at = None, None, None
    session.execute(update(AuthSession).where(AuthSession.user_id == user.id).values(revoked=True))
    session.add(AuthAudit(user_id=user.id, event="PASSWORD_RESET"))
    session.commit()
    return {"message": "Đã đổi mật khẩu và đăng xuất các phiên cũ. Vui lòng đăng nhập lại."}


def reset_password(session: Session, email: str, code: str, password: str):
    return finish_reset(session, consume_code(session, email, "reset", code), password)


def verify_reset_code(session: Session, email: str, code: str):
    user = consume_code(session, email, "reset", code)
    record = session.get(EmailCode, code_key(email, "reset"))
    token = secrets.token_urlsafe(32)
    record.reset_token_hash = digest(email, "reset-grant", token)
    record.reset_expires_at = datetime.now(timezone.utc) + timedelta(minutes=5)
    session.commit()
    return {"reset_token": token, "expires_in": 300}


def reset_with_token(session: Session, email: str, token: str, password: str):
    record = session.scalar(
        select(EmailCode).where(EmailCode.key == code_key(email, "reset")).with_for_update()
    )
    if (
        record is None
        or record.reset_token_hash is None
        or record.reset_expires_at is None
        or utc(record.reset_expires_at) <= datetime.now(timezone.utc)
        or not hmac.compare_digest(record.reset_token_hash, digest(email, "reset-grant", token))
    ):
        raise HTTPException(
            400, "Phiên đặt lại mật khẩu không hợp lệ hoặc đã hết hạn. Vui lòng yêu cầu mã mới."
        )
    user = session.scalar(
        select(User)
        .where(User.email == email)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if user is None or not user.is_active:
        raise HTTPException(400, "Phiên đặt lại mật khẩu không hợp lệ hoặc đã hết hạn.")
    return finish_reset(session, user, password)
