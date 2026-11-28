from commerce_security import require_admin
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.database import get_session
from app.models import AdminAudit

router = APIRouter()


@router.get("/orders/admin/audit", dependencies=[Depends(require_admin)])
def audit_entries(
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    session: Session = Depends(get_session),
):
    entries = session.scalars(
        select(AdminAudit)
        .order_by(AdminAudit.created_at.desc(), AdminAudit.id)
        .offset(offset)
        .limit(limit)
    )
    return [
        {
            "id": entry.id,
            "actor_id": entry.actor_id,
            "action": entry.action,
            "target_id": entry.target_id,
            "note": entry.note,
            "changed_fields": entry.changed_fields,
            "created_at": entry.created_at,
        }
        for entry in entries
    ]
