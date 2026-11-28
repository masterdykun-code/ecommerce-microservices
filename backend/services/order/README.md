# Order Service

Điều phối đặt hàng, giá, mã giảm giá, giao hàng, hủy/trả hàng và báo cáo. Chỉ đọc/ghi `order_db`; gọi Cart, Catalog, Payment và Auth qua HTTP nội bộ.

## API chính

| API | Chức năng |
|---|---|
| `POST /orders/quote` | Tính giá hiện tại, giảm giá và phí vận chuyển |
| `POST /orders/checkout` | Kiểm tra giỏ, tạo đơn và giữ tồn kho |
| `GET /orders`, `GET /orders/{id}` | Đơn của khách đang đăng nhập |
| `POST /orders/{id}/reorder` | Tạo đơn mới từ đơn thanh toán thất bại |
| `POST /orders/{id}/returns` | Yêu cầu hủy/trả đơn đã thanh toán |
| `GET /orders/returns` | Theo dõi yêu cầu của khách |
| `GET /orders/admin/returns` | Admin xem yêu cầu |
| `POST /orders/admin/returns/{id}/action` | Duyệt, nhận hàng, hoàn tiền, kiểm tra kết quả |
| `GET /orders/admin/revenue` | Báo cáo ngày/tuần/tháng/năm, lọc nguồn thanh toán |
| `GET /health` | Kiểm tra dịch vụ và database |

API tạo đơn, đặt lại và yêu cầu hủy/trả cần `Idempotency-Key` UUID; khi retry giữ nguyên khóa. Các route admin cần quyền quản trị. API nội bộ không công khai qua gateway.

## Quy tắc mua hàng

- Vận chuyển 25.000đ, miễn từ 500.000đ **sau giảm giá**. Phí lưu vào đơn; cấu hình mới không sửa tổng đơn cũ.
- Thanh toán và giao hàng có trạng thái riêng. Chỉ xác nhận đã trả tiền khi Payment trả kết quả đúng đơn, chủ đơn, tiền tệ và số tiền.
- Thất bại/hết hạn trả phần tồn đã giữ. Thanh toán thành công mới trừ phần giỏ đã mua.
- Đặt lại tạo mã đơn mới, kiểm tra lại giá/tồn kho; không sửa đơn thất bại.
- Chỉ đánh giá mới sau `DELIVERED`. Các đánh giá lịch sử vẫn được giữ.

## Hủy, trả và hoàn tiền

Khách có thể yêu cầu hủy đơn đã trả tiền nhưng chưa gửi; trả hàng sau khi giao trong 7 ngày. Admin duyệt và ghi lý do. Với trả hàng, phải xác nhận đã nhận lại hàng trước khi hoàn. Bản hiện tại xử lý toàn bộ đơn và toàn bộ số tiền, gồm phí vận chuyển.

Catalog hoàn kho một lần; Payment lưu giao dịch hoàn riêng. Đơn gốc vẫn `PAID` để giữ lịch sử thu tiền; yêu cầu hiển thị `REFUNDED` khi có xác nhận hoàn. Kết quả chưa rõ giữ `REFUND_PENDING`, không tự gửi lại lệnh hoàn. Đơn mock cũ không được hoàn qua VNPAY.

## Email giao dịch và hàng đợi bền vững

Sự kiện được lưu cùng giao dịch database vào `notification_outbox`. Worker gửi SMTP riêng, retry có giới hạn; lỗi email không đổi kết quả thanh toán.

`PENDING` chờ gửi, `SENDING` đang gửi, `SENT` đã gửi, `DEAD` cần kiểm tra, `HELD` giữ lại và không gửi. Lỗi sau khi SMTP nhận thư nhưng trước khi lưu trạng thái có thể làm thư được gửi lại; không cam kết email chỉ xuất hiện đúng một lần.

Trước khi bật worker với dữ liệu cũ, xem trước rồi giữ các thư trước mốc đã chọn:

```sh
docker compose run --rm --no-deps order-service python -m app.notification_admin --before 2026-11-28T15:18:35+00:00
docker compose run --rm --no-deps order-service python -m app.notification_admin --before 2026-11-28T15:18:35+00:00 --apply
docker compose up -d notification-worker
```

Mốc trên là lựa chọn của lần nâng cấp này. Khi cài môi trường khác, chọn mốc phù hợp trước khi chạy; không bỏ giữ thư rồi bật worker. `HELD` không có nút gửi lại trong admin. Dùng `compose.mail.yml` khi thử với Mailpit để tránh gửi thư thật.

Admin xem trạng thái tiền ở tab Thanh toán và lịch sử email trong chi tiết đơn. Đã bỏ nút đối soát thủ công; IPN và tác vụ phục hồi vẫn chạy. Lịch sử đối soát cũ vẫn đọc được.

## Kiểm thử

Chạy `python -m pytest backend/services/order/tests -q` từ thư mục gốc. Các test HTTP khởi động đủ 6 service và Nginx với database tạm; không dùng tài khoản/SMTP/VNPAY thật. Kiểm tra PostgreSQL đồng thời: `python backend/testsupport/check_postgres_commerce.py` và `check_postgres_notifications.py` cùng thư mục.
