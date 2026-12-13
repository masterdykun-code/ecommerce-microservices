"""Durable VNPAY sessions. The browser return URL never confirms a payment."""

from datetime import datetime, timedelta, timezone
from ipaddress import ip_address
from uuid import UUID

from commerce_security import get_customer_id, require_internal_token
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_session
from app.ipn import apply_result
from app.models import Payment, PaymentSession
from app.schemas import SessionCreate, SessionRead
from app import vnpay

router = APIRouter()


def present(record):
    pending = record.status == "PENDING" and vnpay.utc(record.expires_at) > datetime.now(
        timezone.utc
    )
    return SessionRead(
        id=record.id,
        order_id=record.order_id,
        customer_id=record.customer_id,
        amount=record.amount,
        currency=record.currency,
        status=record.status,
        expires_at=vnpay.utc(record.expires_at),
        payment_url=vnpay.payment_url(record) if pending else None,
        paid_at=(record.provider_paid_at or record.confirmed_at)
        if record.status == "SUCCEEDED"
        else None,
        paid_at_estimated=record.provider_paid_at is None,
    )


@router.get("/payments/config")
def configuration():
    configured = False
    try:
        vnpay.settings()
        configured = True
    except HTTPException:
        pass
    return {"provider": vnpay.provider(), "configured": configured, "test_mode": True}


@router.post(
    "/internal/payments/vnpay/sessions",
    response_model=SessionRead,
    dependencies=[Depends(require_internal_token)],
)
def create_session(payload: SessionCreate, session: Session = Depends(get_session)):
    terminal, _, _ = vnpay.settings()
    vnpay.encoded_amount(payload.amount)
    if payload.expires_at.tzinfo is None:
        raise HTTPException(422, "Payment expiration requires a timezone")
    try:
        client_ip = str(ip_address(payload.client_ip))
    except ValueError as error:
        raise HTTPException(422, "Invalid client IP") from error
    previous = session.scalar(
        select(PaymentSession).where(PaymentSession.order_id == payload.order_id)
    )
    if previous:
        return replay(previous, payload)
    if session.scalar(select(Payment.id).where(Payment.order_id == payload.order_id)):
        raise HTTPException(409, "Order already has a different payment")
    now = datetime.now(timezone.utc).replace(microsecond=0)
    expires = min(payload.expires_at, now + timedelta(minutes=15)).replace(microsecond=0)
    if expires <= now:
        raise HTTPException(409, "Payment hold has expired")
    record = PaymentSession(
        order_id=payload.order_id,
        customer_id=payload.customer_id,
        amount=payload.amount,
        currency=payload.currency,
        status="PENDING",
        client_ip=client_ip,
        merchant_code=terminal,
        created_at=now,
        expires_at=expires,
    )
    session.add(record)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        previous = session.scalar(
            select(PaymentSession).where(PaymentSession.order_id == payload.order_id)
        )
        if previous:
            return replay(previous, payload)
        raise HTTPException(409, "Payment session conflict")
    return present(record)


def replay(record, payload):
    if (
        record.customer_id != payload.customer_id
        or record.amount != payload.amount
        or record.currency != payload.currency
    ):
        raise HTTPException(409, "Payment session does not match the order")
    return present(record)


@router.get("/payments/vnpay/sessions/{session_id}", response_model=SessionRead)
def own_session(
    session_id: UUID,
    customer_id: UUID = Depends(get_customer_id),
    session: Session = Depends(get_session),
):
    record = session.scalar(
        select(PaymentSession).where(
            PaymentSession.id == session_id, PaymentSession.customer_id == customer_id
        )
    )
    if not record:
        raise HTTPException(404, "Payment session not found")
    return present(record)


@router.get(
    "/internal/payments/vnpay/orders/{order_id}",
    response_model=SessionRead,
    dependencies=[Depends(require_internal_token)],
)
def read_session(order_id: UUID, customer_id: UUID, session: Session = Depends(get_session)):
    record = session.scalar(
        select(PaymentSession)
        .where(PaymentSession.order_id == order_id, PaymentSession.customer_id == customer_id)
        .with_for_update()
    )
    if not record:
        raise HTTPException(404, "Payment session not found")
    return refresh_record(session, record)


def refresh_record(session, record):
    now = datetime.now(timezone.utc)
    due = record.status == "PENDING" and vnpay.utc(record.expires_at) <= now
    if not due:
        return present(record)
    remaining = vnpay.query_retry_after(record, now)
    if remaining:
        return present(record)
    record_id = record.id
    record.last_queried_at = now
    session.commit()
    # Query without holding the row lock; an IPN can arrive while the provider responds.
    try:
        result = vnpay.query_transaction(record)
    except HTTPException as error:
        record = session.scalar(
            select(PaymentSession)
            .where(PaymentSession.id == record_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if record.status != "PENDING":
            return present(record)
        if not record.last_error or record.last_error.startswith("QUERY_"):
            record.last_error = (
                error.diagnostic if isinstance(error, vnpay.QueryError) else "QUERY_UNAVAILABLE"
            )
        session.commit()
        raise
    record = session.scalar(
        select(PaymentSession)
        .where(PaymentSession.id == record_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    acknowledgement = apply_result(session, record, result)
    if acknowledgement["RspCode"] not in ("00", "02"):
        if not record.last_error:
            record.last_error = "QUERY_NOT_FINAL_OR_MISMATCHED"
        session.commit()
        raise HTTPException(503, "Giao dịch chưa có kết quả chắc chắn; tiếp tục đối soát.")
    # A verified query matching the immutable ledger resolves the diagnostic flag.
    record.last_error = None
    session.commit()
    return present(record)
