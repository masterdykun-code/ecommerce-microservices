# Backend

Sáu FastAPI service, mỗi service có PostgreSQL và Alembic riêng.

| Service | Sở hữu dữ liệu |
|---|---|
| `auth` | Tài khoản, phiên đăng nhập, mã xác nhận |
| `product` | Sản phẩm, SKU, tồn kho và biên nhận giữ/trả kho |
| `cart` | Giỏ hàng và biên nhận dọn giỏ |
| `order` | Đơn, phí ship, mã giảm giá, giao hàng, đổi trả và email |
| `payment` | Phiên VNPAY, giao dịch thanh toán và hoàn tiền |
| `review` | Đánh giá và phản hồi của cửa hàng |

## Chạy và xem API

Chạy `docker compose up -d --build --wait` từ gốc. Swagger: `http://localhost:8080/docs/auth`, thay `auth` bằng tên service cần xem. Health: `/health/auth`, `/health/product`…

Mỗi service dùng `app/` cho code, `alembic/versions/` cho thay đổi database, `tests/` cho kiểm thử. Sửa schema cần thêm migration; không sửa migration cũ đã dùng.

Các route `/internal/*` chỉ dành cho service gọi nhau, có token nội bộ và bị Nginx chặn từ trình duyệt. API công khai lấy người dùng từ JWT; không tin `X-User-ID` hoặc `X-Role` do client gửi.

## Kiểm thử

```powershell
python -m pip install -r backend/requirements-dev.txt
python scripts/run-tests.py
python backend/testsupport/check_postgres_commerce.py
```

Chạy pytest từng service trong tiến trình riêng vì đều dùng package tên `app`. PostgreSQL check tạo database tạm có tên riêng, kiểm tra xong xóa đúng database đó. Email và provider trong test là giả.

## Bảo trì

```powershell
python scripts/auth-cleanup.py
python scripts/auth-cleanup.py --apply --keep-days 1
```

Lệnh đầu chỉ xem số dòng đủ điều kiện dọn. Chỉ dọn phiên/mã đã hết hạn quá thời gian giữ; không xóa tài khoản, đơn, giao dịch hoặc audit.

Xem [schema và quan hệ](../docs/database.md), [kiến trúc](../docs/architecture.md) và README trong từng service.

Mã Python trong `services/*/app` được định dạng bằng Ruff (có trong requirements-dev). Kiểm tra import thừa/tên chưa định nghĩa và định dạng trước khi thêm chức năng mới; không sửa migration đã phát hành để đổi lịch sử database.

Ch?y `python scripts/format-backend.py` ?? ki?m tra, th?m `--write` ?? ??nh d?ng v? b? import th?a. CI ki?m tra l?i c?ng quy t?c.

Đối chiếu dữ liệu đang có: `python backend/testsupport/check_live_checkout_state.py`. Lệnh đọc Order/Payment/Catalog/Cart, tính cả phí ship và hoàn tiền thủ công; không tạo giao dịch. Chạy lúc không có checkout/hoàn đang xử lý để tránh đọc hai thời điểm khác nhau giữa service.
