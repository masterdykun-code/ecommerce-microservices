# ecommerce-microservices

Đồ án thương mại điện tử với React + Vite, FastAPI, PostgreSQL và Docker Compose. Đã có storefront Mộc, Nginx Gateway, Auth, Product/Catalog, Cart, Order, Payment mô phỏng và Review. Xem [hướng dẫn frontend](frontend/README.md) để chạy giao diện và kiểm thử trình duyệt.

## Cấu trúc project

```text
ecommerce-microservices/
├── frontend/                  # React + Vite và ảnh giao diện
├── backend/
│   ├── services/              # Auth, Product, Cart, Order, Payment, Review
│   ├── shared/security/       # Package xác thực dùng chung
│   ├── testsupport/           # Helper kiểm thử Python/Nginx
│   └── requirements-dev.txt
├── gateway/                   # Nginx phục vụ web và proxy API
├── scripts/                   # Seed sản phẩm và tải ảnh mẫu
├── docs/
├── compose.yml
└── compose.debug.yml
```

Các lệnh cài dependencies, chạy Compose và kiểm thử bên dưới được chạy từ thư mục gốc project. Sau khi chuyển sang cấu trúc này, cài lại dependencies để virtualenv nhận đường dẫn mới của package editable. Xem [hướng dẫn backend](backend/README.md).

## Chạy local

Với bản clone mới chưa có `.env` hoặc database, chạy `python scripts/configure-secrets.py --init`. Nếu đã có dữ liệu, giữ `.env` và xem hướng dẫn nâng cấp trong [tài khoản và vận hành](docs/identity-and-operations.md). Sau khi Docker Engine chạy:

```powershell
docker compose -f compose.yml -f compose.mail.yml up -d --build --wait
docker compose ps
docker compose exec auth-service python -m app.create_admin --email admin@example.com
python scripts/seed-demo.py --email admin@example.com
```

Mở cửa hàng tại **http://localhost:8080**. Lấy mã email thử nghiệm tại **http://127.0.0.1:8025**; Mailpit không gửi email ra ngoài. Cấu hình Google/SMTP thật theo [hướng dẫn tài khoản](docs/identity-and-operations.md). Gateway tự build và phục vụ frontend; mọi API đi qua cùng địa chỉ. Script seed hỏi mật khẩu admin và chỉ bổ sung sản phẩm mẫu chưa có. Compose mặc định chỉ publish cổng gateway:

| Service | Đường dẫn qua gateway | Database |
|---|---|---|
| Auth | `/auth/...` | auth_db |
| Product/Catalog | `/products...` | product_db |
| Cart | `/cart...` | cart_db |
| Order | `/orders...` | order_db |
| Payment demo | `/payments...` | payment_db |
| Review | `/reviews...` | review_db |

Swagger ở `/docs/auth`, `/docs/product`, `/docs/cart`, `/docs/order`, `/docs/payment`, `/docs/review`; health backend ở `/health/{service}`. `/health` là liveness của gateway. Đăng ký customer bằng `/auth/register`, xác thực mã email rồi đăng nhập qua `/auth/login`, dùng bearer token cho API được bảo vệ. Admin quản lý sản phẩm; customer sở hữu giỏ/đơn/giao dịch theo UUID trong JWT và được review sản phẩm đã thanh toán. Gateway chặn `/internal/*`. Xem [Review](backend/services/review/README.md), [Gateway](gateway/README.md), [Auth](backend/services/auth/README.md), [kiến trúc](docs/architecture.md) và [kiểm tra mua hàng/PostgreSQL](docs/checkout-verification.md).

Khi cần cổng debug 8001–8006, dùng `docker compose -f compose.yml -f compose.debug.yml up -d --build`. Override chỉ bind localhost, không dùng để triển khai công khai.

## Chạy test

Từ gốc, tạo `.venv` nếu chưa có rồi cài dependencies chung:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
foreach ($suite in @('backend/shared/security/tests', 'backend/services/auth/tests', 'backend/services/product/tests', 'backend/services/cart/tests', 'backend/services/payment/tests', 'backend/services/review/tests', 'gateway/tests', 'backend/services/order/tests')) {
    & .\.venv\Scripts\python.exe -m pytest $suite -q
    if ($LASTEXITCODE -ne 0) { throw "Tests failed: $suite" }
}
```

Mỗi service chạy pytest trong tiến trình riêng vì cùng dùng package tên `app`. Test tích hợp chạy sáu API, Nginx thật, migration và đối chiếu SQL trên SQLite. Để chạy đủ test gateway, cài Nginx vào PATH hoặc đặt `NGINX_BINARY` theo [hướng dẫn](gateway/README.md); nếu thiếu binary các test cần Nginx sẽ skip. Khóa hàng/cạnh tranh PostgreSQL cần kiểm tra bổ sung bằng Compose.

Docker build API dùng context gốc để cài `backend/shared/security`; gateway cũng dùng context gốc với `gateway/Dockerfile` để build frontend. `.dockerignore` loại secrets local, công cụ test, virtualenv và cache. Compose giữ database trong volume riêng. Payment vẫn là mô phỏng. Đã có thời hạn giữ kho, worker đối soát, phiên có thể thu hồi, upload ảnh, trạng thái giao hàng riêng và cấu hình HTTPS. Xem [triển khai Linux VM, backup và restore](docs/cloud-deployment.md).

## Quản trị vận hành

Admin mở **http://localhost:8080/quan-ly** để xem doanh thu theo ngày/tuần/tháng/năm, xuất CSV, quản lý sản phẩm, tạo và theo dõi mã giảm giá, quản lý/phản hồi đánh giá. Khách áp mã trong giỏ và viết bình luận sau khi đã thanh toán sản phẩm. Xem [quy tắc nghiệp vụ, API và cách kiểm tra](docs/admin-operations.md).

## Tài khoản và vận hành mới

Đăng nhập Google, xác thực email/quên mật khẩu bằng mã, thu hồi phiên, nhận hàng, quản lý giao hàng, sửa kho chống ghi đè, upload ảnh và nhật ký admin: [hướng dẫn chi tiết](docs/identity-and-operations.md). CI tự kiểm tra backend/frontend/Compose và PostgreSQL; xem [triển khai](docs/cloud-deployment.md).

Xem [hướng dẫn giỏ hàng và xác nhận điện thoại](docs/cart-and-phone-verification.md) để thử OTP local, kiểm tra tồn kho và trừ giỏ sau thanh toán.

## Hoàn thiện triển khai và kiểm chứng cloud

- [Những chỗ cần điền thủ công: VM, domain, SMTP/SMS, GitHub secrets, S3](docs/manual-cloud-setup.md).
- [Prometheus, Grafana, cảnh báo và request ID](docs/monitoring.md).
- [Lab lỗi, đối chiếu PostgreSQL và thử tải 1–2 replica](docs/cloud-experiments.md).
- [Kết quả kiểm thử thực tế](docs/implementation-verification.md).

Workflow CI kiểm tra code và Docker; publish/deploy được gọi thủ công, yêu cầu CI thành công đúng SHA trên develop. `scripts/release.py` chốt image digest, backup/restore thử trước migration và giữ ứng dụng dừng nếu nâng cấp thất bại trong bảo trì. Cần cấu hình thủ công theo tài liệu trước khi chạy trên VM thật.
