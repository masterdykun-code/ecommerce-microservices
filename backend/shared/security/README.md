# commerce-security

Package Python dùng chung, chứa `get_principal`, `get_customer_id`, `require_admin`, `require_internal_token`. Không chứa model/database hoặc thực hiện HTTP; mỗi service vẫn sở hữu dữ liệu và chạy độc lập.

- JWT HS256 lấy từ `Authorization: Bearer ...`; kiểm tra chữ ký và bắt buộc `sub`, `role`, `iat`, `exp`, `iss`, `aud`. Subject phải là UUID, role chỉ `customer`/`admin`, timestamp là số nguyên và token chưa hết hạn.
- `JWT_SECRET_KEY` cần ít nhất 32 byte; issuer mặc định `cloud-ecommerce-auth`, audience `cloud-ecommerce`. Cấu hình thiếu/sai trả `503`, không bỏ qua xác thực.
- API admin trả `403` nếu JWT hợp lệ nhưng role không đủ quyền. Token sai/thiếu trả `401` kèm `WWW-Authenticate: Bearer`.
- API nội bộ yêu cầu `X-Internal-Token` khớp `INTERNAL_API_TOKEN`, so sánh bằng `secrets.compare_digest`. Định danh/role do client gửi bằng `X-User-ID`/`X-Role` không được sử dụng.

Chạy `python -m pip install -r backend/requirements-dev.txt` từ gốc để cài package editable và dependencies các service. Dockerfile từng service dùng build context gốc, cài package này trước requirements/app của service. Ví dụ build riêng Product từ gốc: `docker build -f backend/services/product/Dockerfile .`.

Không sao chép bộ kiểm tra JWT vào từng service, tránh các service vô tình áp dụng điều kiện claim khác nhau. Khi sửa contract package, chạy `python -m pytest backend/shared/security/tests -q` và test các service trong tiến trình riêng. Xem [Auth](../../services/auth/README.md) về giới hạn HS256, vòng đời token và hướng triển khai tiếp.
