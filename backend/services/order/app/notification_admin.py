"""Hold queued emails without deleting them or sending any email."""

import argparse
from datetime import datetime
import json
from sqlalchemy import select
from app.database import SessionLocal
from app.models import NotificationOutbox


def hold_before(db, before, *, apply=False):
    if before.tzinfo is None:
        raise ValueError("A timezone is required")
    rows = list(
        db.scalars(
            select(NotificationOutbox)
            .where(
                NotificationOutbox.created_at < before,
                NotificationOutbox.status.in_(("PENDING", "DEAD")),
            )
            .with_for_update()
        )
    )
    counts = {}
    for row in rows:
        counts[row.kind] = counts.get(row.kind, 0) + 1
        if apply:
            row.status = "HELD"
            row.last_error = "HELD_BY_OPERATOR"
            row.lease_token, row.locked_until = None, None
    if apply:
        db.commit()
    else:
        db.rollback()
    return {"held": len(rows), "kinds": counts, "applied": apply}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", required=True, help="ISO timestamp including timezone")
    parser.add_argument("--apply", action="store_true", help="Without this flag, only show counts")
    args = parser.parse_args()
    with SessionLocal() as db:
        print(json.dumps(hold_before(db, datetime.fromisoformat(args.before), apply=args.apply)))


if __name__ == "__main__":
    main()
