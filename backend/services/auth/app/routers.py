import os
from uuid import UUID

from commerce_security import Principal, get_principal, unauthorized, bearer, require_internal_token
from fastapi import APIRouter, Body, Depends, HTTPException, Response, Request
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_session
from app.models import User, AuthSession, AuthAudit
from app.schemas import Credentials, RegisterRequest, TokenRead, UserRead
from app.security import dummy_hash, password_hash
from app.schemas import (
    EmailRequest,
    CodeRequest,
    ResetPasswordRequest,
    GoogleRequest,
    IntrospectionRequest,
    ProfileUpdate,
)
from app.recovery import (
    request_code,
    consume_code,
    reset_password,
    reset_with_token,
    verify_reset_code,
)
from app.sessions import create_token, inspect_token
from app import google_auth


router = APIRouter()


@router.post("/auth/register", response_model=UserRead, status_code=201)
def register(payload: RegisterRequest, session: Session = Depends(get_session)) -> User:
    user = User(
        email=str(payload.email),
        password_hash=password_hash.hash(payload.password.get_secret_value()),
        role="customer",
    )
    session.add(user)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(status_code=409, detail="Email is already registered") from error
    session.refresh(user)
    return user


@router.post("/auth/login", response_model=TokenRead)
def login(
    payload: Credentials, response: Response, session: Session = Depends(get_session)
) -> dict:
    user = session.scalar(select(User).where(User.email == str(payload.email)).with_for_update())
    encoded = user.password_hash if user else dummy_hash
    valid, replacement = password_hash.verify_and_update(
        payload.password.get_secret_value(), encoded
    )
    if not valid or user is None or not user.is_active:
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if (
        os.getenv("EMAIL_VERIFICATION_REQUIRED", "true").lower() == "true"
        and not user.is_email_verified
    ):
        raise HTTPException(403, "EMAIL_NOT_VERIFIED")
    if replacement is not None:
        user.password_hash = replacement
    return create_token(session, user, response)


@router.get("/auth/me", response_model=UserRead)
def me(
    principal: Principal = Depends(get_principal),
    credentials=Depends(bearer),
    session: Session = Depends(get_session),
) -> User:
    inspect_token(session, credentials.credentials)
    user = session.get(User, principal.user_id)
    if user is None or not user.is_active:
        raise unauthorized()
    return user


@router.get("/health", response_model=None)
def health(session: Session = Depends(get_session)) -> dict[str, str] | Response:
    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        session.rollback()
        return Response(
            content='{"status":"unhealthy","database":"unavailable"}',
            status_code=503,
            media_type="application/json",
        )
    return {"status": "ok", "database": "ok"}


@router.post("/auth/email/request-code", status_code=202)
def send_verification(payload: EmailRequest, session: Session = Depends(get_session)):
    return request_code(session, str(payload.email), "verify")


@router.post("/auth/email/verify", response_model=UserRead)
def verify_email(payload: CodeRequest, session: Session = Depends(get_session)):
    user = consume_code(session, str(payload.email), "verify", payload.code)
    user.is_email_verified = True
    session.add(AuthAudit(user_id=user.id, event="EMAIL_VERIFIED"))
    session.commit()
    return user


@router.post("/auth/password/request-code", status_code=202)
def forgot_password(payload: EmailRequest, session: Session = Depends(get_session)):
    return request_code(session, str(payload.email), "reset")


@router.post("/auth/password/reset")
def recover_password(payload: ResetPasswordRequest, session: Session = Depends(get_session)):
    if payload.reset_token is not None:
        return reset_with_token(
            session,
            str(payload.email),
            payload.reset_token.get_secret_value(),
            payload.password.get_secret_value(),
        )
    return reset_password(
        session, str(payload.email), payload.code, payload.password.get_secret_value()
    )


@router.get("/auth/google/config")
def google_config(response: Response):
    return google_auth.configuration(response)


@router.post("/auth/google", response_model=TokenRead)
def google_login(
    payload: GoogleRequest,
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
):
    subject, email = google_auth.identity(request, payload)
    user = google_auth.google_user(session, subject, email)
    result = create_token(session, user, response)
    response.delete_cookie(google_auth.COOKIE, path="/auth/google")
    return result


@router.post("/auth/google/link", response_model=UserRead)
def google_link(
    payload: GoogleRequest,
    request: Request,
    response: Response,
    credentials=Depends(bearer),
    principal: Principal = Depends(get_principal),
    session: Session = Depends(get_session),
):
    inspect_token(session, credentials.credentials)
    subject, email = google_auth.identity(request, payload)
    user = session.scalar(select(User).where(User.id == principal.user_id).with_for_update())
    if email != user.email:
        raise HTTPException(
            409, "Hãy chọn tài khoản Google có cùng email với tài khoản đang đăng nhập."
        )
    if user.google_sub and user.google_sub != subject:
        raise HTTPException(409, "Tài khoản đã liên kết với một danh tính Google khác.")
    user.google_sub, user.is_email_verified = subject, True
    session.add(AuthAudit(user_id=user.id, event="GOOGLE_LINKED"))
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "Tài khoản Google đã được liên kết.")
    response.delete_cookie(google_auth.COOKIE, path="/auth/google")
    return user


@router.post("/auth/logout", status_code=204)
def logout(
    credentials=Depends(bearer),
    principal: Principal = Depends(get_principal),
    session: Session = Depends(get_session),
):
    inspect_token(session, credentials.credentials)
    record = session.get(AuthSession, principal.session_id)
    record.revoked = True
    session.add(AuthAudit(user_id=principal.user_id, event="LOGOUT"))
    session.commit()
    return Response(status_code=204)


@router.post("/auth/logout-all", status_code=204)
def logout_all(
    credentials=Depends(bearer),
    principal: Principal = Depends(get_principal),
    session: Session = Depends(get_session),
):
    from sqlalchemy import update

    inspect_token(session, credentials.credentials)
    session.execute(
        update(AuthSession).where(AuthSession.user_id == principal.user_id).values(revoked=True)
    )
    session.add(AuthAudit(user_id=principal.user_id, event="LOGOUT_ALL"))
    session.commit()
    return Response(status_code=204)


@router.post(
    "/internal/auth/introspect",
    dependencies=[Depends(require_internal_token)],
    include_in_schema=False,
)
def introspect(payload: IntrospectionRequest, session: Session = Depends(get_session)):
    return inspect_token(session, payload.token.get_secret_value())


@router.post(
    "/internal/auth/review-names",
    dependencies=[Depends(require_internal_token)],
    include_in_schema=False,
)
def review_names(
    customer_ids: list[UUID] = Body(min_length=1, max_length=100),
    session: Session = Depends(get_session),
) -> dict[UUID, str]:
    rows = session.execute(select(User.id, User.full_name).where(User.id.in_(customer_ids)))
    # Public attribution uses the profile name only, never the email or shipping contact.
    return {uid: name.strip() for uid, name in rows if name and name.strip()}


@router.post("/auth/password/verify-code")
def verify_password_code(
    payload: CodeRequest, response: Response, session: Session = Depends(get_session)
):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return verify_reset_code(session, str(payload.email), payload.code)


@router.patch("/auth/me", response_model=UserRead)
def update_profile(
    payload: ProfileUpdate,
    credentials=Depends(bearer),
    principal: Principal = Depends(get_principal),
    session: Session = Depends(get_session),
):
    inspect_token(session, credentials.credentials)
    user = session.scalar(
        select(User)
        .where(User.id == principal.user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if user is None or not user.is_active:
        raise unauthorized()
    changes = payload.model_dump(exclude_unset=True)
    from app.phone import apply_profile_phone, commit_phone

    if "phone" in changes:
        apply_profile_phone(session, user, changes.pop("phone"))
    for field, value in changes.items():
        setattr(user, field, value)
    session.add(AuthAudit(user_id=user.id, event="PROFILE_UPDATED"))
    commit_phone(session)
    session.refresh(user)
    return user


@router.get(
    "/internal/auth/notification-contact",
    dependencies=[Depends(require_internal_token)],
    include_in_schema=False,
)
def notification_contact(customer_id: str, session: Session = Depends(get_session)):
    try:
        user_id = UUID(customer_id)
    except ValueError:
        raise HTTPException(422, "Invalid customer ID")
    user = session.get(User, user_id)
    if user is None:
        raise HTTPException(404, "Notification recipient not found")
    return {
        "customer_id": str(user.id),
        "email": user.email,
        "eligible": bool(user.is_active and user.is_email_verified),
    }
