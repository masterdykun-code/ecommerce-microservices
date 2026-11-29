"""Brand-consistent verification emails with a plain-text alternative."""

from dataclasses import dataclass
from functools import lru_cache
from html import escape
from pathlib import Path
import re
from string import Template
from unicodedata import normalize


@dataclass(frozen=True)
class CodeEmail:
    subject: str
    text: str
    html: str


_COPY = {
    "verify": {
        "subject": "Xác thực email",
        "title": "Xác thực email của bạn",
        "intro": "Cảm ơn bạn đã đến với Mộc. Dùng mã bên dưới để xác thực địa chỉ email cho tài khoản của bạn.",
        "next_step": "Nhập mã trên trang xác thực của Mộc để hoàn tất và tiếp tục đăng nhập.",
        "preheader": "Mã xác thực email cho tài khoản Mộc có hiệu lực trong 10 phút.",
    },
    "reset": {
        "subject": "Đặt lại mật khẩu",
        "title": "Đặt lại mật khẩu",
        "intro": "Mộc đã nhận được yêu cầu đặt lại mật khẩu cho tài khoản của bạn. Dùng mã bên dưới để tiếp tục.",
        "next_step": "Sau khi xác nhận mã trên Mộc, bạn có thể tạo mật khẩu mới. Mật khẩu hiện tại chưa thay đổi ở bước này.",
        "preheader": "Xác nhận yêu cầu đặt lại mật khẩu Mộc trong 10 phút.",
    },
    "phone_change": {
        "subject": "Xác nhận thay đổi số điện thoại",
        "title": "Xác nhận đổi số điện thoại",
        "intro": "Bạn vừa yêu cầu thay đổi số điện thoại trong hồ sơ Mộc. Dùng mã gửi đến email tài khoản để xác nhận yêu cầu này.",
        "next_step": "Nhập mã tại phần đổi số điện thoại trên Mộc. Số hiện tại được giữ nguyên cho đến khi bạn xác nhận thay đổi.",
        "preheader": "Xác nhận yêu cầu đổi số điện thoại trên Mộc trong 10 phút.",
    },
}


@lru_cache(maxsize=1)
def _template() -> Template:
    return Template(
        (Path(__file__).parent / "templates" / "email_code.html").read_text(encoding="utf-8")
    )


def render_code_email(email: str, code: str, purpose: str) -> CodeEmail:
    if purpose not in _COPY:
        raise ValueError("Unknown email purpose")
    if not re.fullmatch(r"[0-9]{6}", code):
        raise ValueError("Verification code must contain six ASCII digits")
    copy = {key: normalize("NFC", value) for key, value in _COPY[purpose].items()}
    text = (
        f"Mộc · {copy['subject']}\n\n"
        f"Xin chào,\n\n{copy['intro']}\n"
        f"Tài khoản: {email}\n\n"
        f"Mã xác nhận của bạn: {code}\n"
        "Có hiệu lực 10 phút · Chỉ sử dụng một lần.\n\n"
        f"{copy['next_step']}\n\n"
        "Không chia sẻ mã này với bất kỳ ai. Mộc không yêu cầu bạn cung cấp mã qua điện thoại hay tin nhắn.\n"
        "Nếu bạn không thực hiện yêu cầu này, hãy bỏ qua email.\n\n"
        "Mộc · Đồ dùng cho ngày thường\n"
        "Email được gửi tự động. Vui lòng không trả lời email này.\n"
    )
    html = _template().substitute(
        **{key: escape(value, quote=True) for key, value in copy.items()},
        email=escape(email, quote=True),
        code=escape(code, quote=True),
    )
    return CodeEmail(subject=f"Mộc · {copy['subject']}", text=text, html=html)
