# Product / Catalog Service

Quản lý sản phẩm và tồn kho trong `product_db`. Tên thư mục `product` được giữ để không đổi cấu hình triển khai; trong sơ đồ kiến trúc, đây là Catalog Service.

| API | Chức năng |
|---|---|
| `GET /products` | Danh sách, tìm theo tên/SKU; `search`, `category`, `offset`, `limit` |
| `GET /products/{id}` | Chi tiết, kể cả sản phẩm đã ngừng bán để xem lịch sử |
| `GET /products/admin/list` | Admin xem cả sản phẩm ngừng bán |
| `POST /products`, `PATCH /products/{id}` | Admin tạo, sửa sản phẩm |
| `PATCH /products/{id}/stock` | Sửa tồn kho với phiên bản đang xem |
| `DELETE /products/{id}` | Ngừng bán, giữ lịch sử và mã sản phẩm |
| `GET /health` | Kiểm tra dịch vụ và database |

SKU là duy nhất, được viết hoa; có thể tự sinh nếu bỏ trống. Giá phải dương, tồn kho không âm. Dùng `is_active=true` để mở bán lại. Ảnh tải lên được kiểm tra định dạng/kích thước và lưu ở volume backend; database lưu đường dẫn, React chỉ hiển thị.

## Tồn kho khi đặt hàng

Order gọi API nội bộ giữ hàng theo mã đơn, sau đó xác nhận, trả giữ hoặc nhập lại hàng hoàn. Mỗi thao tác lưu biên nhận; gọi lặp không trừ/hoàn kho thêm. Nhập lại chỉ áp dụng cho hàng đã xác nhận bán. Các route nội bộ cần token riêng, không đi qua Nginx công khai.

API trừ kho cũ `/internal/stock/consume` đã bỏ. Bảng lịch sử `inventory_movements` còn giữ để không mất dữ liệu cũ. Không xóa migration hay volume để dọn project.

Kiểm thử: `python -m pytest backend/services/product/tests -q` từ thư mục gốc. Kiểm tra khóa đồng thời và migration PostgreSQL: `python backend/testsupport/check_postgres_commerce.py`.
