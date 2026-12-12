from uuid import UUID

from commerce_security import Principal, bearer, require_admin
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.database import get_session
from app.models import AuthAudit, AuthSession, User
from app.phone_numbers import normalize_phone
from app.schemas import AdminCustomerPage, AdminCustomerRead, CustomerStatusUpdate
from app.sessions import inspect_token


def require_active_admin(
    response: Response,
    actor: Principal = Depends(require_admin),
    credentials=Depends(bearer),
    session: Session = Depends(get_session),
) -> Principal:
    inspect_token(session, credentials.credentials)
    response.headers["Cache-Control"] = "no-store"
    return actor


router = APIRouter(prefix="/auth/admin", dependencies=[Depends(require_active_admin)])


@router.get("/customers", response_model=AdminCustomerPage)
def list_customers(
    search: str = Query("", max_length=320),
    active: bool | None = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    session: Session = Depends(get_session),
):
    statement = select(User).where(User.role == "customer")
    if active is not None:
        statement = statement.where(User.is_active == active)
    term = search.strip()
    if term:
        predicates = [
            User.full_name.icontains(term, autoescape=True),
            User.email.icontains(term, autoescape=True),
            User.phone.icontains(term, autoescape=True),
        ]
        try:
            canonical = normalize_phone(term)
        except ValueError:
            canonical = None
        if canonical and canonical != term:
            predicates.append(User.phone == canonical)
        statement = statement.where(or_(*predicates))
    customers = list(
        session.scalars(
            statement.order_by(User.created_at.desc(), User.id).offset(offset).limit(limit + 1)
        )
    )
    return {"items": customers[:limit], "has_more": len(customers) > limit}


@router.patch("/customers/{customer_id}/status", response_model=AdminCustomerRead)
def change_customer_status(
    customer_id: UUID,
    payload: CustomerStatusUpdate,
    actor: Principal = Depends(require_active_admin),
    session: Session = Depends(get_session),
) -> User:
    customer = session.scalar(
        select(User).where(User.id == customer_id, User.role == "customer").with_for_update()
    )
    if customer is None:
        raise HTTPException(404, "Không tìm thấy tài khoản khách hàng.")
    if customer.is_active == payload.is_active:
        return customer

    customer.is_active = payload.is_active
    if not customer.is_active:
        session.execute(
            update(AuthSession)
            .where(AuthSession.user_id == customer.id, AuthSession.revoked.is_(False))
            .values(revoked=True)
        )
    session.add(
        AuthAudit(
            user_id=customer.id,
            actor_id=actor.user_id,
            event="CUSTOMER_UNLOCKED" if customer.is_active else "CUSTOMER_LOCKED",
            note=payload.reason,
        )
    )
    session.commit()
    return customer


@router.get("/audit")
def customer_audit_entries(
    limit: int = Query(50, ge=1, le=100),
    session: Session = Depends(get_session),
):
    entries = session.scalars(
        select(AuthAudit)
        .where(AuthAudit.actor_id.is_not(None))
        .order_by(AuthAudit.created_at.desc(), AuthAudit.id)
        .limit(limit)
    )
    return [
        {
            "id": entry.id,
            "actor_id": entry.actor_id,
            "target_id": entry.user_id,
            "action": entry.event,
            "note": entry.note,
            "changed_fields": ["Trạng thái tài khoản"],
            "created_at": entry.created_at,
        }
        for entry in entries
    ]
