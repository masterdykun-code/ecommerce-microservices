"""VNPAY 2.1.0 sandbox protocol. Credentials and signed URLs are never logged."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import hmac
import math
import socket
from ipaddress import ip_address
import os
import re
from urllib.parse import urlencode, urlsplit
from uuid import uuid4

import httpx
from fastapi import HTTPException

PAY_URL = "https://sandbox.vnpayment.vn/paymentv2/vpcpay.html"
QUERY_URL = "https://sandbox.vnpayment.vn/merchant_webapi/api/transaction"
VN_TIME = timezone(timedelta(hours=7))
QUERY_COOLDOWN_SECONDS = 300
QUERY_RESPONSE_FIELDS = (
    "vnp_ResponseId",
    "vnp_Command",
    "vnp_ResponseCode",
    "vnp_Message",
    "vnp_TmnCode",
    "vnp_TxnRef",
    "vnp_Amount",
    "vnp_BankCode",
    "vnp_PayDate",
    "vnp_TransactionNo",
    "vnp_TransactionType",
    "vnp_TransactionStatus",
    "vnp_OrderInfo",
    "vnp_PromotionCode",
    "vnp_PromotionAmount",
)


def provider():
    return os.getenv("PAYMENT_PROVIDER", "mock")


SANDBOX_HOSTS = {"sandbox.vnpayment.vn", "sandbox.vnpaytest.vn"}


def endpoint_for(merchant_code=None, *, query=False):
    previous = merchant_code and merchant_code != os.getenv("VNPAY_TMN_CODE", "").strip()
    prefix = "VNPAY_LEGACY_" if previous else "VNPAY_"
    key = prefix + ("QUERY_URL" if query else "PAYMENT_URL")
    value = os.getenv(key, "").strip() or (QUERY_URL if query else PAY_URL)
    parts = urlsplit(value)
    expected_path = "/merchant_webapi/api/transaction" if query else "/paymentv2/vpcpay.html"
    if (
        parts.scheme != "https"
        or parts.netloc not in SANDBOX_HOSTS
        or parts.path != expected_path
        or parts.query
        or parts.fragment
    ):
        raise HTTPException(503, "Địa chỉ cổng VNPAY Sandbox chưa hợp lệ.")
    return value


def settings(merchant_code=None):
    if provider() != "vnpay_sandbox":
        raise HTTPException(409, "Thanh toán VNPAY Sandbox chưa được bật.")
    terminal, secret = (
        os.getenv("VNPAY_TMN_CODE", "").strip(),
        os.getenv("VNPAY_HASH_SECRET", "").strip(),
    )
    if merchant_code and merchant_code != terminal:
        previous = os.getenv("VNPAY_LEGACY_TMN_CODE", "").strip()
        if merchant_code != previous:
            raise HTTPException(503, "Merchant của phiên thanh toán chưa được cấu hình.")
        terminal, secret = previous, os.getenv("VNPAY_LEGACY_HASH_SECRET", "").strip()
    endpoint_for(merchant_code)
    endpoint_for(merchant_code, query=True)
    return_url = os.getenv("VNPAY_RETURN_URL", "http://localhost:8080/thanh-toan/ket-qua")
    parts = urlsplit(return_url)
    safe = parts.scheme == "https" or (
        parts.scheme == "http" and parts.hostname in ("localhost", "127.0.0.1")
    )
    if (
        not terminal
        or not secret
        or not safe
        or not parts.netloc
        or parts.username
        or parts.fragment
        or parts.query
    ):
        raise HTTPException(
            503, "VNPAY Sandbox chưa được cấu hình. Vui lòng liên hệ quản trị cửa hàng."
        )
    return terminal, secret, return_url


def digest(data, secret):
    return hmac.new(secret.encode("utf-8"), data.encode("utf-8"), hashlib.sha512).hexdigest()


def canonical(params):
    return urlencode(
        sorted(
            (key, str(value))
            for key, value in params.items()
            if key.startswith("vnp_")
            and key not in ("vnp_SecureHash", "vnp_SecureHashType")
            and value is not None
            and value != ""
        )
    )


def valid_signature(params, secret):
    signature = params.get("vnp_SecureHash", "")
    return bool(re.fullmatch(r"[0-9a-fA-F]{128}", signature)) and hmac.compare_digest(
        digest(canonical(params), secret), signature.lower()
    )


def utc(value):
    return (
        value.replace(tzinfo=timezone.utc)
        if value.tzinfo is None
        else value.astimezone(timezone.utc)
    )


def encoded_amount(amount):
    scaled = Decimal(amount) * 100
    if (
        not scaled.is_finite()
        or scaled != scaled.to_integral_value()
        or not Decimal(500000) <= scaled <= Decimal(999999999999)
    ):
        raise HTTPException(422, "VNPAY yêu cầu số tiền từ 5.000 đ và trong hạn mức hỗ trợ.")
    return str(int(scaled))


def payment_url(record):
    terminal, secret, return_url = settings(getattr(record, "merchant_code", None))
    params = {
        "vnp_Version": "2.1.0",
        "vnp_Command": "pay",
        "vnp_TmnCode": terminal,
        "vnp_Amount": encoded_amount(record.amount),
        "vnp_CurrCode": "VND",
        "vnp_TxnRef": record.id.hex,
        "vnp_OrderInfo": "Thanh toan don hang " + record.order_id.hex,
        "vnp_OrderType": "other",
        "vnp_Locale": "vn",
        "vnp_ReturnUrl": return_url,
        "vnp_IpAddr": record.client_ip,
        "vnp_CreateDate": utc(record.created_at).astimezone(VN_TIME).strftime("%Y%m%d%H%M%S"),
        "vnp_ExpireDate": utc(record.expires_at).astimezone(VN_TIME).strftime("%Y%m%d%H%M%S"),
    }
    data = canonical(params)
    return (
        endpoint_for(getattr(record, "merchant_code", None))
        + "?"
        + data
        + "&vnp_SecureHash="
        + digest(data, secret)
    )


class QueryError(HTTPException):
    """Only allowlisted diagnostics leave the provider adapter; never raw bodies."""

    def __init__(self, code, *, throttled=False):
        self.diagnostic = code
        super().__init__(
            429 if throttled else 503,
            "Chưa lấy được kết quả đối soát mới từ VNPAY. Kết quả thanh toán đã lưu được giữ nguyên.",
            headers={"Retry-After": str(QUERY_COOLDOWN_SECONDS)} if throttled else None,
        )


def query_retry_after(record, now=None):
    if not record.last_queried_at:
        return 0
    remaining = (
        QUERY_COOLDOWN_SECONDS
        - ((now or datetime.now(timezone.utc)) - utc(record.last_queried_at)).total_seconds()
    )
    return max(0, math.ceil(remaining))


def server_ip():
    try:
        raw = os.getenv("VNPAY_QUERY_IP_ADDR", "").strip() or socket.gethostbyname(
            socket.gethostname()
        )
        return str(ip_address(raw))
    except (ValueError, OSError) as error:
        raise QueryError("QUERY_INVALID_SERVER_IP") from error


def query_transaction(record):
    """Only an authenticated terminal result can resolve a missing IPN."""
    merchant_code = getattr(record, "merchant_code", None)
    terminal, secret, _ = settings(merchant_code)
    values = {
        "vnp_RequestId": uuid4().hex,
        "vnp_Version": "2.1.0",
        "vnp_Command": "querydr",
        "vnp_TmnCode": terminal,
        "vnp_TxnRef": record.id.hex,
        "vnp_TransactionDate": utc(record.created_at).astimezone(VN_TIME).strftime("%Y%m%d%H%M%S"),
        "vnp_CreateDate": datetime.now(VN_TIME).strftime("%Y%m%d%H%M%S"),
        "vnp_IpAddr": server_ip(),
        "vnp_OrderInfo": "Kiem tra thanh toan " + record.id.hex,
    }
    values["vnp_SecureHash"] = digest("|".join(values.values()), secret)
    # Optional provider reference helps VNPAY locate an already confirmed payment.
    # Per the QueryDr spec it is sent in JSON, but is NOT part of the request checksum.
    transaction_no = getattr(record, "provider_transaction_id", None)
    if (
        isinstance(transaction_no, str)
        and re.fullmatch(r"[0-9]{1,15}", transaction_no)
        and int(transaction_no) > 0
    ):
        values["vnp_TransactionNo"] = transaction_no
    try:
        with httpx.Client(timeout=httpx.Timeout(5, connect=3), follow_redirects=False) as client:
            response = client.post(endpoint_for(merchant_code, query=True), json=values)
            response.raise_for_status()
            result = response.json()
        if not isinstance(result, dict):
            raise QueryError("QUERY_INVALID_RESPONSE")
        code = result.get("vnp_ResponseCode")
        # Provider rejection bodies can be unsigned (observed: {99, Unexpected error}).
        # They are diagnostics only; NEVER use them to settle or fail a payment.
        if code in ("02", "03", "91", "94", "97", "99"):
            raise QueryError("QUERY_PROVIDER_" + code, throttled=code == "94")
        if code != "00":
            raise QueryError("QUERY_INVALID_RESPONSE")
        signature = result.get("vnp_SecureHash", "")
        data = "|".join(
            "" if result.get(field) is None else str(result[field])
            for field in QUERY_RESPONSE_FIELDS
        )
        if (
            not isinstance(signature, str)
            or not re.fullmatch(r"[0-9a-fA-F]{128}", signature)
            or not hmac.compare_digest(digest(data, secret), signature.lower())
        ):
            raise QueryError("QUERY_INVALID_SIGNATURE")
        if result.get("vnp_Command") != "querydr" or result.get("vnp_TransactionType") != "01":
            raise QueryError("QUERY_UNEXPECTED_RESPONSE")
        return result
    except httpx.TimeoutException as error:
        raise QueryError("QUERY_TIMEOUT") from error
    except httpx.HTTPError as error:
        raise QueryError("QUERY_HTTP_ERROR") from error
    except (ValueError, TypeError) as error:
        raise QueryError("QUERY_INVALID_RESPONSE") from error
