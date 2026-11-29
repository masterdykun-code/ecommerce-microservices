from email import policy
from email.parser import BytesParser
from html.parser import HTMLParser
from unicodedata import is_normalized, normalize
from uuid import uuid4

import pytest
from app import notification_delivery as mail


class Heading(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.active = False
        self.text = ""
        self.style = ""
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == "h1":
            self.active = True
            self.style = dict(attrs).get("style", "")

    def handle_endtag(self, tag):
        if tag == "h1":
            self.active = False

    def handle_data(self, data):
        if self.active:
            self.text += data


@pytest.mark.parametrize(
    "kind,title",
    [
        ("RETURN_APPROVED", "Yêu cầu đã được duyệt"),
        ("REFUND_SUCCEEDED", "Đã ghi nhận hoàn tiền"),
        ("RETURN_REQUESTED", "Đã nhận yêu cầu xử lý đơn"),
    ],
)
def test_smtp_roundtrip_preserves_vietnamese_headings_and_uses_safe_font(kind, title, monkeypatch):
    payload = {
        "kind": kind,
        "order_id": str(uuid4()),
        "shipping": {"full_name": normalize("NFD", "Khách thử Nguyễn Ngọc Duy")},
        "items": [
            {"name": normalize("NFD", "Đèn bàn gỗ Mộc"), "quantity": 1, "unit_price": "690000"}
        ],
        "subtotal_amount": "690000",
        "discount_amount": "0",
        "shipping_fee": "0",
        "total_amount": "690000",
    }
    delivered = []

    class Sink:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def send_message(self, message):
            delivered.append(message.as_bytes())
            return {}

    for key, value in {
        "SMTP_HOST": "smtp.test",
        "SMTP_FROM": "shop@example.test",
        "SMTP_USERNAME": "",
        "SMTP_STARTTLS": "false",
        "SMTP_SSL": "false",
        "STORE_PUBLIC_URL": "http://localhost:8080",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(mail.smtplib, "SMTP", Sink)
    mail.send_event("sink@example.test", uuid4(), payload)
    assert len(delivered) == 1
    raw = delivered[0]
    raw.decode("ascii")  # Safe even when the SMTP relay does not advertise SMTPUTF8.
    assert b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b"")
    message = BytesParser(policy=policy.default).parsebytes(raw)
    assert str(message["Subject"]) == f"Mộc · {title} · #{payload['order_id'][:8].upper()}"
    for part in message.iter_parts():
        assert part.get_content_charset() == "utf-8"
        assert part["Content-Transfer-Encoding"] == "base64"
    html = message.get_body(preferencelist=("html",)).get_content()
    plain = message.get_body(preferencelist=("plain",)).get_content()
    heading = Heading(html)
    assert heading.text == title and is_normalized("NFC", heading.text)
    assert "font-family:Arial,Helvetica,sans-serif" in heading.style
    assert "letter-spacing:normal" in heading.style and "word-spacing:normal" in heading.style
    assert "Georgia" not in heading.style
    for body in (plain, html):
        assert "Khách thử Nguyễn Ngọc Duy" in body and "Đèn bàn gỗ Mộc" in body
        assert normalize("NFD", "Nguyễn") not in body


def test_vietnamese_titles_survive_real_loopback_smtp(tmp_path, monkeypatch):
    from testsupport.smtp import MailServer

    server = MailServer(tmp_path / "mail.jsonl", require_code=False)
    for key, value in {
        "SMTP_HOST": "127.0.0.1",
        "SMTP_PORT": str(server.port),
        "SMTP_FROM": "shop@example.test",
        "SMTP_USERNAME": "",
        "SMTP_STARTTLS": "false",
        "SMTP_SSL": "false",
        "STORE_PUBLIC_URL": "http://localhost:8080",
    }.items():
        monkeypatch.setenv(key, value)
    try:
        for kind, title in [
            ("RETURN_APPROVED", "Yêu cầu đã được duyệt"),
            ("REFUND_SUCCEEDED", "Đã ghi nhận hoàn tiền"),
        ]:
            payload = {
                "kind": kind,
                "order_id": str(uuid4()),
                "shipping": {},
                "items": [],
                "subtotal_amount": "690000",
                "discount_amount": "0",
                "shipping_fee": "0",
                "total_amount": "690000",
            }
            mail.send_event("sink@example.test", uuid4(), payload)
        assert len(server.deliveries) == 2
        for message, title in zip(
            server.deliveries, ("Yêu cầu đã được duyệt", "Đã ghi nhận hoàn tiền")
        ):
            html = message.get_body(preferencelist=("html",))
            assert html["Content-Transfer-Encoding"] == "base64"
            assert Heading(html.get_content()).text == title
    finally:
        server.close()
