"""Remove expired temporary auth data; dry run unless --apply is supplied."""

import argparse
from datetime import datetime, timedelta, timezone
import json
from sqlalchemy import and_, or_, select, delete
from app.database import SessionLocal
from app.models import AuthSession, EmailCode, PhoneChangeChallenge


def cleanup(db, *, now=None, keep_days=1, apply=False, batch_size=500):
    if keep_days < 1 or not 1 <= batch_size <= 5000:
        raise ValueError("Invalid cleanup settings")
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=keep_days)
    rules = (
        (AuthSession, AuthSession.id, AuthSession.expires_at < cutoff),
        (
            EmailCode,
            EmailCode.key,
            and_(
                EmailCode.expires_at < cutoff,
                EmailCode.requested_at < cutoff,
                or_(EmailCode.reset_expires_at.is_(None), EmailCode.reset_expires_at < cutoff),
            ),
        ),
        (
            PhoneChangeChallenge,
            PhoneChangeChallenge.user_id,
            and_(
                PhoneChangeChallenge.expires_at < cutoff, PhoneChangeChallenge.requested_at < cutoff
            ),
        ),
    )
    result = {}
    for model, key, predicate in rules:
        ids = list(db.scalars(select(key).where(predicate).order_by(key).limit(batch_size)))
        result[model.__tablename__] = len(ids)
        if apply and ids:
            db.execute(delete(model).where(key.in_(ids), predicate))
    if apply:
        db.commit()
    else:
        db.rollback()
    return {"applied": apply, "keep_days": keep_days, "counts": result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--keep-days", type=int, default=1)
    parser.add_argument("--batch-size", type=int, default=500)
    args = parser.parse_args()
    with SessionLocal() as db:
        print(
            json.dumps(
                cleanup(db, keep_days=args.keep_days, apply=args.apply, batch_size=args.batch_size)
            )
        )


if __name__ == "__main__":
    main()
