# Auth Service

Quản lý tài khoản, đăng nhập bằng mật khẩu/Google, xác thực email, quên mật khẩu và hồ sơ. Dùng riêng `auth_db`.

## API chính

| API | Chức năng |
|---|---|
| `POST /auth/register`, `/auth/login` | Đăng ký, đăng nhập |
| `GET/PATCH /auth/me` | Xem, sửa hồ sơ |
| `POST /auth/email/request-code`, `/auth/email/verify` | Gửi, kiểm tra mã email |
| `POST /auth/password/request-code`, `/verify-code`, `/reset` | Đặt lại mật khẩu; hai đường dẫn cuối cùng dưới `/auth/password` |
| `GET /auth/google/config`, `POST /auth/google` | Đăng nhập Google |
| `POST /auth/logout`, `/auth/logout-all` | Thu hồi phiên đăng nhập |
| `POST /auth/phone/change/request-code`, `/auth/phone/change/confirm` | Xác nhận đổi số qua email |
| `GET /health` | Kiểm tra dịch vụ và database |

Số điện thoại là duy nhất sau chuẩn hóa. Nhập lần đầu không cần mã; đổi số phải xác nhận qua email tài khoản. Không thể xóa số đã lưu. Không còn gửi OTP SMS.

Mã email hết hạn sau 10 phút; server giới hạn gửi lại và số lần nhập sai. Gửi SMTP lỗi trả 503; mã chưa gửi được không dùng để xác thực. Mật khẩu SMTP chỉ đặt trong `.env`, không đưa vào Git.

## Vận hành

Tại thư mục gốc, `python scripts/auth-cleanup.py` xem trước số phiên/mã hết hạn có thể dọn. Thêm `--apply --keep-days 1` để áp dụng. Lệnh không xóa tài khoản, lịch sử quản trị hoặc dữ liệu mua hàng. Lịch chạy trên VM: [hướng dẫn thủ công](../../../docs/manual-cloud-setup.md#dọn-phiên-đăng-nhập-trên-vm).

Cấu hình Google origins và SMTP: [hướng dẫn triển khai](../../../docs/manual-cloud-setup.md). Kiểm thử: `python -m pytest backend/services/auth/tests -q` từ thư mục gốc.
