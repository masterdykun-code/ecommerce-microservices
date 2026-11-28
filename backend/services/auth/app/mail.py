"""SMTP delivery; no code is ever returned by the API or written to logs."""
import os
import smtplib
import ssl
from email.message import EmailMessage
from fastapi import HTTPException


def mail_settings():
    host = os.getenv("SMTP_HOST", "")
    sender = os.getenv("SMTP_FROM", "")
    if not host or not sender:
        raise HTTPException(503, "Dịch vụ gửi email chưa được cấu hình.")
    return host, sender


def send_code(email: str, code: str, purpose: str):
    host, sender = mail_settings()
    message = EmailMessage()
    message["From"], message["To"] = sender, email
    message["Subject"] = "Mộc · " + ("Đặt lại mật khẩu" if purpose == "reset" else "Xác thực email")
    message.set_content(f"Mã xác nhận của bạn: {code}\nMã có hiệu lực 10 phút và chỉ dùng một lần. Không chia sẻ mã này.\nNếu bạn không yêu cầu, hãy bỏ qua email này.")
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
