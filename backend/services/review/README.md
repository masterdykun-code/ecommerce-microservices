# Review Service

Lưu điểm sao, nội dung nhận xét, phản hồi cửa hàng và lịch sử quản trị trong `review_db`.

| API | Chức năng |
|---|---|
| `GET /reviews?product_id=...` | Danh sách đánh giá công khai |
| `GET /reviews/summary?product_id=...` | Điểm trung bình và số đánh giá |
| `GET /reviews/mine?product_id=...` | Đánh giá của người đang đăng nhập |
| `POST /reviews`, `PATCH/DELETE /reviews/{id}` | Viết, sửa, xóa đánh giá của mình |
| `GET /reviews/admin/list` | Admin lọc và xem đánh giá |
| `PUT/DELETE /reviews/{id}/reply` | Admin trả lời hoặc bỏ phản hồi |
| `GET /health` | Kiểm tra dịch vụ và database |

Viết mới cần bằng chứng mua hàng từ Order: thanh toán đúng, đơn đã giao và chưa hoàn tiền. Mỗi tài khoản chỉ có một đánh giá cho mỗi sản phẩm; khách không sửa được bài của người khác. Điểm sao từ 1 đến 5. Đánh giá cũ được giữ để không sửa lịch sử khi đổi chính sách.

Order không phản hồi thì từ chối tạm thời; không tự coi khách đã mua. Quan hệ sản phẩm/khách/đơn là mã tham chiếu giữa service, không có khóa ngoại xuyên database.

Kiểm thử: `python -m pytest backend/services/review/tests -q` từ thư mục gốc. Xem [quan hệ dữ liệu](../../../docs/database.md).
