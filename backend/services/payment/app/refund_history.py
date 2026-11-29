"""Read-only history of retired provider refund requests."""

from commerce_security import require_admin
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.database import get_session
from app.models import Refund

router = APIRouter()


@router.get("/payments/admin/refunds", dependencies=[Depends(require_admin)])
def list_refunds(
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_session),
):
    fields = (
        "id",
        "order_id",
        "payment_id",
        "customer_id",
        "amount",
        "currency",
        "status",
        "provider",
        "provider_transaction_id",
        "response_code",
        "last_error",
        "created_at",
        "confirmed_at",
    )
    return [
        {key: getattr(row, key) for key in fields}
        for row in db.scalars(
            select(Refund).order_by(Refund.created_at.desc(), Refund.id).offset(offset).limit(limit)
        )
    ]
