# Review Service

Lưu điểm sao, nội dung nhận xét, phản hồi cửa hàng và lịch sử quản trị trong `review_db`.

| API | Chức năng |
|---|---|
| `GET /reviews?product_id=...` | Danh sách đánh giá công khai |
| `GET /reviews/summary?product_id=...` | Điểm trung bình và số đánh giá |
| `GET /reviews/mine?product_id=...` | Đánh giá của người đang đăng nhập |
| `POST /reviews`, `PATCH/DELETE /reviews/{id}` | Viết, sửa, xóa đánh giá của mình |
| `POST /reviews/with-images`, `PATCH /reviews/{id}/with-images` | Viết hoặc sửa đánh giá có ảnh mới |
| `GET /reviews/{id}/images/{image_id}` | Xem ảnh công khai |
| `GET /reviews/admin/list` | Admin lọc và xem đánh giá |
| `PUT/DELETE /reviews/{id}/reply` | Admin trả lời hoặc bỏ phản hồi |
| `GET /health` | Kiểm tra dịch vụ và database |

Viết mới cần bằng chứng mua hàng từ Order: thanh toán đúng, đơn đã giao và chưa hoàn tiền. Mỗi tài khoản chỉ có một đánh giá cho mỗi sản phẩm; khách không sửa được bài của người khác. Điểm sao từ 1 đến 5. Đánh giá cũ được giữ để không sửa lịch sử khi đổi chính sách.

Order không phản hồi thì từ chối tạm thời; không tự coi khách đã mua. Quan hệ sản phẩm/khách/đơn là mã tham chiếu giữa service, không có khóa ngoại xuyên database.

Review lấy tên hồ sơ từ Auth theo từng trang qua `POST /internal/auth/review-names`. Khi người dùng chưa đặt tên hoặc Auth tạm ngừng, giao diện hiển thị “Khách của Mộc”. Hệ thống không lấy email hoặc tên người nhận hàng để thay thế.

Khi thêm ảnh, giao diện gửi `multipart/form-data` với `payload` là chuỗi JSON và mỗi tệp nằm trong trường `images`. Mỗi đánh giá có tối đa 3 ảnh tĩnh JPG, PNG hoặc WebP, mỗi ảnh tối đa 5 MiB và 4096 × 4096 pixel. Review nén ảnh thành WebP và lưu trong bảng `review_photos` cùng giao dịch với đánh giá.

Khi sửa, `keep_image_ids` chứa các mã ảnh cũ cần giữ. Bỏ qua trường này để giữ toàn bộ, gửi `[]` để gỡ hết. Khi xóa đánh giá, hệ thống xóa cả ảnh đi kèm.

Chạy `python -m pytest backend/services/review/tests -q` từ thư mục gốc để kiểm thử.
