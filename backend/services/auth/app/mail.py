"""SMTP delivery; no code is ever returned by the API or written to logs."""

import os
import smtplib
import ssl
from email.message import EmailMessage
from email.policy import SMTP as SMTP_POLICY
from email.utils import formataddr, parseaddr
from fastapi import HTTPException

from .email_templates import render_code_email


def mail_settings():
    host = os.getenv("SMTP_HOST", "")
    sender = os.getenv("SMTP_FROM", "")
    if not host or not sender:
        raise HTTPException(503, "Dịch vụ gửi email chưa được cấu hình.")
    return host, sender


def delivery_mode():
    # This is public delivery context, never SMTP credentials or a verification code.
    local = (
        os.getenv("APP_ENV", "development") == "development"
        and os.getenv("SMTP_HOST", "").lower() == "mailpit"
    )
    return "local" if local else "email"


def send_code(email: str, code: str, purpose: str):
    host, sender = mail_settings()
    content = render_code_email(email, code, purpose)
    message = EmailMessage(policy=SMTP_POLICY)
    display_name, address = parseaddr(sender)
    message["From"] = sender if display_name else formataddr(("Mộc", address))
    message["To"] = email
    message["Subject"] = content.subject
    message.set_content(content.text, charset="utf-8", cte="base64")
    message.add_alternative(content.html, subtype="html", charset="utf-8", cte="base64")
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
            username = os.getenv("SMTP_USERNAME", "")
            if username:
                smtp.login(username, os.getenv("SMTP_PASSWORD", ""))
            smtp.send_message(message)
    except (OSError, smtplib.SMTPException, ValueError) as error:
        raise HTTPException(503, "Chưa gửi được email. Vui lòng thử lại sau.") from error
