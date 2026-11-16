# Backend

Mã nguồn sáu microservice FastAPI, package xác thực dùng chung và các helper kiểm thử nằm trong thư mục này. Mỗi service giữ API, database, migration, dependencies và Dockerfile riêng.

```text
backend/
├── services/
│   ├── auth/
│   ├── product/
│   ├── cart/
│   ├── order/
│   ├── payment/
│   └── review/
├── shared/
│   └── security/
├── testsupport/
└── requirements-dev.txt
```

## Chạy từ thư mục gốc project

Các lệnh dưới đây chạy tại thư mục chứa `compose.yml`, `frontend/` và `backend/`. Đường dẫn editable package trong `backend/requirements-dev.txt` cũng lấy thư mục gốc làm điểm bắt đầu.

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
docker compose up -d --build
docker compose exec auth-service python -m app.create_admin --email admin@example.com
```

Với virtualenv đã cài package trước khi đổi cấu trúc, chạy lại lệnh cài dependencies trên để cập nhật vị trí `commerce-security`. API vẫn đi qua `http://localhost:8080`; cấu hình service và volume database được giữ nguyên.

Docker build tiếp tục dùng context gốc để truy cập cả `backend/services/` và `backend/shared/security/`. Ví dụ build riêng Product từ gốc:

```powershell
docker build -f backend/services/product/Dockerfile .
```

## Kiểm thử

Chạy từng suite trong tiến trình riêng vì các service cùng dùng package Python tên `app`:

```powershell
foreach ($suite in @('backend/shared/security/tests', 'backend/services/auth/tests', 'backend/services/product/tests', 'backend/services/cart/tests', 'backend/services/payment/tests', 'backend/services/review/tests', 'gateway/tests', 'backend/services/order/tests')) {
    & .\.venv\Scripts\python.exe -m pytest $suite -q
    if ($LASTEXITCODE -ne 0) { throw "Tests failed: $suite" }
}
```

Test HTTP chạy service trong tiến trình riêng, áp dụng migration và đối chiếu SQL trên SQLite tạm. Helper `testsupport.gateway` tìm Nginx và frontend build tại thư mục gốc; xem [Gateway](../gateway/README.md). Test browser vẫn chạy từ gốc bằng `python -m pytest frontend/tests/test_browser.py -q -s` sau khi build frontend. Kiểm tra PostgreSQL bằng Compose theo [hướng dẫn mua hàng](../docs/checkout-verification.md).

Tài liệu service: [Auth](services/auth/README.md), [Product](services/product/README.md), [Cart](services/cart/README.md), [Order](services/order/README.md), [Payment](services/payment/README.md), [Review](services/review/README.md), [Security](shared/security/README.md).

`gateway/`, `frontend/`, `scripts/`, `docs/` và các file Compose ở gốc phục vụ toàn project. Ảnh minh họa vẫn nằm trong `frontend/public/images/`; Product chỉ lưu `image_url`, chưa có API upload ảnh.

## Kết quả kiểm tra sau khi tổ chức lại thư mục

Đã đối chiếu 217 file ngay sau khi di chuyển để xác nhận nội dung được giữ nguyên, sau đó cập nhật các đường dẫn cấu hình/tài liệu cần thiết. Kiểm tra mã nguồn sau cùng xác nhận các file nghiệp vụ và migration không bị thay đổi trong lần sắp xếp này.

| Phạm vi | Kết quả thực tế |
|---|---|
| Shared security | 19 passed |
| Auth | 15 passed |
| Product | 30 passed |
| Cart | 10 passed |
| Payment | 17 passed |
| Review | 38 passed |
| Order | 78 passed |
| Gateway | 40 passed |
| Tổng tám suite Python | **247 passed** |
| Frontend unit tests | 5 passed |
| Browser qua sáu API và Nginx thật | 7 passed; pytest wrapper 1 passed, 1 skipped do biến thể direct không phục vụ web |
| Frontend production build | Passed |
| `pip check`, import package từ vị trí mới | Passed |
| Compose thường/debug và đường dẫn Dockerfile/COPY | Passed |

Các test tích hợp dùng SQLite tạm và Nginx native Windows, không sử dụng dữ liệu PostgreSQL hiện hữu. Docker Engine chưa hoạt động (`docker_engine` named pipe không tồn tại), nên chưa build/chạy image Linux hoặc kiểm tra PostgreSQL qua Compose. Có cảnh báo deprecation sẵn có từ Starlette/Alembic và cảnh báo Docker CLI không đọc được config người dùng; các kiểm tra kể trên đều hoàn thành thành công.

## Quản trị vận hành

Order sở hữu mã giảm giá, lượt giữ/dùng/trả và snapshot tiền hàng/giảm giá/tổng thanh toán; khóa PostgreSQL đảm bảo hạn mức khi có yêu cầu đồng thời. Báo cáo chỉ cộng đơn đã thanh toán, theo paid_at và múi giờ cửa hàng. Review có danh sách quản trị, đánh giá của bản thân, lọc sao và phản hồi cửa hàng. Xem [quy tắc, API và kiểm thử](../docs/admin-operations.md).
