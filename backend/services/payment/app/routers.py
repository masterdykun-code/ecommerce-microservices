import os
from uuid import UUID

from commerce_security import get_customer_id, require_internal_token
from fastapi import APIRouter, Depends, Header, HTTPException, Response
from sqlalchemy import or_, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_session
from app.models import Payment
from app.schemas import PaymentCreate, PaymentRead


router = APIRouter()


def _replay(payment: Payment, payload: PaymentCreate, key: str) -> Payment:
    expected_status = "SUCCEEDED" if payload.outcome == "success" else "FAILED"
    if (
        payment.order_id != payload.order_id
        or payment.customer_id != payload.customer_id
        or payment.amount != payload.amount
        or payment.currency != payload.currency
        or payment.status != expected_status
        or payment.idempotency_key != key
    ):
        raise HTTPException(
            status_code=409, detail="Order or idempotency key already has a different payment"
        )
    return payment


@router.post(
    "/internal/payments",
    response_model=PaymentRead,
    status_code=201,
    dependencies=[Depends(require_internal_token)],
)
def create_payment(
    payload: PaymentCreate,
    response: Response,
    idempotency_key: str = Header(alias="Idempotency-Key", min_length=1, max_length=128),
    session: Session = Depends(get_session),
) -> Payment:
    if not idempotency_key.strip() or idempotency_key != idempotency_key.strip():
        raise HTTPException(status_code=422, detail="Idempotency-Key must not be blank or padded")
    previous = session.scalar(
        select(Payment).where(
            or_(Payment.order_id == payload.order_id, Payment.idempotency_key == idempotency_key)
        )
    )
    if previous is not None:
        response.status_code = 200
        return _replay(previous, payload, idempotency_key)
    if (
        os.getenv("PAYMENT_PROVIDER", "mock") != "mock"
        or os.getenv("APP_ENV", "development") != "development"
    ):
        raise HTTPException(403, "Thanh toán mô phỏng chỉ dành cho kiểm thử local.")
    from app.models import PaymentSession

    if session.scalar(select(PaymentSession.id).where(PaymentSession.order_id == payload.order_id)):
        raise HTTPException(409, "Order already has a VNPAY session")
    payment = Payment(
        order_id=payload.order_id,
        customer_id=payload.customer_id,
        idempotency_key=idempotency_key,
        amount=payload.amount,
        currency=payload.currency,
        status="SUCCEEDED" if payload.outcome == "success" else "FAILED",
    )
    session.add(payment)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        previous = session.scalar(
            select(Payment).where(
                or_(
                    Payment.order_id == payload.order_id, Payment.idempotency_key == idempotency_key
                )
            )
        )
        if previous is None:
            raise HTTPException(
                status_code=409, detail="Payment conflict; retry the same request"
            ) from error
        response.status_code = 200
        return _replay(previous, payload, idempotency_key)
    session.refresh(payment)
    return payment


@router.get("/payments/{payment_id}", response_model=PaymentRead)
def get_payment(
    payment_id: UUID,
    customer_id: UUID = Depends(get_customer_id),
    session: Session = Depends(get_session),
) -> Payment:
    payment = session.scalar(
        select(Payment).where(Payment.id == payment_id, Payment.customer_id == customer_id)
    )
    if payment is None:
        raise HTTPException(status_code=404, detail="Payment not found")
    return payment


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
