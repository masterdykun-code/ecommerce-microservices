"""Account phone changes authorized by email; no SMS delivery or phone OTP."""

import hmac
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from commerce_security import Principal, bearer, get_principal, require_internal_token, unauthorized
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import mail
from app.database import get_session
from app.models import AuthAudit, PhoneChangeChallenge, User
from app.phone_numbers import normalize_phone
from app.recovery import digest, utc
from app.schemas import PhoneChangeRequest, PhoneChangeConfirm, UserRead
from app.sessions import inspect_token

router = APIRouter()


def active_user(
    credentials=Depends(bearer),
    principal: Principal = Depends(get_principal),
    session: Session = Depends(get_session),
):
    inspect_token(session, credentials.credentials)
    user = session.get(User, principal.user_id)
    if user is None or not user.is_active:
        raise unauthorized()
    return user


def lock_user(session, user_id):
    # All phone writers take this lock first, including initial profile assignment.
    user = session.scalar(
        select(User)
        .where(User.id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if user is None or not user.is_active:
        raise unauthorized()
    return user


def code_digest(record, code):
    binding = (
        f"phone_change:{record.user_id}:{record.previous_phone}:{record.phone}:{record.request_id}"
    )
    return digest(record.email, binding, code)


def phone_in_use():
    return HTTPException(
        409, "Số điện thoại này đã được sử dụng bởi tài khoản khác. Vui lòng chọn số khác."
    )


def ensure_phone_available(session, user_id, phone):
    owner = session.scalar(select(User.id).where(User.phone == phone, User.id != user_id).limit(1))
    if owner is not None:
        raise phone_in_use()


def is_phone_conflict(error):
    constraint = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
    return constraint == "uq_users_phone" or "UNIQUE constraint failed: users.phone" in str(
        error.orig
    )


def commit_phone(session):
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        if is_phone_conflict(error):
            raise phone_in_use() from error
        raise


def apply_profile_phone(session, user, phone):
    if user.phone and phone != user.phone:
        if phone is None:
            raise HTTPException(
                409,
                "Không thể xóa số điện thoại đã lưu. Bạn chỉ có thể thay đổi số qua xác nhận email.",
            )
        raise HTTPException(
            409, "Để đổi số điện thoại, hãy xác nhận bằng mã gửi tới email tài khoản."
        )
    if phone is not None:
        ensure_phone_available(session, user.id, phone)
    user.phone = phone


@router.post("/auth/phone/change/request-code", status_code=202)
def request_phone_change(
    payload: PhoneChangeRequest,
    response: Response,
    user: User = Depends(active_user),
    session: Session = Depends(get_session),
):
    user = lock_user(session, user.id)
    if not user.phone:
        raise HTTPException(
            409, "Lần đầu thêm số điện thoại, hãy lưu trực tiếp trong hồ sơ; không cần mã xác nhận."
        )
    if user.phone == payload.phone:
        raise HTTPException(409, "Số điện thoại này đang được dùng trong tài khoản của bạn.")
    ensure_phone_available(session, user.id, payload.phone)
    now = datetime.now(timezone.utc)
    record = session.scalar(
        select(PhoneChangeChallenge)
        .where(PhoneChangeChallenge.user_id == user.id)
        .with_for_update()
    )
    if record is None:
        record = PhoneChangeChallenge(
            user_id=user.id,
            window_start=now,
            requested_at=now - timedelta(minutes=2),
            sent_count=0,
            attempts=0,
        )
        session.add(record)
    if utc(record.requested_at) + timedelta(seconds=60) > now:
        raise HTTPException(
            429, "Vui lòng chờ một phút trước khi gửi lại mã email.", headers={"Retry-After": "60"}
        )
    if utc(record.window_start) + timedelta(hours=1) <= now:
        record.window_start, record.sent_count = now, 0
    if record.sent_count >= 6:
        raise HTTPException(429, "Đã đạt giới hạn gửi mã email. Vui lòng thử lại sau.")
    code = f"{secrets.randbelow(1000000):06d}"
    record.request_id, record.previous_phone, record.phone, record.email = (
        uuid4(),
        user.phone,
        payload.phone,
        user.email,
    )
    record.code_hash = code_digest(record, code)
    record.requested_at, record.expires_at = now, now + timedelta(minutes=10)
    record.sent_count += 1
    record.attempts = 0
    request_id, email = record.request_id, record.email
    session.commit()  # Release DB locks before contacting SMTP.
    try:
        mail.send_code(email, code, "phone_change")
    except HTTPException:
        # A later resend must never be invalidated by this request's failed delivery.
        lock_user(session, user.id)
        current = session.scalar(
            select(PhoneChangeChallenge)
            .where(PhoneChangeChallenge.user_id == user.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if current.request_id == request_id:
            current.code_hash = None
            current.expires_at = now
        session.commit()
        raise
    response.headers["Cache-Control"] = "no-store"
    return {
        "challenge_id": request_id,
        "phone": payload.phone,
        "expires_in": 600,
        "retry_after": 60,
        "message": "Đã gửi mã xác nhận thay đổi số điện thoại tới email tài khoản của bạn.",
    }


@router.post("/auth/phone/change/confirm", response_model=UserRead)
def confirm_phone_change(
    payload: PhoneChangeConfirm,
    response: Response,
    user: User = Depends(active_user),
    session: Session = Depends(get_session),
):
    user = lock_user(session, user.id)
    record = session.scalar(
        select(PhoneChangeChallenge)
        .where(PhoneChangeChallenge.user_id == user.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    now = datetime.now(timezone.utc)
    invalid = "Mã email không hợp lệ hoặc đã hết hạn."
    if (
        record is None
        or record.request_id != payload.challenge_id
        or record.phone != payload.phone
        or record.previous_phone != user.phone
        or record.email != user.email
        or not record.code_hash
        or record.attempts >= 5
        or utc(record.expires_at) <= now
    ):
        raise HTTPException(400, invalid)
    if not hmac.compare_digest(record.code_hash, code_digest(record, payload.code)):
        record.attempts += 1
        if record.attempts >= 5:
            record.code_hash, record.expires_at = None, now
        session.commit()
        raise HTTPException(400, invalid)
    ensure_phone_available(session, user.id, record.phone)
    user.phone = record.phone
    record.code_hash, record.expires_at = None, now
    session.add(AuthAudit(user_id=user.id, event="PHONE_CHANGED"))
    commit_phone(session)
    session.refresh(user)
    response.headers["Cache-Control"] = "no-store"
    return user


@router.get(
    "/internal/auth/phone-eligibility",
    dependencies=[Depends(require_internal_token)],
    include_in_schema=False,
)
def phone_eligibility(
    customer_id: UUID,
    phone: str = Query(min_length=9, max_length=30),
    session: Session = Depends(get_session),
):
    try:
        canonical = normalize_phone(phone)
        if canonical is None:
            raise ValueError("Phone is required")
    except ValueError:
        raise HTTPException(422, "Số điện thoại không hợp lệ.")
    user = session.get(User, customer_id)
    eligible = bool(user and user.is_active and user.phone == canonical)
    return {"customer_id": customer_id, "phone": canonical, "matches_account": eligible}
