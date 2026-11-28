# Kiểm tra mua hàng, giao hàng và hoàn tiền

Thử dữ liệu giả bằng `python scripts/run-tests.py --browser`. Các test dùng database riêng, hộp thư thử và provider giả, không gửi SMTP hoặc VNPAY thật.

## Tự kiểm tra trên giao diện

1. Đăng nhập tài khoản khách, thêm hàng dưới 500.000đ: giỏ phải có phí 25.000đ. Đạt 500.000đ sau giảm giá: phí bằng 0. Kiểm tra lại tổng trong đơn sau khi đặt.
2. Thanh toán thành công: đơn `PAID`, thanh toán `SUCCEEDED`, tồn kho trừ đúng lượng, phần giỏ đã mua được bỏ. Thêm món mới trong lúc thanh toán thì món đó phải còn trong giỏ.
3. Thanh toán thất bại: đơn `PAYMENT_FAILED`, hàng đã giữ được trả lại, giỏ còn nguyên. Đặt lại tạo đơn mới với giá/tồn kho hiện tại; đơn cũ giữ nguyên.
4. Sản phẩm hết hàng/ngừng bán: không đặt mới được. Admin vẫn thấy SKU, dữ liệu và có thể mở bán lại.
5. Khi chưa giao hàng, khách chưa được viết đánh giá. Admin cập nhật lần lượt đóng gói → đã gửi → đã giao; sau đó khách mới viết được.
6. Với đơn đã trả tiền nhưng chưa gửi, khách yêu cầu hủy và ghi lý do. Admin duyệt → kiểm tra số tiền → xác nhận hoàn. Với trả hàng, phải giao thành công, còn trong 7 ngày và admin xác nhận đã nhận lại hàng trước khi hoàn.
7. Khi hoàn có xác nhận: yêu cầu `REFUNDED`, giao dịch hoàn `SUCCEEDED`, kho nhập lại một lần. Đơn/payment thu ban đầu giữ `PAID`/`SUCCEEDED`. Báo cáo có khoản hoàn riêng.
8. Khi provider/service không phản hồi: yêu cầu tiếp tục chờ, không được hiện đã hoàn. Không tạo giao dịch hoàn khác để thử lại. Kiểm tra merchant khi chưa có kết quả xác thực.

Các bước với VNPAY cần merchant Sandbox hỗ trợ. Hiện chưa kiểm chứng Refund với merchant đang dùng; lỗi QueryDr 99 còn là việc bên ngoài cần xử lý. Chỉ sử dụng giao dịch thử do bạn chủ động tạo cho bước xác minh này.

## Đối chiếu database

Mở `psql` trong container database tương ứng, dùng user/database của file cấu hình; không cần publish cổng PostgreSQL. Các câu lệnh dưới đây chỉ đọc:

```sql
-- order_db: tổng đơn phải bằng tiền hàng - giảm giá + phí ship.
SELECT id, status, payment_status, total_amount, shipping_fee,
       cart_cleanup_status, fulfillment_status, payment_provider
FROM orders ORDER BY created_at DESC LIMIT 10;

SELECT id, order_id, kind, status, amount, stock_returned, refund_id
FROM return_requests ORDER BY created_at DESC LIMIT 10;

SELECT status, count(*) FROM notification_outbox GROUP BY status;

-- payment_db: thu và hoàn là hai bản ghi riêng.
SELECT id, order_id, status, amount FROM payments;
SELECT id, order_id, payment_id, status, amount FROM refunds;

-- product_db: giữ/hoàn/trừ kho theo từng mã đơn.
SELECT order_id, status FROM inventory_reservations;
SELECT id, sku, is_active, stock FROM products ORDER BY id;

-- cart_db: biên nhận chỉ được tạo một lần cho đơn trả tiền thành công.
SELECT order_id FROM cart_completions;
```

Đối chiếu cùng `order_id`, `payment_id`, số tiền và chủ đơn giữa các service. HTTP 200 hoặc một dòng `PAID` riêng lẻ chưa đủ để kết luận toàn bộ luồng đúng.

Báo cáo tách `mock` và `vnpay_sandbox`; cả hai đều là dữ liệu thử. Doanh thu ròng trong báo cáo bằng số tiền thu trừ khoản hoàn đã xác nhận theo thời điểm hoàn; chưa tính giá vốn, thuế hoặc chi phí giao hàng thực tế.
