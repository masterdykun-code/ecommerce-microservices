from email import policy
from email.parser import BytesParser
from email.utils import parseaddr
import smtplib
import ssl

import pytest
from fastapi import HTTPException

from app import mail
from app.email_templates import render_code_email


@pytest.fixture
def smtp(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.test")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_FROM", "shop@example.com")
    monkeypatch.setenv("SMTP_USERNAME", "shop@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "test-only-password")
    monkeypatch.setenv("SMTP_STARTTLS", "true")
    monkeypatch.setenv("SMTP_SSL", "false")
    calls = []

    class Connection:
        def __init__(self, kind, host, port, **kwargs):
            calls.append((kind, host, port, kwargs))

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def starttls(self, *, context):
            calls.append(("starttls", context))

        def login(self, username, password):
            calls.append(("login", username, password))

        def send_message(self, message):
            # Decode the wire format as a recipient's email client would.
            calls.append(
                ("message", BytesParser(policy=policy.default).parsebytes(message.as_bytes()))
            )

    monkeypatch.setattr(
        mail.smtplib, "SMTP", lambda host, port, **kwargs: Connection("smtp", host, port, **kwargs)
    )
    monkeypatch.setattr(
        mail.smtplib,
        "SMTP_SSL",
        lambda host, port, **kwargs: Connection("ssl", host, port, **kwargs),
    )
    return calls


@pytest.mark.parametrize(
    "purpose,subject,wording",
    [
        ("verify", "Mộc · Xác thực email", "xác thực địa chỉ email"),
        ("reset", "Mộc · Đặt lại mật khẩu", "Mật khẩu hiện tại chưa thay đổi"),
        ("phone_change", "Mộc · Xác nhận thay đổi số điện thoại", "Số hiện tại được giữ nguyên"),
    ],
)
def test_sends_readable_multipart_email_for_each_purpose(smtp, purpose, subject, wording):
    mail.send_code("customer@example.com", "004219", purpose)
    assert [step[0] for step in smtp] == ["smtp", "starttls", "login", "message"]
    assert isinstance(smtp[1][1], ssl.SSLContext)
    assert smtp[2] == ("login", "shop@example.com", "test-only-password")
    message = smtp[-1][1]
    assert message.get_content_type() == "multipart/alternative"
    assert str(message["Subject"]) == subject
    assert parseaddr(str(message["From"])) == ("Mộc", "shop@example.com")
    assert message["To"] == "customer@example.com"
    text = message.get_body(preferencelist=("plain",)).get_content()
    html = message.get_body(preferencelist=("html",)).get_content()
    for body in (text, html):
        assert "004219" in body and "customer@example.com" in body
        assert "10 phút" in body and "một lần" in body
        assert wording in body
        assert "Nếu bạn không thực hiện yêu cầu này" in body
        assert "test-only-password" not in body
    assert 'lang="vi"' in html and 'name="viewport"' in html
    assert "004219" not in str(message["Subject"])
    assert not message.get_all("Bcc")
    assert "<script" not in html and "<img" not in html


def test_implicit_tls_uses_ssl_without_starttls(smtp, monkeypatch):
    monkeypatch.setenv("SMTP_SSL", "true")
    monkeypatch.delenv("SMTP_PORT")
    mail.send_code("customer@example.com", "004219", "verify")
    assert [step[0] for step in smtp] == ["ssl", "login", "message"]
    assert smtp[0][2] == 465
    assert isinstance(smtp[0][3]["context"], ssl.SSLContext)


def test_local_test_smtp_can_remain_unauthenticated_without_tls(smtp, monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "mailpit")
    monkeypatch.setenv("SMTP_PORT", "1025")
    monkeypatch.setenv("SMTP_USERNAME", "")
    monkeypatch.setenv("SMTP_STARTTLS", "false")
    mail.send_code("customer@example.com", "004219", "reset")
    assert [step[0] for step in smtp] == ["smtp", "message"]
    assert smtp[0][1:3] == ("mailpit", 1025)


def test_preserves_explicit_sender_display_name(smtp, monkeypatch):
    monkeypatch.setenv("SMTP_FROM", "Mộc hỗ trợ <support@example.com>")
    mail.send_code("customer@example.com", "004219", "verify")
    assert parseaddr(str(smtp[-1][1]["From"])) == ("Mộc hỗ trợ", "support@example.com")


@pytest.mark.parametrize(
    "error", [OSError("connection timed out"), smtplib.SMTPException("test-only-password")]
)
def test_transport_failure_reports_unavailable_without_leaking_credentials(
    smtp, monkeypatch, error
):
    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(mail.smtplib, "SMTP", fail)
    with pytest.raises(HTTPException) as result:
        mail.send_code("customer@example.com", "004219", "verify")
    assert result.value.status_code == 503
    assert "test-only-password" not in result.value.detail
    assert smtp == []


def test_renderer_escapes_recipient_in_html():
    recipient = '"><img src=x onerror=alert(1)>@example.com'
    content = render_code_email(recipient, "004219", "verify")
    assert "<img" not in content.html
    assert "&lt;img" in content.html and "&quot;" in content.html
    assert recipient in content.text


@pytest.mark.parametrize("code", ["12345", "1234567", "１２３４５６"])
def test_invalid_codes_are_never_sent(smtp, code):
    with pytest.raises(ValueError):
        mail.send_code("customer@example.com", code, "verify")
    assert smtp == []


def test_unknown_purpose_is_never_sent(smtp):
    with pytest.raises(ValueError):
        mail.send_code("customer@example.com", "004219", "unsupported")
    assert smtp == []


def test_multipart_delivery_through_integration_smtp_sink(tmp_path, monkeypatch):
    from testsupport.smtp import MailServer

    sink = MailServer(tmp_path / "mail.jsonl")
    try:
        for key, value in {
            "SMTP_HOST": "127.0.0.1",
            "SMTP_PORT": str(sink.port),
            "SMTP_FROM": "shop@example.com",
            "SMTP_USERNAME": "",
            "SMTP_STARTTLS": "false",
            "SMTP_SSL": "false",
        }.items():
            monkeypatch.setenv(key, value)
        mail.send_code("recipient@example.com", "004219", "verify")
        assert sink.messages == {"recipient@example.com": ["004219"]}
    finally:
        sink.close()


@pytest.mark.parametrize("purpose", ["verify", "reset", "phone_change"])
def test_smtp_encoding_and_heading_preserve_vietnamese(smtp, purpose):
    from html.parser import HTMLParser
    from app.email_templates import render_code_email

    class Heading(HTMLParser):
        def __init__(self, html):
            super().__init__()
            self.active = False
            self.style = ""
            self.text = ""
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

    mail.send_code("sink@example.test", "004219", purpose)
    message = smtp[-1][1]
    expected = render_code_email("sink@example.test", "004219", purpose)
    plain = message.get_body(preferencelist=("plain",))
    html = message.get_body(preferencelist=("html",))
    for part in (plain, html):
        assert (
            part.get_content_charset() == "utf-8" and part["Content-Transfer-Encoding"] == "base64"
        )
    assert plain.get_content().replace("\r\n", "\n").rstrip("\n") == expected.text.rstrip("\n")
    assert html.get_content().replace("\r\n", "\n").rstrip("\n") == expected.html.rstrip("\n")
    heading = Heading(html.get_content())
    assert "font-family:Arial,Helvetica,sans-serif" in heading.style
    assert "letter-spacing:normal" in heading.style and "Georgia" not in heading.style
    assert "004219" in html.get_content()
