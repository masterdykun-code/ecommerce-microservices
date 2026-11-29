# Kiểm tra mua hàng, giao hàng và hoàn tiền

Thử dữ liệu giả bằng `python scripts/run-tests.py --browser`. Các test dùng database riêng, hộp thư thử và provider giả, không gửi SMTP hoặc VNPAY thật.

## Tự kiểm tra trên giao diện

1. Đăng nhập tài khoản khách, thêm hàng dưới 500.000đ: giỏ phải có phí 25.000đ. Đạt 500.000đ sau giảm giá: phí bằng 0. Kiểm tra lại tổng trong đơn sau khi đặt.
2. Thanh toán thành công: đơn `PAID`, thanh toán `SUCCEEDED`, tồn kho trừ đúng lượng, phần giỏ đã mua được bỏ. Thêm món mới trong lúc thanh toán thì món đó phải còn trong giỏ.
3. Thanh toán thất bại: đơn `PAYMENT_FAILED`, hàng đã giữ được trả lại, giỏ còn nguyên. Đặt lại tạo đơn mới với giá/tồn kho hiện tại; đơn cũ giữ nguyên.
4. Sản phẩm hết hàng/ngừng bán: không đặt mới được. Admin vẫn thấy SKU, dữ liệu và có thể mở bán lại.
5. Khi chưa giao hàng, khách chưa được viết đánh giá. Admin cập nhật lần lượt đóng gói → đã gửi → đã giao; sau đó khách mới viết được.
6. Với đơn đã trả tiền nhưng chưa gửi, khách yêu cầu hủy và ghi lý do. Admin duyệt → cửa hàng xử lý hoàn bên ngoài → nhập ghi chú, tích xác nhận → **Ghi nhận đã hoàn tiền**. Với trả hàng, phải giao thành công, còn trong 7 ngày và admin xác nhận đã nhận lại hàng trước khi hoàn.
7. Khi admin ghi nhận thành công: yêu cầu `REFUNDED`, hình thức `MANUAL`, có người xác nhận/thời điểm, kho nhập lại một lần. Đơn/payment thu ban đầu giữ `PAID`/`SUCCEEDED`. Báo cáo có khoản hoàn riêng.
8. Khi dịch vụ nhập kho không phản hồi: yêu cầu tiếp tục chờ, không được hiện đã hoàn. Thử lại không nhập kho lặp. Luồng hoàn hiện tại không gọi VNPAY hoặc Payment.

Thanh toán vẫn dùng VNPAY Sandbox. Hoàn tiền là xác nhận của cửa hàng, không phải kết quả chuyển tiền được cổng chứng thực. Yêu cầu VNPAY cũ đang chờ chỉ đổi khi admin chủ động ghi nhận; lịch sử provider được giữ nguyên.

## Đối chiếu tự động trên dữ liệu đang có

Tại thư mục gốc, khi Docker đang chạy:

```sh
python backend/testsupport/check_live_checkout_state.py
```

Lệnh chỉ đọc. Kiểm tra số tiền gồm ship, chủ đơn, trạng thái Payment, biên nhận kho và phần giỏ đã mua; chấp nhận hàng đã trả với yêu cầu hoàn hợp lệ. Giỏ đang chờ cập nhật được báo riêng. Nếu đang có người đặt/hoàn đơn, chờ thao tác kết thúc rồi chạy lại để tránh đọc lệch thời điểm giữa service.

## Đối chiếu database

Mở `psql` trong container database tương ứng, dùng user/database của file cấu hình; không cần publish cổng PostgreSQL. Các câu lệnh dưới đây chỉ đọc:

```sql
-- order_db: tổng đơn phải bằng tiền hàng - giảm giá + phí ship.
SELECT id, status, payment_status, total_amount, shipping_fee,
       cart_cleanup_status, fulfillment_status, payment_provider
FROM orders ORDER BY created_at DESC LIMIT 10;

SELECT id, order_id, kind, status, amount, stock_returned, refund_method, refund_confirmed_by, refunded_at, refund_id
FROM return_requests ORDER BY created_at DESC LIMIT 10;

SELECT status, count(*) FROM notification_outbox GROUP BY status;

-- payment_db: giao dịch thu và lịch sử yêu cầu hoàn qua cổng cũ.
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


## Các mục quản trị

Đăng nhập admin, mở `/quan-ly`. Các tab gồm Tổng quan, Sản phẩm, Đơn hàng, Đổi trả, Thanh toán, Mã giảm giá, Đánh giá và Nhật ký.

- **Sản phẩm:** SKU duy nhất; ngừng bán thay cho xóa lịch sử. Sửa tồn kho cần phiên bản đang xem để tránh ghi đè thay đổi mới.
- **Mã giảm giá:** phần trăm hoặc số tiền cố định; có điều kiện đơn tối thiểu, mức giảm tối đa, thời gian, tổng lượt và lượt theo khách. Mỗi đơn một mã. Mã/loại không đổi sau tạo; có thể tạm ngưng. Giữ lượt lúc checkout, dùng lượt khi trả tiền, trả lượt khi đơn thất bại/hủy đã xác nhận.
- **Đơn hàng:** thanh toán và giao hàng riêng. Sau khi trả tiền, cập nhật đóng gói → đã gửi → đã giao; lúc gửi cần đơn vị vận chuyển và mã vận đơn.
- **Đổi trả:** nhận lại hàng nếu cần rồi ghi nhận khoản hoàn đã xử lý bên ngoài. Cần xác nhận, ghi chú, người xử lý và thời điểm; không tự chuyển tiền.
- **Thanh toán:** chỉ xem dữ liệu đã ghi nhận và cảnh báo khi Order/Payment không khớp; không gán thành công bằng tay.
- **Đánh giá:** khách đã nhận hàng mới viết được; admin trả lời hoặc xóa nội dung không phù hợp. Sửa đánh giá sẽ gỡ phản hồi cũ để cửa hàng trả lời lại.
- **Tổng quan:** ngày/tuần/tháng/năm theo giờ Việt Nam; tách nguồn mock/VNPAY. Tổng thu gồm phí ship; khoản hoàn tính theo ngày ghi nhận. CSV dùng cùng bộ lọc.

Ví dụ giỏ 185.000đ, mã giảm 10% còn 166.500đ tiền hàng; cộng 25.000đ ship là **191.500đ**. Nhập giá trị này khi tự đối chiếu, không dùng số tiền chưa gồm ship của hướng dẫn cũ.
