from commerce_security import Principal, get_principal, unauthorized
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_session
from app.models import User
from app.schemas import Credentials, RegisterRequest, TokenRead, UserRead
from app.security import dummy_hash, issue_token, password_hash


router = APIRouter()


@router.post("/auth/register", response_model=UserRead, status_code=201)
def register(payload: RegisterRequest, session: Session = Depends(get_session)) -> User:
    user = User(email=str(payload.email), password_hash=password_hash.hash(payload.password.get_secret_value()), role="customer")
    session.add(user)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(status_code=409, detail="Email is already registered") from error
    session.refresh(user)
    return user


@router.post("/auth/login", response_model=TokenRead)
def login(payload: Credentials, response: Response, session: Session = Depends(get_session)) -> dict:
    user = session.scalar(select(User).where(User.email == str(payload.email)))
    encoded = user.password_hash if user else dummy_hash
    valid, replacement = password_hash.verify_and_update(payload.password.get_secret_value(), encoded)
    if not valid or user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Invalid email or password", headers={"WWW-Authenticate": "Bearer"})
    token, lifetime = issue_token(user.id, user.role)
    if replacement is not None:
        user.password_hash = replacement
        session.commit()
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return {"access_token": token, "token_type": "bearer", "expires_in": lifetime}


@router.get("/auth/me", response_model=UserRead)
def me(principal: Principal = Depends(get_principal), session: Session = Depends(get_session)) -> User:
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
        return Response(content='{"status":"unhealthy","database":"unavailable"}', status_code=503, media_type="application/json")
    return {"status": "ok", "database": "ok"}
