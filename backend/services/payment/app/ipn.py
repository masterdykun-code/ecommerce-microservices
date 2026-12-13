"""Verify and persist signed VNPAY notifications in the Payment database."""

from datetime import datetime, timezone
import re
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app import vnpay
from app.database import get_session
from app.models import Payment, PaymentSession


router = APIRouter()


def apply_result(session, record, params):
    terminal, _, _ = vnpay.settings(record.merchant_code)
    if params.get("vnp_TmnCode") != terminal or params.get("vnp_TxnRef") != record.id.hex:
        return {"RspCode": "01", "Message": "Payment not found"}
    amount = params.get("vnp_Amount", "")
    if (
        not isinstance(amount, str)
        or not re.fullmatch(r"[0-9]{1,12}", amount)
        or int(amount) != int(vnpay.encoded_amount(record.amount))
    ):
        return {"RspCode": "04", "Message": "Invalid amount"}
    if params.get("vnp_CurrCode", "VND") != record.currency:
        return {"RspCode": "04", "Message": "Invalid currency"}
    code, state = params.get("vnp_ResponseCode"), params.get("vnp_TransactionStatus")
    if not isinstance(code, str) or not re.fullmatch(r"[0-9]{2}", code):
        return {"RspCode": "99", "Message": "Invalid response code"}
    if state == "00" and code == "00":
        target = "SUCCEEDED"
    elif state == "02" and code != "00":
        target = "FAILED"
    elif state == "02" and params.get("vnp_Command") == "querydr" and code == "00":
        target = "FAILED"
    else:
        return {"RspCode": "99", "Message": "Payment result not terminal"}
    transaction = params.get("vnp_TransactionNo", "")
    if target == "SUCCEEDED" and (
        not isinstance(transaction, str)
        or not re.fullmatch(r"[0-9]{1,100}", transaction)
        or int(transaction) == 0
    ):
        return {"RspCode": "99", "Message": "Invalid provider transaction"}
    if record.status != "PENDING":
        if record.status != target or (
            target == "SUCCEEDED" and record.provider_transaction_id != transaction
        ):
            record.last_error = "Conflicting provider result; manual reconciliation required."
            session.commit()
            return {"RspCode": "99", "Message": "Conflicting payment result"}
        return {"RspCode": "02", "Message": "Payment already confirmed"}
    if target == "SUCCEEDED":
        pay_date = params.get("vnp_PayDate")
        if pay_date:
            try:
                record.provider_paid_at = (
                    datetime.strptime(pay_date, "%Y%m%d%H%M%S")
                    .replace(tzinfo=vnpay.VN_TIME)
                    .astimezone(timezone.utc)
                )
            except (ValueError, TypeError):
                return {"RspCode": "99", "Message": "Invalid provider payment date"}
        record.provider_transaction_id = transaction
    record.status, record.response_code = target, code
    record.confirmed_at = datetime.now(timezone.utc)
    record.last_error = None
    session.add(
        Payment(
            id=record.id,
            order_id=record.order_id,
            customer_id=record.customer_id,
            idempotency_key="vnpay:" + record.order_id.hex,
            amount=record.amount,
            currency=record.currency,
            status=target,
        )
    )
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        return {"RspCode": "99", "Message": "Payment conflict; retry notification"}
    return {"RspCode": "00", "Message": "Confirm success"}


@router.get("/payments/vnpay/ipn")
def receive_ipn(request: Request, session: Session = Depends(get_session)):
    pairs = [
        (key, value) for key, value in request.query_params.multi_items() if key.startswith("vnp_")
    ]
    if len({key for key, value in pairs}) != len(pairs):
        return {"RspCode": "97", "Message": "Duplicate signed parameter"}
    params = dict(pairs)
    try:
        _, secret, _ = vnpay.settings(params.get("vnp_TmnCode") or None)
    except HTTPException:
        return {"RspCode": "01", "Message": "Merchant not configured"}
    if not vnpay.valid_signature(params, secret):
        return {"RspCode": "97", "Message": "Invalid signature"}
    ref = params.get("vnp_TxnRef", "")
    if not re.fullmatch(r"[0-9a-f]{32}", ref):
        return {"RspCode": "01", "Message": "Payment not found"}
    try:
        record = session.scalar(
            select(PaymentSession).where(PaymentSession.id == UUID(hex=ref)).with_for_update()
        )
        if not record:
            return {"RspCode": "01", "Message": "Payment not found"}
        return apply_result(session, record, params)
    except SQLAlchemyError:
        session.rollback()
        return {"RspCode": "99", "Message": "Storage unavailable; retry notification"}
