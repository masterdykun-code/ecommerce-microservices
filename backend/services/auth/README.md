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
| `GET /auth/admin/customers` | Tìm khách theo tên, email hoặc số điện thoại |
| `PATCH /auth/admin/customers/{id}/status` | Khóa hoặc mở khóa tài khoản khách với lý do |
| `GET /auth/admin/audit` | Xem nhật ký khóa và mở khóa |
| `GET /health` | Kiểm tra dịch vụ và database |

Số điện thoại là duy nhất sau chuẩn hóa. Nhập lần đầu không cần mã; đổi số phải xác nhận qua email tài khoản. Không thể xóa số đã lưu. Không còn gửi OTP SMS.

Mã email hết hạn sau 10 phút; server giới hạn gửi lại và số lần nhập sai. Gửi SMTP lỗi trả 503; mã chưa gửi được không dùng để xác thực. Mật khẩu SMTP chỉ đặt trong `.env`, không đưa vào Git.

Trong trang quản trị, mục **Khách hàng** cho phép tìm tài khoản và mở danh sách đơn theo mã khách. Khi khóa tài khoản, Auth thu hồi các phiên đang có và ghi lại người thực hiện cùng lý do. Mở khóa cho phép khách đăng nhập lại bằng phiên mới. Admin vẫn có thể xử lý các đơn của khách đã bị khóa.

## Vận hành

Tại thư mục gốc, `python scripts/auth-cleanup.py` xem trước số phiên/mã hết hạn có thể dọn. Thêm `--apply --keep-days 1` để áp dụng. Lệnh không xóa tài khoản, lịch sử quản trị hoặc dữ liệu mua hàng. Lịch chạy trên VM: [lịch dọn phiên trên systemd](../../../deploy/systemd/commerce-auth-cleanup.timer).

Điền cấu hình Google và SMTP theo [.env.example](../../../.env.example). Thêm địa chỉ giao diện đang sử dụng vào mục Authorized JavaScript origins của OAuth Web client. Kiểm thử: `python -m pytest backend/services/auth/tests -q` từ thư mục gốc.
