"""Full-order refunds. Unknown external results stay pending; successful payments never change."""

from datetime import datetime, timezone, timedelta
from decimal import Decimal
import hmac, re, os
from uuid import UUID, uuid4
import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from commerce_security import require_internal_token, require_admin
from app.database import get_session
from app.models import Payment, PaymentSession, Refund
from app import vnpay

router = APIRouter()
RESPONSE_FIELDS = vnpay.QUERY_RESPONSE_FIELDS[:-2]


class RefundCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: UUID
    order_id: UUID
    payment_id: UUID
    customer_id: UUID
    actor_id: UUID
    amount: Decimal = Field(gt=0, max_digits=26, decimal_places=2)
    currency: str = Field(pattern="^VND$")
    reason: str = Field(min_length=5, max_length=500)


def present(row):
    return {
        key: getattr(row, key)
        for key in (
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
    }


def verify_response(body, record, payment_session, *, command="refund"):
    terminal, secret, _ = vnpay.settings()
    if not isinstance(body, dict):
        raise ValueError("REFUND_INVALID_RESPONSE")
    fields = RESPONSE_FIELDS if command == "refund" else vnpay.QUERY_RESPONSE_FIELDS
    raw = "|".join("" if body.get(k) is None else str(body[k]) for k in fields)
    signature = body.get("vnp_SecureHash", "")
    if (
        not isinstance(signature, str)
        or not re.fullmatch(r"[a-fA-F0-9]{128}", signature)
        or not hmac.compare_digest(vnpay.digest(raw, secret), signature.lower())
    ):
        raise ValueError("REFUND_UNVERIFIED_RESPONSE")
    if (
        body.get("vnp_TmnCode") != terminal
        or body.get("vnp_TxnRef") != payment_session.id.hex
        or body.get("vnp_Command") != command
        or body.get("vnp_TransactionType") != "02"
        or body.get("vnp_Amount") != vnpay.encoded_amount(record.amount)
    ):
        raise ValueError("REFUND_RESULT_MISMATCH")
    if body.get("vnp_ResponseCode") != "00":
        raise ValueError("REFUND_PROVIDER_REJECTED")
    state = body.get("vnp_TransactionStatus")
    number = body.get("vnp_TransactionNo", "")
    if command == "querydr" and body.get("vnp_TransactionNo") != record.provider_transaction_id:
        raise ValueError("REFUND_RESULT_MISMATCH")
    if state == "00":
        if (
            not isinstance(number, str)
            or not re.fullmatch(r"[0-9]{1,100}", number)
            or int(number) <= 0
        ):
            raise ValueError("REFUND_INVALID_REFERENCE")
        return "SUCCEEDED", number
    if state in ("02", "09"):
        valid_number = (
            number if isinstance(number, str) and number.isdigit() and int(number) > 0 else None
        )
        return "FAILED", valid_number
    if state in ("01", "05", "06"):
        return "PENDING", number if isinstance(number, str) and number.isdigit() and int(
            number
        ) > 0 else None
    raise ValueError("REFUND_RESULT_PENDING")


def provider_submit(record, payment_session):
    terminal, secret, _ = vnpay.settings()
    values = {
        "vnp_RequestId": record.provider_request_id,
        "vnp_Version": "2.1.0",
        "vnp_Command": "refund",
        "vnp_TmnCode": terminal,
        "vnp_TransactionType": "02",
        "vnp_TxnRef": payment_session.id.hex,
        "vnp_Amount": vnpay.encoded_amount(record.amount),
        "vnp_TransactionNo": payment_session.provider_transaction_id,
        "vnp_TransactionDate": vnpay.utc(payment_session.created_at)
        .astimezone(vnpay.VN_TIME)
        .strftime("%Y%m%d%H%M%S"),
        "vnp_CreateBy": str(record.actor_id),
        "vnp_CreateDate": vnpay.utc(record.created_at)
        .astimezone(vnpay.VN_TIME)
        .strftime("%Y%m%d%H%M%S"),
        "vnp_IpAddr": vnpay.server_ip(),
        "vnp_OrderInfo": "Hoan tien don hang " + record.order_id.hex,
    }
    values["vnp_SecureHash"] = vnpay.digest("|".join(values.values()), secret)
    with httpx.Client(timeout=5, follow_redirects=False) as client:
        response = client.post(vnpay.QUERY_URL, json=values)
        response.raise_for_status()
        return verify_response(response.json(), record, payment_session)


def provider_query(record, payment_session):
    terminal, secret, _ = vnpay.settings()
    values = {
        "vnp_RequestId": uuid4().hex,
        "vnp_Version": "2.1.0",
        "vnp_Command": "querydr",
        "vnp_TmnCode": terminal,
        "vnp_TxnRef": payment_session.id.hex,
        "vnp_TransactionDate": vnpay.utc(payment_session.created_at)
        .astimezone(vnpay.VN_TIME)
        .strftime("%Y%m%d%H%M%S"),
        "vnp_CreateDate": datetime.now(vnpay.VN_TIME).strftime("%Y%m%d%H%M%S"),
        "vnp_IpAddr": vnpay.server_ip(),
        "vnp_OrderInfo": "Kiem tra hoan tien " + record.order_id.hex,
    }
    values["vnp_SecureHash"] = vnpay.digest("|".join(values.values()), secret)
    values["vnp_TransactionNo"] = record.provider_transaction_id
    with httpx.Client(timeout=5, follow_redirects=False) as client:
        response = client.post(vnpay.QUERY_URL, json=values)
        response.raise_for_status()
        return verify_response(response.json(), record, payment_session, command="querydr")


def record_result(db, row, result=None, error=None):
    row = db.scalar(
        select(Refund)
        .where(Refund.id == row.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row.status != "PENDING":
        return present(row)
    if error:
        row.last_error = error
    else:
        state, number = result
        row.status, row.last_error = state, None if state != "PENDING" else "REFUND_RESULT_PENDING"
        if number:
            row.provider_transaction_id = number
        if state != "PENDING":
            row.confirmed_at = datetime.now(timezone.utc)
        row.response_code = "00"
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Mã hoàn tiền đã được ghi nhận cho giao dịch khác.")
    return present(row)


def dispatch(db, row):
    row = db.scalar(
        select(Refund)
        .where(Refund.id == row.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row.submitted_at is not None or row.status != "PENDING":
        return present(row)
    row.submitted_at = datetime.now(timezone.utc)
    db.commit()  # Claim once before network I/O. Never resubmit after an uncertain response.
    if row.provider == "mock":
        return record_result(db, row, ("SUCCEEDED", "mock-" + row.id.hex))
    payment_session = db.get(PaymentSession, row.payment_id)
    try:
        return record_result(db, row, provider_submit(row, payment_session))
    except (httpx.HTTPError, ValueError, HTTPException) as error:
        code = (
            str(error)
            if isinstance(error, ValueError)
            and str(error)
            in (
                "REFUND_INVALID_RESPONSE",
                "REFUND_UNVERIFIED_RESPONSE",
                "REFUND_RESULT_MISMATCH",
                "REFUND_PROVIDER_REJECTED",
                "REFUND_INVALID_REFERENCE",
                "REFUND_RESULT_PENDING",
            )
            else "REFUND_SERVICE_UNAVAILABLE"
        )
        return record_result(db, row, error=code)


@router.post("/internal/payments/refunds", dependencies=[Depends(require_internal_token)])
def create_refund(payload: RefundCreate, db: Session = Depends(get_session)):
    existing = db.get(Refund, payload.id)
    if existing:
        if any(
            getattr(existing, k) != getattr(payload, k)
            for k in (
                "order_id",
                "payment_id",
                "customer_id",
                "amount",
                "currency",
                "reason",
                "actor_id",
            )
        ):
            raise HTTPException(409, "Mã yêu cầu hoàn tiền đã gắn với nội dung khác.")
        return dispatch(db, existing)
    payment = db.get(Payment, payload.payment_id)
    if (
        not payment
        or payment.status != "SUCCEEDED"
        or payment.order_id != payload.order_id
        or payment.customer_id != payload.customer_id
        or payment.amount != payload.amount
        or payment.currency != payload.currency
    ):
        raise HTTPException(409, "Chỉ hoàn toàn bộ giao dịch đã thanh toán và khớp đơn hàng.")
    payment_session = db.get(PaymentSession, payment.id)
    if payment_session:
        if payment_session.status != "SUCCEEDED" or not payment_session.provider_transaction_id:
            raise HTTPException(409, "Chưa có xác nhận thanh toán VNPAY.")
        vnpay.settings()
        provider = "vnpay_sandbox"
    else:
        if vnpay.provider() != "mock" or os.getenv("APP_ENV", "development") not in (
            "development",
            "test",
        ):
            raise HTTPException(409, "Giao dịch mock cũ không được hoàn qua VNPAY.")
        provider = "mock"
    row = Refund(
        **payload.model_dump(),
        provider=provider,
        status="PENDING",
        provider_request_id=uuid4().hex,
        created_at=datetime.now(timezone.utc).replace(microsecond=0),
    )
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        other = db.scalar(select(Refund).where(Refund.payment_id == payload.payment_id))
        if other:
            raise HTTPException(409, "Giao dịch đã có yêu cầu hoàn tiền khác.")
        raise HTTPException(409, "Yêu cầu hoàn tiền đang được xử lý.")
    return dispatch(db, row)


@router.get(
    "/internal/payments/refunds/{refund_id}", dependencies=[Depends(require_internal_token)]
)
def read_refund(refund_id: UUID, customer_id: UUID, db: Session = Depends(get_session)):
    row = db.scalar(
        select(Refund)
        .where(Refund.id == refund_id, Refund.customer_id == customer_id)
        .with_for_update()
    )
    if not row:
        raise HTTPException(404, "Không tìm thấy yêu cầu hoàn tiền.")
    now = datetime.now(timezone.utc)
    if (
        row.status == "PENDING"
        and row.provider == "vnpay_sandbox"
        and row.provider_transaction_id
        and (
            vnpay.utc(row.last_queried_at or row.submitted_at or row.created_at)
            + timedelta(minutes=5)
            <= now
        )
    ):
        row.last_queried_at = now
        db.commit()
        try:
            return record_result(
                db, row, provider_query(row, db.get(PaymentSession, row.payment_id))
            )
        except (httpx.HTTPError, ValueError, HTTPException):
            return record_result(db, row, error="REFUND_QUERY_UNAVAILABLE")
    return present(row)


@router.get("/payments/admin/refunds", dependencies=[Depends(require_admin)])
def list_refunds(
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_session),
):
    return [
        present(row)
        for row in db.scalars(
            select(Refund).order_by(Refund.created_at.desc(), Refund.id).offset(offset).limit(limit)
        )
    ]
