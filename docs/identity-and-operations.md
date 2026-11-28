# Tài khoản, tồn kho và vận hành đơn hàng

## Chạy tại máy

Các lệnh chạy tại thư mục gốc project. Docker Desktop phải đang hoạt động.

```powershell
# Chỉ dùng --init cho bản clone mới chưa có .env/database.
python scripts/configure-secrets.py --init
docker compose -f compose.yml up -d --build --wait
```

Nếu đã có `.env`, giữ file đó. Nếu database đang dùng mật khẩu mẫu, backup trước rồi chạy `python scripts/configure-secrets.py --rotate-existing`; lệnh này dừng các API, đổi mật khẩu role PostgreSQL và ghi lại `.env`. Sau đó chạy lại Compose với đúng các override đang dùng. Các phiên JWT cũ sẽ mất hiệu lực. Không đổi riêng `POSTGRES_PASSWORD` trong `.env` của database đã có volume vì biến đó không tự đổi mật khẩu role hiện hữu.

- Cửa hàng: http://localhost:8080
- Mã email gửi đến Inbox/Spam qua SMTP trong `.env`. Điền cấu hình SMTP trước khi thử đăng ký/quên mật khẩu.
- Mailpit chỉ là tùy chọn kiểm thử/CI. Thêm `-f compose.mail.yml` sẽ thay SMTP thật bằng hộp thư nội bộ http://127.0.0.1:8025; không dùng overlay này khi gửi Gmail.
- Tài khoản admin vẫn được tạo bằng `docker compose exec auth-service python -m app.create_admin --email admin@example.com`. CLI hỏi mật khẩu, không có mật khẩu admin mặc định.

Tạo tài khoản → đăng nhập bị yêu cầu xác thực → gửi mã → nhập 6 chữ số → đăng nhập. Quên mật khẩu → kiểm tra email đã đăng ký → gửi mã → xác nhận mã → nhập và xác nhận mật khẩu mới ít nhất 12 ký tự → đăng nhập lại. Email chưa đăng ký trả 404 và giao diện ở lại bước nhập email; không gửi thư, không tạo mã hoặc tài khoản mới. Chỉ khi mã đúng mới cấp quyền đặt lại mật khẩu một lần, có hiệu lực 5 phút; quyền này chỉ giữ trong bộ nhớ giao diện, không lưu vào URL hoặc storage. Mã dùng một lần, hết hạn sau 10 phút, tối đa 5 lần nhập sai; gửi lại cách nhau 60 giây, tối đa 6 lần mỗi giờ cho mỗi email/mục đích. Mã được lưu dưới dạng HMAC, không trả qua API hoặc log. Gửi mã mới làm mã cũ mất hiệu lực. Mã xác thực email không dùng để đặt lại mật khẩu.

Reset mật khẩu thu hồi mọi phiên; đăng xuất thu hồi phiên hiện tại. Các service kiểm tra phiên qua Auth trước khi cho phép thao tác có bearer token. Nếu Auth không phản hồi, yêu cầu được bảo vệ trả 503. Dịch vụ đọc catalog công khai vẫn hoạt động. Khi chạy từng service ngoài Compose, cấu hình `AUTH_SESSION_CHECK_URL` và `INTERNAL_API_TOKEN` tương ứng để giữ cơ chế thu hồi phiên.

## Bật Google

Tạo OAuth client loại **Web application**, cấu hình OAuth branding/audience và Authorized JavaScript origins theo [Google Identity Services](https://developers.google.com/identity/gsi/web/guides/get-google-api-clientid):

```text
http://localhost
http://localhost:8080
http://localhost:5173
```

Thêm origin HTTPS khi triển khai. Origin gồm scheme, hostname và cổng, không có đường dẫn. Bản này dùng nút GIS nhận ID token trong JavaScript, không dùng server authorization-code redirect; **Authorized redirect URIs để trống**. Docker local dùng nhất quán `http://localhost:8080`. Frontend tự chuyển từ `http://127.0.0.1:8080` sang localhost trước khi khởi tạo đăng nhập, giữ đường dẫn/query/fragment. Các cổng dev khác vẫn cần origin tương ứng trong Google Console.

Ghi **Client ID** vào `.env`:

```dotenv
GOOGLE_CLIENT_ID=YOUR_CLIENT_ID.apps.googleusercontent.com
```

```powershell
docker compose -f compose.yml up -d auth-service
```

Không cần build lại frontend: `/auth/google/config` cung cấp Client ID và nonce khi chạy. Không dùng Client Secret cho luồng này. Backend xác minh chữ ký, hạn token và audience qua thư viện google-auth, kiểm tra issuer, nonce, email_verified; tài khoản được định danh bằng `sub`, không bằng email. Google phải có quyền xác thực email Gmail/Workspace đó. Với email bên thứ ba không có claim Workspace, đăng ký bằng mã email trước.

Tài khoản trùng email chưa liên kết được yêu cầu đăng nhập bằng mật khẩu rồi chọn **Bảo mật tài khoản → liên kết Google**. Không tự ghép tài khoản chỉ vì trùng email. Tài khoản mới từ Google luôn là customer. Nút Google chỉ xuất hiện khi đã có Client ID. Tự chọn tài khoản và cấp quyền trên trình duyệt để xác minh với Google thật; các test tự động mô phỏng kết quả xác minh Google, không thay thế lần thử này.

## Gửi mã đến email thật

Điền cấu hình SMTP của nhà cung cấp trực tiếp vào `.env`; không commit hoặc gửi mật khẩu trong chat:

```dotenv
SMTP_HOST=your-smtp-host
SMTP_PORT=587
SMTP_FROM=Your Shop <verified-sender@example.com>
SMTP_USERNAME=your-smtp-user
SMTP_PASSWORD=your-provider-credential
SMTP_STARTTLS=true
SMTP_SSL=false
```

Port 465 thường dùng `SMTP_SSL=true`, `SMTP_STARTTLS=false`; dùng đúng hướng dẫn nhà cung cấp. Với nhà cung cấp yêu cầu app password, dùng app password thay mật khẩu đăng nhập chính. Địa chỉ gửi cần được xác minh theo chính sách của nhà cung cấp.

Khi dùng SMTP thật, chạy **không kèm compose.mail.yml**, vì override đó cố ý đưa email về Mailpit:

```powershell
docker compose up -d auth-service
```

Thiếu SMTP trả 503. Yêu cầu xác thực email đăng ký vẫn dùng thông báo chung. Với quên mật khẩu, backend chỉ chấp nhận email đã đăng ký và còn hoạt động; email không phù hợp trả 404. Nếu SMTP lỗi, mã bị vô hiệu hóa và luồng quên mật khẩu trả 503, không chuyển sang bước nhập mã/mật khẩu. Log lỗi không chứa mã hoặc mật khẩu. Khi vận hành phải theo dõi log/lỗi gửi thư, quota và thư mục spam của nhà cung cấp.

## API tài khoản

| Method | API | Kết quả |
|---|---|---|
| POST | `/auth/register` | 201, customer chưa xác thực |
| POST | `/auth/email/request-code` | 202, gửi mã xác thực nếu phù hợp |
| POST | `/auth/email/verify` | 200, xác thực email; mã không hợp lệ trả 400 |
| POST | `/auth/login` | JWT có session ID; email chưa xác thực trả 403 |
| PATCH | `/auth/me` | Cập nhật hồ sơ của chủ phiên: họ tên, điện thoại, ngày sinh, địa chỉ, tỉnh/thành phố |
| GET | `/auth/google/config` | Client ID và nonce; cookie HttpOnly |
| POST | `/auth/google` | Đăng nhập bằng ID token Google |
| POST | `/auth/google/link` | Liên kết Google với phiên đang đăng nhập |
| POST | `/auth/password/request-code` | 202 nếu email đã đăng ký; 404 nếu chưa đăng ký |
| POST | `/auth/password/verify-code` | Mã + email → quyền đặt lại mật khẩu một lần, hiệu lực 5 phút |
| POST | `/auth/password/reset` | reset_token + email + password; thu hồi mọi phiên |
| POST | `/auth/logout` | 204, thu hồi phiên hiện tại |
| POST | `/auth/logout-all` | 204, thu hồi mọi phiên |

Gateway giới hạn các yêu cầu xác thực theo IP. `/internal/auth/introspect` chỉ cho các service có token nội bộ; gateway không mở đường dẫn này.

## Hồ sơ cá nhân và trang đơn hàng

Mở **http://localhost:8080/tai-khoan** hoặc menu tài khoản → **Hồ sơ cá nhân**. Có thể cập nhật họ tên, số điện thoại, ngày sinh (không bắt buộc), địa chỉ và tỉnh/thành phố. Email đăng nhập hiển thị chỉ đọc; API không nhận thay đổi email, role, ID hoặc trạng thái xác thực qua hồ sơ. Ngày sinh không được ở tương lai; số điện thoại được chuẩn hóa và kiểm tra ở backend. Dữ liệu lưu trong Auth DB, đọc lại sau đăng nhập/reload; chỉ chủ phiên được sửa.

Thông tin nhận hàng từ hồ sơ được điền sẵn khi mở giỏ cho đơn tiếp theo. Có thể chọn địa chỉ khác ở checkout. Lưu/đổi/xóa địa chỉ mặc định không thay địa chỉ của đơn đã tạo hoặc một lần checkout đang chờ xác nhận.

Trang **/don-hang** có ảnh sản phẩm, giá/số lượng từ snapshot đơn, khối người nhận riêng, trạng thái thanh toán, tiến trình giao hàng và vận đơn. Giá/ảnh trong catalog không làm thay đổi số tiền của đơn. Thẻ đơn và hồ sơ có bố cục riêng cho màn hình nhỏ.

Luồng mới dùng `/auth/password/verify-code` trước khi hiện mật khẩu mới. API reset cũ dùng email + code + password vẫn tương thích nếu mã đúng, chưa hết hạn/chưa dùng; cả hai cách đều chỉ đổi mật khẩu tài khoản đã có và thu hồi mọi phiên. Gửi mã mới vô hiệu hóa quyền reset trước đó.

## Tồn kho và ảnh sản phẩm

`stock` là số lượng khả dụng sau khi trừ lượng đang giữ. Sửa mô tả/tên/giá không được gửi lại tồn kho cũ. Khi điều chỉnh kho bằng PATCH, gửi `stock` và `expected_stock_version` đã đọc từ GET product. PUT thay toàn bộ sản phẩm cũng phải có phiên bản này. Nếu kho đã thay đổi, trả 409 và không lưu một phần thông tin; admin tải lại rồi quyết định điều chỉnh. Tránh tự retry một giá trị kho cũ. Mỗi thay đổi khả dụng khi giữ/trả/trừ kho tăng stock_version; mỗi điều chỉnh thủ công lưu trước/sau/người thực hiện trong `stock_adjustments`.

Admin upload bằng `POST /products/media` (multipart field `file`): JPEG/PNG/WebP tối đa 5 MiB, tối đa 4096×4096. Server kiểm tra nội dung, mã hóa lại WebP và tạo tên ngẫu nhiên. File nằm ở volume `product_media`, URL `/products/media/<uuid>.webp` được lưu trong Product DB. Ảnh giao diện/ảnh mẫu vẫn ở frontend. Không upload SVG hoặc dùng tên file do client cung cấp làm đường dẫn lưu. URL ảnh cũ và ảnh mẫu vẫn dùng được.

## Đơn hàng và đối soát

Checkout nhận `shipping` gồm `full_name`, `phone`, `address`, `city`. Giá, danh tính và tổng tiền vẫn lấy từ server. Thông tin nhận hàng và ưu đãi được chụp lại cùng đơn; dùng lại Idempotency-Key với địa chỉ hoặc mã khác trả 409. Đơn cũ giữ nguyên dữ liệu và có thể chưa có địa chỉ; không bịa địa chỉ cho đơn cũ.

- `ORDER_HOLD_MINUTES=30` là thời hạn giữ hàng mặc định.
- Worker chạy mỗi 30 giây, khôi phục các ý định đã lưu và hủy đơn chờ thanh toán đã hết hạn.
- Thanh toán kiểm tra hạn ngay trong khóa hàng của đơn. Đơn hết hạn không tạo giao dịch mới.
- Nếu đã lưu ý định thanh toán, worker tiếp tục đúng kết quả/idempotency key đó; không hết hạn rồi hoàn hàng khi giao dịch còn chưa rõ kết quả.
- Timeout giữ/trả/trừ kho hoặc thanh toán để lại trạng thái đang chờ và được thử lại. Chỉ trả lượt mã sau khi xác nhận hoàn kho/hủy/thất bại.
- Đơn hết hạn được lưu `CANCELLED` và `cancellation_reason=EXPIRED`; nếu chưa hoàn kho xong, vẫn là `CANCEL_PENDING`.

Xem worker bằng `docker compose logs --tail=100 order-worker`. Có thể chạy một lượt bằng `docker compose exec order-service python -m app.worker --once`. Nhiều lượt chạy đồng thời vẫn dùng khóa đơn và thao tác nội bộ idempotent. Worker không tự chọn thanh toán thành công cho đơn khách chưa yêu cầu trả tiền.

Admin → Đơn hàng: lọc thanh toán/giao hàng, tìm bằng UUID đơn/khách hoặc tên người nhận, xem địa chỉ và lịch sử. Chỉ đơn `PAID` + `SUCCEEDED` + có payment ID mới được xử lý:

```text
UNFULFILLED → PACKING → SHIPPED → DELIVERED
```

Chuyển sang SHIPPED cần đơn vị vận chuyển và mã vận đơn. API nhận `expected_status` để phát hiện form cũ; không cho bỏ bước, đảo ngược hoặc đổi trạng thái tài chính bằng API giao hàng. Customer thấy trạng thái và vận đơn trong Đơn hàng của tôi. Đây là thao tác mô phỏng giao hàng của cửa hàng, chưa kết nối đơn vị vận chuyển thật.

API admin: `GET /orders/admin/list`, `PATCH /orders/admin/{id}/fulfillment`, `GET /orders/admin/{id}/history`. Nhật ký sản phẩm/ưu đãi/đánh giá đọc ở `/products/admin/audit`, `/orders/admin/audit`, `/reviews/admin/audit` và tab Nhật ký. Lịch sử không lưu mã, mật khẩu hoặc nội dung bình luận đã xóa.

## Kiểm chứng

Chạy `python scripts/run-tests.py --browser` để chạy các suite trong tiến trình riêng, build frontend và chạy browser. Cần cài dependencies backend, `npm ci` trong frontend và browser/Nginx theo hướng dẫn. Test HTTP/browser dùng database SQLite tạm và SMTP loopback; test PostgreSQL dưới đây tạo database riêng, chạy cạnh tranh và xóa đúng database tạm sau khi xong:

```powershell
python backend/testsupport/check_postgres_inventory.py
python backend/testsupport/check_postgres_identity.py
python backend/testsupport/check_postgres_promotions.py
```

Kiểm tra thủ công: đăng ký/xác thực email; thử mã sai/hết hạn/dùng lại; reset rồi thử mật khẩu cũ và phiên ở tab khác; đăng nhập Google và liên kết tài khoản cũ; mở form sản phẩm, đặt đơn ở cửa sổ khác rồi lưu mô tả; kiểm tra tồn kho không tăng; upload ảnh rồi recreate container; thử thanh toán thành công/thất bại/lặp; theo dõi đơn hết hạn và giao hàng tuần tự. Đối chiếu các bảng `users`, `email_codes`, `auth_sessions`, `stock_adjustments`, `inventory_reservations`, `orders`, `coupon_usages`, `order_events`, `admin_audit`.

Quy tắc mã dùng một lần và khôi phục tài khoản tham khảo [OWASP Forgot Password](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html); xác minh Google theo [Google server verification](https://developers.google.com/identity/gsi/web/guides/verify-google-id-token).
