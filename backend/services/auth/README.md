# Auth Service

FastAPI và PostgreSQL riêng (`auth_db`) quản lý tài khoản, mật khẩu băm Argon2id và JWT access token. Client đăng ký/đăng nhập bằng JSON; các service xác minh bearer token ngay tại API, không tin customer ID hoặc role trong header/body do client gửi.

## Khởi động và cấu hình

Từ thư mục gốc, tạo `.env` từ `.env.example` nếu chưa có. Với `.env` cũ, bổ sung `AUTH_DB_*`, `AUTH_SERVICE_PORT`, `JWT_SECRET_KEY`, `ACCESS_TOKEN_MINUTES`. Giữ cùng `JWT_SECRET_KEY` cho Auth/Product/Cart/Order/Payment và cùng `INTERNAL_API_TOKEN` cho các service nội bộ. Compose tự truyền issuer/audience thống nhất.

Khóa JWT cần ít nhất 32 byte. Có thể sinh khóa rồi lưu vào `.env` chưa được theo dõi bởi Git:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
docker compose -f compose.yml -f compose.mail.yml up -d --build --wait
docker compose ps
```

Giá trị mặc định trong Compose chỉ dùng cho demo local. Auth qua gateway ở `http://localhost:8080/auth/...`, Swagger `/docs/auth`, health backend `/health/auth`. Migration tự chạy khi container khởi động. Compose mặc định chỉ publish gateway; xem [Gateway](../../../gateway/README.md) để debug trực tiếp cổng 8005 bằng override.

## API và quyền

| API | Đầu vào/quyền | Kết quả |
|---|---|---|
| `POST /auth/register` | JSON `email`, `password` 12–128 ký tự | `201` với UUID, email, role `customer`; email đã có → `409`; đầu vào sai/role tự gán → `422` |
| `POST /auth/login` | JSON `email`, `password` | `200` với `access_token`, `token_type: bearer`, `expires_in`; email chưa xác thực → `403`; thông tin sai/tài khoản vô hiệu hóa → cùng lỗi `401` |
| `GET /auth/me` | `Authorization: Bearer <access_token>` | Tài khoản hiện tại; token sai/hết hạn/tài khoản không tồn tại hoặc bị khóa → `401` |
| `GET /health` | Công khai | Kiểm tra Auth DB, trả `200` hoặc `503` |

Email được chuẩn hóa chữ thường và bỏ khoảng trắng hai đầu, có unique constraint trong database. Mật khẩu giữ nguyên nội dung, chỉ lưu hash; API không trả hash và phản hồi validation không lặp lại mật khẩu. Public registration luôn tạo `customer`; không có API công khai tự nâng quyền.

| API nghiệp vụ | Quyền |
|---|---|
| Đọc/tìm sản phẩm và `/health` | Công khai |
| Tạo/sửa/xóa sản phẩm, đặt stock | JWT role `admin`; customer → `403` |
| `/cart`, `/orders`, đọc `/payments/{id}` | JWT; chỉ đọc/sửa dữ liệu của subject trong token |
| Ghi `/reviews` | JWT; tạo mới cần đã thanh toán sản phẩm, sửa của mình, xóa của mình hoặc admin |
| `/internal/carts/{customer_id}`, `/internal/stock/*`, `/internal/payments` | `X-Internal-Token`; JWT admin không thay thế token nội bộ |

`X-User-ID` và `X-Role` không quyết định danh tính/quyền. JWT thiếu hoặc không hợp lệ trả `401` kèm `WWW-Authenticate: Bearer`. Order lấy UUID từ JWT đã xác minh và đọc giỏ qua route nội bộ, không chuyển tiếp token người dùng sang Cart. Token nội bộ không cấp quyền trên API công khai của người dùng.

## Tạo admin

Không có admin hoặc mật khẩu mặc định. Người vận hành tạo tài khoản bằng CLI sau khi Compose healthy:

```powershell
docker compose exec auth-service python -m app.create_admin --email admin@example.com
```

CLI hỏi và xác nhận mật khẩu qua `getpass`; không truyền mật khẩu trên dòng lệnh. Email đã tồn tại sẽ bị từ chối, không tự nâng quyền một tài khoản customer có sẵn. Đăng nhập admin qua `/auth/login` để lấy token quản trị sản phẩm.

## JWT và quyết định kỹ thuật

JWT dùng HS256, có `sub` UUID, `role`, `iat`, `exp`, `iss`, `aud`. Tất cả claim này bắt buộc; thuật toán được cố định phía server. Access token mặc định 30 phút; `ACCESS_TOKEN_MINUTES` cho phép 1–60 phút. Token chỉ chứa định danh/quyền, không chứa mật khẩu.

Package [commerce-security](../../shared/security/README.md) dùng chung bộ kiểm tra chữ ký, thời hạn, issuer, audience, subject và role cho mọi service. Các service không cần gọi Auth trên mỗi request nên JWT đã cấp vẫn xác minh được khi Auth tạm ngừng. Docker build dùng context gốc để cài cùng package này; `.dockerignore` gốc loại `.env`, `.venv`, cache và test khỏi context.

HS256 giữ cấu hình dễ hiểu cho đồ án nhưng mọi service có khóa chung đều có khả năng ký token. Khi cần cách ly quyền ký giữa service, chuyển sang chữ ký bất đối xứng như RS256 với public key cho các service xác minh. Hiện chưa có refresh token, logout có thu hồi, reset mật khẩu, xác minh email hoặc giới hạn tốc độ đăng nhập. Client bỏ token để kết thúc phiên phía client; token đã cấp vẫn có hiệu lực tới hết hạn. `/auth/me` và login đọc trạng thái tài khoản từ Auth DB, còn service nghiệp vụ dùng claim đã ký nên thay đổi role/trạng thái chưa thu hồi token ngay lập tức.

Nginx đã giới hạn login/register và chặn `/internal/*`; khi triển khai VM công khai cần thêm HTTPS và cấu hình IP proxy tin cậy nếu có CDN/load balancer. Giỏ/đơn cũ từng tạo bằng UUID tự nhập không tự được gán sang tài khoản mới; service tiếp tục bảo vệ dữ liệu bằng UUID trong token, không tự nhận UUID cũ từ client.

## Kiểm thử

Từ gốc, dùng `.venv` hiện có hoặc tạo mới, rồi cài dependencies chung:

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest backend/shared/security/tests -q
.\.venv\Scripts\python.exe -m pytest backend/services/auth/tests -q
.\.venv\Scripts\python.exe -m pytest backend/services/order/tests -q
```

Mỗi service chạy pytest trong tiến trình riêng vì các service đều có package `app`. Test Auth kiểm tra hash lưu trong DB, email trùng/chuẩn hóa, login, token, quyền đăng ký, CLI admin, health và cấu hình lỗi. Test security kiểm tra claim bắt buộc, chữ ký/thuật toán sai, hết hạn, role, giả header và token nội bộ. Test Order chạy sáu service qua HTTP thật, đăng ký/đăng nhập Auth, rồi đối chiếu dữ liệu SQL trên sáu SQLite database riêng. Xem [hướng dẫn xác minh toàn luồng](../../../docs/checkout-verification.md) cho PostgreSQL thật.

Nguồn kỹ thuật: [FastAPI về JWT, PyJWT và Argon2](https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/), [PyJWT về issuer, audience và claim bắt buộc](https://pyjwt.readthedocs.io/en/stable/usage.html).

## Email, Google và phiên đăng nhập

Tài khoản mới cần xác thực mã email trước khi đăng nhập. Đã có quên mật khẩu bằng mã dùng một lần, liên kết/đăng nhập Google và đăng xuất từng phiên/tất cả phiên. Reset mật khẩu thu hồi JWT cũ ở mọi service có kiểm tra phiên. Hướng dẫn Client ID, Authorized JavaScript origins, SMTP thật/Mailpit, API và cách kiểm tra nằm tại [tài khoản và vận hành](../../../docs/identity-and-operations.md). Tài khoản có trước migration được giữ nguyên và xem là đã xác thực; cần đăng nhập lại để nhận token có session ID.

## Hồ sơ cá nhân và quên mật khẩu theo bước

`PATCH /auth/me` chỉ sửa các trường hồ sơ của chủ phiên; không đổi email/role/trạng thái xác thực. Thông tin lưu PostgreSQL và được đọc lại qua `GET /auth/me`. Quên mật khẩu chỉ gửi mã cho email đã đăng ký (email lạ trả 404), xác nhận mã qua `/auth/password/verify-code` rồi dùng quyền reset một lần để tạo mật khẩu mới. Xem [hướng dẫn hồ sơ và API](../../../docs/identity-and-operations.md). Migration `0003_profile_recovery` chỉ thêm các cột nullable, giữ tài khoản và password hash hiện có.

Xem [hướng dẫn giỏ hàng và xác nhận điện thoại](../../../docs/cart-and-phone-verification.md) để thử OTP local, kiểm tra tồn kho và trừ giỏ sau thanh toán.


## Điện thoại duy nhất và thay số

Migration `0005_unique_user_phone` chuẩn hóa số cũ và tạo unique index `uq_users_phone`; phát hiện trùng/không hợp lệ sẽ dừng trước khi sửa, cần giải quyết đúng chủ số. Nhiều user có thể chưa có số (NULL), nhưng một số không thể thuộc nhiều user. Request-code/verify kiểm tra chủ số; xung đột lúc commit trả 409 và rollback. Đổi số cần OTP mới, giữ số cũ khi mã sai/thất bại, giải phóng số cũ sau thành công. Tài khoản không hoạt động cũng không cho tài khoản khác dùng trùng số đang giữ.
