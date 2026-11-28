"""Subtract only the purchased cart units, atomically and once per paid order."""

import hashlib
import json
from datetime import timezone
from uuid import UUID

from commerce_security import require_internal_token
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_session
from app.models import CartCompletion, CartItem
from app.schemas import CartCompletionRead, CartCompletionRequest

router = APIRouter()


def utc(value):
    return (
        value.replace(tzinfo=timezone.utc)
        if value.tzinfo is None
        else value.astimezone(timezone.utc)
    )


def receipt(record):
    return {
        "order_id": record.order_id,
        "customer_id": record.customer_id,
        "status": "APPLIED",
        "removed_items": record.removed_items,
    }


@router.post(
    "/internal/carts/{customer_id}/complete-checkout",
    response_model=CartCompletionRead,
    dependencies=[Depends(require_internal_token)],
    include_in_schema=False,
)
def complete_checkout(
    customer_id: UUID, payload: CartCompletionRequest, session: Session = Depends(get_session)
):
    body = payload.model_dump(mode="json")
    body["items"] = sorted(body["items"], key=lambda item: item["product_id"])
    fingerprint = hashlib.sha256(
        json.dumps(
            {"customer_id": str(customer_id), **body}, sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()
    prior = session.get(CartCompletion, payload.order_id)
    if prior:
        if prior.customer_id != customer_id or prior.payload_hash != fingerprint:
            raise HTTPException(409, "Order cleanup payload changed")
        return receipt(prior)
    record = CartCompletion(
        order_id=payload.order_id,
        customer_id=customer_id,
        payload_hash=fingerprint,
        removed_items=[],
    )
    session.add(record)
    try:
        session.flush()  # Claim the unique order ID before mutating any cart line.
    except IntegrityError:
        session.rollback()
        prior = session.get(CartCompletion, payload.order_id)
        if prior is None or prior.customer_id != customer_id or prior.payload_hash != fingerprint:
            raise HTTPException(409, "Cart cleanup conflict")
        return receipt(prior)
    removed = []
    for line in sorted(payload.items, key=lambda item: item.product_id):
        item = session.scalar(
            select(CartItem)
            .where(CartItem.customer_id == customer_id, CartItem.product_id == line.product_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if item is None:
            continue
        if line.generation is not None:
            if item.generation != line.generation:
                continue  # Deleted/re-added cart items are a new intent.
            eligible = max(0, line.added_through - item.removed_total)
        else:
            # Existing orders lack generation metadata. Only an unchanged pre-order
            # line is safe to reconcile; newer edits/re-additions are preserved.
            if utc(item.created_at) > utc(payload.legacy_before) or utc(item.updated_at) > utc(
                payload.legacy_before
            ):
                continue
            eligible = item.quantity
        quantity = min(item.quantity, line.quantity, eligible)
        if not quantity:
            continue
        removed.append({"product_id": line.product_id, "quantity": quantity})
        if item.quantity == quantity:
            session.delete(item)
        else:
            item.quantity -= quantity
            item.removed_total += quantity
    record.removed_items = removed
    session.commit()
    return receipt(record)
