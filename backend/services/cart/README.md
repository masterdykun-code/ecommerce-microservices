# Cart Service

Lưu giỏ hàng theo tài khoản trong `cart_db`. Sản phẩm được kiểm tra qua Catalog trước khi thêm/sửa; không nhận sản phẩm ngừng bán hoặc số lượng vượt tồn kho.

| API | Chức năng |
|---|---|
| `GET /cart` | Xem giỏ của tài khoản đang đăng nhập |
| `PUT /cart/items/{product_id}` | Thêm hoặc đặt lại số lượng tuyệt đối |
| `DELETE /cart/items/{product_id}` | Bỏ một dòng |
| `DELETE /cart` | Xóa giỏ |
| `GET /health` | Kiểm tra dịch vụ và database |

Giá trong giỏ chỉ để hiển thị; Order luôn đọc lại giá/tồn kho khi tính tiền. Sau thanh toán thành công, Order gửi phần giỏ đã mua cùng phiên bản dòng. Cart trừ đúng phần đó, giữ những món khách thêm sau khi đặt đơn. `cart_completions` ngăn xử lý lặp.

Giỏ hàng không giữ chỗ tồn kho. Việc giữ hàng bắt đầu khi tạo đơn. API nội bộ cần token riêng.

Kiểm thử: `python -m pytest backend/services/cart/tests -q` từ thư mục gốc. Xem [luồng mua hàng](../../../docs/architecture.md).
