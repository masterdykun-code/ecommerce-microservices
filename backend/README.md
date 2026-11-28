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
docker compose -f compose.yml -f compose.mail.yml up -d --build --wait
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

## Kết quả kiểm tra hiện tại

Đã build/chạy Docker Linux, áp dụng migration, kiểm tra PostgreSQL cạnh tranh và SMTP, chạy 321 test backend/gateway/HTTP/script, 8 test frontend và 12 kịch bản trình duyệt. Xem [kết quả thực tế và phạm vi còn cần xác minh](../docs/implementation-verification.md). Có hướng dẫn chạy toàn bộ bằng `python scripts/run-tests.py --browser`.

## Quản trị vận hành

Order sở hữu mã giảm giá, lượt giữ/dùng/trả và snapshot tiền hàng/giảm giá/tổng thanh toán; khóa PostgreSQL đảm bảo hạn mức khi có yêu cầu đồng thời. Báo cáo chỉ cộng đơn đã thanh toán, theo paid_at và múi giờ cửa hàng. Review có danh sách quản trị, đánh giá của bản thân, lọc sao và phản hồi cửa hàng. Xem [quy tắc, API và kiểm thử](../docs/admin-operations.md).

## Tài khoản, tồn kho và đơn hàng

Auth có Google Identity Services, xác thực email, mã reset dùng một lần và phiên có thể thu hồi. Product có stock_version, lịch sử điều chỉnh kho và upload ảnh lưu volume; Order có snapshot nhận hàng, hạn giữ kho, worker đối soát và lịch sử giao hàng. Product/Order/Review lưu nhật ký quản trị trong database riêng. Xem [API, cấu hình SMTP/Google và cách xác minh](../docs/identity-and-operations.md), [Cloud/backup/restore](../docs/cloud-deployment.md).

## Hồ sơ khách hàng

Trang `/tai-khoan` cập nhật hồ sơ lưu trong Auth DB và điền sẵn địa chỉ checkout. Email chưa đăng ký không được gửi mã quên mật khẩu; giao diện chỉ mở mật khẩu mới sau khi mã được xác nhận. Chi tiết trong [hướng dẫn tài khoản](../docs/identity-and-operations.md).
