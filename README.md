# Mộc — ecommerce-microservices

Đồ án thương mại điện tử môn Điện toán đám mây. Giao diện React + Vite, backend FastAPI, PostgreSQL và Nginx; chạy bằng Docker Compose.

Địa chỉ bản demo trên AWS EC2 là **https://mocdongian.duckdns.org**.

## Chức năng

- Đăng ký, đăng nhập Google, xác thực email, quên mật khẩu và sửa hồ sơ.
- Xem/tìm sản phẩm, lọc giá/danh mục, giỏ hàng và mã giảm giá.
- Đặt hàng, thanh toán VNPAY Sandbox, theo dõi giao hàng và đặt lại đơn thất bại.
- Đánh giá sau khi đã nhận hàng; cửa hàng có thể phản hồi.
- Yêu cầu hủy/trả hàng, admin duyệt và ghi nhận hoàn tiền thủ công.
- Admin quản lý SKU, ngừng bán/mở bán lại, tồn kho, doanh thu và email đơn hàng.

VNPAY Sandbox dùng tiền thử nghiệm. Thanh toán cần chữ ký và dữ liệu giao dịch hợp lệ. Hoàn tiền do cửa hàng xử lý bên ngoài và admin ghi nhận; website không tự chuyển tiền.

## Chạy bằng Docker

Cần Docker Desktop/Engine đang chạy và Python 3 để tạo cấu hình.

```powershell
# Chỉ chạy bước này khi chưa có .env.
python scripts/configure-secrets.py --init
```

Xem [.env.example](.env.example) khi điền SMTP, Google Client ID và VNPAY. Không đưa `.env` lên Git.

```powershell
docker compose up -d --build --wait
docker compose exec auth-service python -m app.create_admin --email admin@example.com
python scripts/seed-demo.py --email admin@example.com
```

Mở **http://localhost:8080**. Admin không có mật khẩu mặc định; CLI hỏi mật khẩu khi tạo lần đầu. Nếu đã có tài khoản/database, giữ chúng và dùng tài khoản hiện có.

Gateway phục vụ cả frontend và API. Muốn chạy Vite để sửa giao diện nhanh:

```powershell
cd frontend
npm ci
npm run dev
```

Vite mặc định ở `http://localhost:5173`; backend vẫn chạy bằng Compose. Xem [frontend](frontend/README.md) và [backend](backend/README.md).

## Quy tắc đang áp dụng

- Phí ship **25.000đ**, miễn phí từ **500.000đ sau giảm giá**. Đơn cũ giữ số tiền cũ.
- Ngừng bán chỉ ẩn sản phẩm khỏi danh sách bán; lịch sử đơn vẫn còn.
- Thanh toán thất bại: đặt lại thành đơn mới, kiểm tra lại giá và kho.
- Hủy đơn đã trả tiền khi chưa gửi hàng; trả hàng trong **7 ngày sau khi giao**. Hiện chỉ hỗ trợ yêu cầu hoàn toàn bộ đơn.
- Tiền hoàn và nhập lại kho được ghi nhận riêng. Với hàng khách trả, admin chọn số lượng còn bán được sau khi nhận và kiểm tra hàng.
- Admin xem chi tiết giao dịch; thao tác đối soát thủ công cũ đã gỡ.
- Email cũ có trạng thái `HELD` được giữ lại, không tự gửi. Worker gửi các sự kiện mới.

Nếu IPN từ VNPAY bị thiếu và API truy vấn chưa trả kết quả hợp lệ, đơn tiếp tục chờ. Trường hợp này cần kiểm tra merchant; không gán thành công bằng tay.

## Cấu trúc

```text
frontend/                  Giao diện khách và admin
backend/services/          auth, product, cart, order, payment, review
backend/shared/security/   Xác thực và ghi nhận request dùng chung
backend/testsupport/       Kiểm thử HTTP, PostgreSQL và SMTP giả
gateway/                  Nginx và cấu hình phục vụ web
deploy/                   HTTPS, giám sát và lịch tác vụ Linux
scripts/                  Cấu hình, kiểm thử, phát hành và sao lưu
```

## Kiểm thử

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
npm ci --prefix frontend
.\.venv\Scripts\python.exe scripts/run-tests.py --browser
.\.venv\Scripts\python.exe backend/testsupport/check_postgres_commerce.py

# Khi Docker local đang chạy: chỉ đọc, không tạo đơn/thanh toán mới.
.\.venv\Scripts\python.exe backend/testsupport/check_live_checkout_state.py
```

Kiểm thử dùng database tạm, SMTP giả và thanh toán giả. Không dùng giao dịch hay email thật để chạy test. Trên Windows, test trình duyệt dùng Edge; trên Linux cần cài Chromium cho Playwright.

## Vận hành

- [Backend](backend/README.md) mô tả trách nhiệm và database của từng service.
- [Nginx](gateway/README.md) liệt kê các đường dẫn API và health check.
- Xem cách cấu hình email, đăng nhập Google và thanh toán trong [Auth Service](backend/services/auth/README.md) và [Payment Service](backend/services/payment/README.md).
