"""Mộc transactional mail: multipart UTF-8; delivery failures expose no credentials."""

from decimal import Decimal
from email.message import EmailMessage
from email.policy import SMTP as SMTP_POLICY
from email.utils import formataddr, parseaddr
from html import escape
import os
import smtplib
import ssl
from urllib.parse import urlsplit
from unicodedata import normalize

COPY = {
    "RETURN_REQUESTED": (
        "Đã nhận yêu cầu xử lý đơn",
        "Mộc đã ghi nhận yêu cầu hủy hoặc trả hàng của bạn. Cửa hàng sẽ kiểm tra và cập nhật kết quả trong mục Đơn hàng.",
    ),
    "RETURN_APPROVED": (
        "Yêu cầu đã được duyệt",
        "Mộc đã duyệt yêu cầu của bạn. Hãy xem mục Đơn hàng để theo dõi bước nhận lại hàng và hoàn tiền khi đủ điều kiện.",
    ),
    "REFUND_SUCCEEDED": (
        "Đã ghi nhận hoàn tiền",
        "Cửa hàng đã ghi nhận hoàn tiền cho đơn hàng theo thông tin xử lý bên ngoài. Bạn có thể xem kết quả trong mục Đơn hàng.",
    ),
    "ORDER_PLACED": (
        "Mộc đã nhận đơn hàng",
        "Cảm ơn bạn đã chọn Mộc. Đơn hàng đã được ghi nhận. Bạn có thể xem trạng thái mới nhất trong mục Đơn hàng.",
    ),
    "PAYMENT_SUCCEEDED": (
        "Đã xác nhận thanh toán",
        "Mộc đã xác nhận thanh toán và sẽ chuẩn bị những món đồ của bạn.",
    ),
    "PAYMENT_FAILED": (
        "Thanh toán chưa thành công",
        "Giao dịch chưa thành công. Hàng đã được trả lại kho; giỏ hàng được giữ để bạn đặt lại khi sẵn sàng.",
    ),
    "ORDER_CANCELLED": (
        "Đơn hàng đã được hủy",
        "Đơn chưa thanh toán đã được hủy và phần hàng giữ đã được trả lại kho.",
    ),
    "ORDER_SHIPPED": (
        "Đơn hàng đang trên đường",
        "Những món đồ của bạn đã được bàn giao cho đơn vị vận chuyển.",
    ),
    "ORDER_DELIVERED": (
        "Đơn hàng đã được giao",
        "Mộc đã cập nhật đơn hàng giao thành công. Cảm ơn bạn đã ghé; bạn có thể chia sẻ đánh giá về món đồ đã mua.",
    ),
}


class DeliveryError(Exception):
    pass


def amount(value):
    number = Decimal(str(value))
    return (
        f"{number:,.0f}".replace(",", ".") + " đ"
        if number == number.to_integral_value()
        else f"{number:,.2f}".replace(",", " ") + " đ"
    )


def render(payload):
    title, intro = COPY[payload["kind"]]
    ref = payload["order_id"][:8].upper()
    if payload["kind"] == "ORDER_CANCELLED" and payload.get("cancellation_reason") == "EXPIRED":
        title, intro = (
            "Đơn hàng đã hết hạn thanh toán",
            "Đơn đã hết thời gian giữ hàng và được hủy. Bạn có thể đặt lại để kiểm tra giá và tồn kho mới nhất.",
        )
    title, intro = normalize("NFC", title), normalize("NFC", intro)
    greeting = normalize("NFC", (payload.get("shipping") or {}).get("full_name") or "bạn")
    lines = [
        f"{normalize('NFC', item['name'])} · {item['quantity']} × {amount(item['unit_price'])}"
        for item in payload["items"]
    ]
    plain = f"Xin chào {greeting},\n\n{intro}\nĐơn hàng #{ref}\n\n" + "\n".join(lines)
    plain += f"\n\nTiền hàng: {amount(payload['subtotal_amount'])}\nGiảm giá: {amount(payload['discount_amount'])}\nPhí vận chuyển: {amount(payload.get('shipping_fee', 0))}\nTổng đơn hàng: {amount(payload['total_amount'])}\n"
    shipment = ""
    if payload.get("courier") and payload.get("tracking_number"):
        shipment = (
            f"Đơn vị vận chuyển: {payload['courier']} · Mã vận đơn: {payload['tracking_number']}"
        )
        plain += "\n" + shipment + "\n"
    base = os.getenv("STORE_PUBLIC_URL", "http://localhost:8080").rstrip("/")
    parts = urlsplit(base)
    if (
        not parts.netloc
        or parts.username
        or parts.query
        or parts.fragment
        or not (
            parts.scheme == "https"
            or (parts.scheme == "http" and parts.hostname in ("localhost", "127.0.0.1"))
        )
    ):
        raise DeliveryError("STORE_URL_INVALID")
    url = base + "/don-hang"
    plain += f"\nTheo dõi đơn hàng: {url}\n\nMộc · Đồ dùng cho ngày thường\nEmail tự động, vui lòng không trả lời."
    rows = "".join(
        f'<tr><td style="padding:12px 0;border-bottom:1px solid #e6e8de;">{escape(normalize("NFC", item["name"]))}<br><small>Số lượng {int(item["quantity"])}</small></td><td align="right" style="padding-left:12px;white-space:nowrap;">{escape(amount(Decimal(str(item["unit_price"])) * item["quantity"]))}</td></tr>'
        for item in payload["items"]
    )
    html = f'''<!doctype html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(title)}</title></head>
<body style="margin:0;background:#f3f3ed;"><table role="presentation" width="100%" style="font-family:Arial,Helvetica,sans-serif;color:#30372d;"><tr><td align="center" style="padding:28px 14px;">
<table role="presentation" width="560" style="width:100%;max-width:560px;"><tr><td style="padding:0 4px 22px;color:#46543e;font:42px Georgia,serif;">mộc.</td></tr>
<tr><td style="background:#fff;border:1px solid #dedfd4;border-top:3px solid #46543e;padding:28px 24px;">
<p style="margin:0 0 16px;color:#737b6e;font-size:12px;">ĐƠN HÀNG #{ref}</p><h1 style="font-family:Arial,Helvetica,sans-serif;font-size:26px;font-weight:600;line-height:1.45;letter-spacing:normal;word-spacing:normal;margin:0 0 24px;">{escape(title)}</h1>
<p style="font-size:15px;line-height:1.8;">Xin chào {escape(greeting)},</p><p style="font-size:15px;line-height:1.8;">{escape(intro)}</p>
<table role="presentation" width="100%" style="font-size:14px;line-height:1.7;margin:20px 0;">{rows}</table>
<p style="font-size:13px;color:#737b6e;">Tiền hàng: {escape(amount(payload["subtotal_amount"]))}<br>Giảm giá: {escape(amount(payload["discount_amount"]))}<br>Phí vận chuyển: {escape(amount(payload.get("shipping_fee", 0)))}</p>
<p style="padding:18px;background:#f2f4ec;font-size:17px;">Tổng đơn hàng <strong style="float:right;">{escape(amount(payload["total_amount"]))}</strong></p>
<p style="font-size:14px;line-height:1.8;">{escape(shipment)}</p><p style="margin:28px 0 10px;"><a href="{escape(url, quote=True)}" style="display:inline-block;background:#46543e;color:#fff;padding:14px 20px;text-decoration:none;font-size:14px;">Xem đơn hàng</a></p>
</td></tr><tr><td align="center" style="padding:22px 10px;color:#737b6e;font-size:12px;line-height:1.8;">Mộc · Đồ dùng cho ngày thường<br>Email tự động, vui lòng không trả lời.</td></tr></table></td></tr></table></body></html>'''
    return f"Mộc · {title} · #{ref}", plain, html


def send_event(recipient, event_id, payload):
    host, sender = os.getenv("SMTP_HOST", ""), os.getenv("SMTP_FROM", "")
    if not host or not sender:
        raise DeliveryError("SMTP_NOT_CONFIGURED")
    if (
        not recipient
        or parseaddr(recipient)[1] != recipient
        or "@" not in recipient
        or "\n" in recipient
        or "\r" in recipient
    ):
        raise DeliveryError("RECIPIENT_INVALID")
    subject, plain, html = render(payload)
    name, address = parseaddr(sender)
    message = EmailMessage(policy=SMTP_POLICY)
    message["From"] = sender if name else formataddr(("Mộc", address))
    message["To"], message["Subject"] = recipient, subject
    message["Message-ID"] = f"<moc-order-{event_id}@{address.rsplit('@', 1)[-1]}>"
    message["Auto-Submitted"] = "auto-generated"
    message.set_content(plain, charset="utf-8", cte="base64")
    message.add_alternative(html, subtype="html", charset="utf-8", cte="base64")
    implicit = os.getenv("SMTP_SSL", "false").lower() == "true"
    starttls = os.getenv("SMTP_STARTTLS", "true").lower() == "true"
    try:
        cls = smtplib.SMTP_SSL if implicit else smtplib.SMTP
        kwargs = {"timeout": 10}
        if implicit:
            kwargs["context"] = ssl.create_default_context()
        with cls(host, int(os.getenv("SMTP_PORT", "465" if implicit else "587")), **kwargs) as smtp:
            if starttls and not implicit:
                smtp.starttls(context=ssl.create_default_context())
            if os.getenv("SMTP_USERNAME"):
                smtp.login(os.environ["SMTP_USERNAME"], os.getenv("SMTP_PASSWORD", ""))
            if smtp.send_message(message):
                raise DeliveryError("SMTP_RECIPIENT_REJECTED")
    except (OSError, smtplib.SMTPException, ValueError) as error:
        raise DeliveryError("SMTP_DELIVERY_FAILED") from error
