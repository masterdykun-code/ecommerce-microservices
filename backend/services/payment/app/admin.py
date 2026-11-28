"""Admin projection only: no signed URLs, secrets or arbitrary status edits."""

from datetime import datetime, timezone
import re
from uuid import UUID
from commerce_security import require_admin
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import String, and_, cast, func, or_, select
from sqlalchemy.orm import Session
from app.database import get_session
from app.models import PaymentSession
from app.vnpay import query_retry_after, utc

router = APIRouter(dependencies=[Depends(require_admin)])


def present_admin(row):
    now = datetime.now(timezone.utc)
    return {
        "id": row.id,
        "order_id": row.order_id,
        "customer_id": row.customer_id,
        "amount": str(row.amount),
        "currency": row.currency,
        "status": row.status,
        "provider": "vnpay_sandbox",
        "provider_transaction_id": row.provider_transaction_id,
        "response_code": row.response_code,
        "last_error": row.last_error,
        "created_at": utc(row.created_at),
        "expires_at": utc(row.expires_at),
        "confirmed_at": utc(row.confirmed_at) if row.confirmed_at else None,
        "last_queried_at": utc(row.last_queried_at) if row.last_queried_at else None,
        "needs_attention": bool(
            row.last_error or (row.status == "PENDING" and utc(row.expires_at) <= now)
        ),
        "retry_after": query_retry_after(row, now),
    }


@router.get("/payments/admin/sessions")
def sessions(
    status: str | None = Query(None, pattern="^(PENDING|SUCCEEDED|FAILED)$"),
    search: str | None = Query(None, max_length=120),
    attention: bool = False,
    since: datetime | None = None,
    until: datetime | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    session: Session = Depends(get_session),
):
    for value in (since, until):
        if value is not None and value.tzinfo is None:
            raise HTTPException(422, "Filter dates require a timezone")
    if since and until and since >= until:
        raise HTTPException(422, "Invalid time range")
    statement = select(PaymentSession)
    if status:
        statement = statement.where(PaymentSession.status == status)
    if since:
        statement = statement.where(PaymentSession.created_at >= since)
    if until:
        statement = statement.where(PaymentSession.created_at < until)
    attention_filter = or_(
        PaymentSession.last_error.is_not(None),
        and_(
            PaymentSession.status == "PENDING",
            PaymentSession.expires_at <= datetime.now(timezone.utc),
        ),
    )
    if attention:
        statement = statement.where(attention_filter)
    if search and search.strip():
        term = search.strip().lstrip("#")
        predicates = [PaymentSession.provider_transaction_id.contains(term, autoescape=True)]
        compact = term.replace("-", "")
        if re.fullmatch(r"[a-fA-F0-9]{4,32}", compact):
            predicates.extend(
                func.replace(cast(column, String), "-", "").ilike(compact + "%")
                for column in (PaymentSession.id, PaymentSession.order_id)
            )
        statement = statement.where(or_(*predicates))
    total = session.scalar(select(func.count()).select_from(statement.subquery()))
    rows = session.scalars(
        statement.order_by(PaymentSession.created_at.desc(), PaymentSession.id)
        .offset(offset)
        .limit(limit)
    )
    counts = dict(
        session.execute(
            select(PaymentSession.status, func.count()).group_by(PaymentSession.status)
        ).all()
    )
    summary = {state: counts.get(state, 0) for state in ("PENDING", "SUCCEEDED", "FAILED")}
    summary["attention"] = session.scalar(
        select(func.count()).select_from(PaymentSession).where(attention_filter)
    )
    return {
        "items": [present_admin(row) for row in rows],
        "total": total,
        "offset": offset,
        "limit": limit,
        "summary": summary,
    }


@router.get("/payments/admin/sessions/{session_id}")
def session_detail(session_id: UUID, session: Session = Depends(get_session)):
    row = session.get(PaymentSession, session_id)
    if not row:
        raise HTTPException(404, "Payment session not found")
    return present_admin(row)
