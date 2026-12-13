# Payment Service

Lưu phiên thanh toán, giao dịch thu tiền và giao dịch hoàn trong `payment_db`. Bản demo hỗ trợ `mock` khi phát triển và `vnpay_sandbox`. Sandbox không thu tiền thật.

## Luồng xử lý

Order tạo phiên theo mã đơn và chuyển khách sang VNPAY. IPN/return có chữ ký được kiểm tra với thông tin đã lưu: đơn, số tiền, mã phiên, kết quả và mã giao dịch. Order đọc kết quả qua API nội bộ; trang return trên trình duyệt không tự gán đơn thành công.

Nginx chuyển `/payments/vnpay/ipn` tới container `payment-ipn`. API này dùng chung mã xác minh và `payment_db` với Payment Service. API trả mã đã nhận sau khi lưu kết quả. Khi `payment-service` chạy lại, `order-worker` đọc kết quả đã lưu qua Payment rồi cập nhật đơn và kho. Hệ thống vẫn dùng hai worker. Nếu cả API nhận IPN, gateway hoặc database không sẵn sàng, luồng vẫn phụ thuộc vào IPN gửi lại hoặc QueryDr.

Các route công khai: `/payments/config`, `/payments/vnpay/ipn`, các route phiên VNPAY và `/payments/admin/sessions` cho admin. `/health` kiểm tra dịch vụ/database. Xem danh sách đầy đủ trong OpenAPI khi chạy môi trường phát triển.

Giao dịch trùng được xử lý theo khóa ổn định. Thiếu chữ ký, sai tiền, khác chủ đơn hoặc provider chưa xác nhận không được chuyển thành thành công. QueryDr tự động phục hồi phiên quá hạn vẫn hoạt động; nút đối soát thủ công đã bỏ.

## Hoàn tiền

Luồng hiện tại do cửa hàng xử lý bên ngoài và admin ghi nhận tại Order Service. Không gửi lệnh Refund hoặc truy vấn kết quả hoàn tiền qua VNPAY. Thanh toán, IPN và QueryDr phục hồi **thanh toán** vẫn hoạt động như trước.

Bảng `refunds` và migration cũ giữ lịch sử các yêu cầu đã gửi. `GET /payments/admin/refunds` chỉ đọc dữ liệu này; cần quyền admin. Các route nội bộ tạo/truy vấn hoàn tiền đã gỡ. Khoản hoàn thủ công mới nằm trong `order_db.return_requests`, không sửa payment thu ban đầu.

## Cấu hình VNPAY thủ công

Trong `.env` gốc:

```dotenv
PAYMENT_PROVIDER=vnpay_sandbox
VNPAY_TMN_CODE=MA_MERCHANT_DUOC_CAP
VNPAY_HASH_SECRET=KHOA_KY_DUOC_CAP
VNPAY_RETURN_URL=http://localhost:8080/thanh-toan/ket-qua
```

Đăng ký IPN merchant là URL HTTPS công khai kết thúc `/payments/vnpay/ipn`. Khi thử ở local, dùng ngrok trỏ vào cổng 8080 với [cấu hình giới hạn đường dẫn VNPAY](../../../ngrok-vnpay.yml). Trên VM, dùng tên miền của bản triển khai. Không đưa khóa ký vào React/Git/chat. Địa chỉ return và IPN phải đúng môi trường đang chạy.

`VNPAY_QUERY_IP_ADDR` chỉ điền IP máy chủ nếu merchant yêu cầu. Không dùng IP của trình duyệt để đại diện máy chủ gọi API. Sau khi sửa `.env`, tạo lại `payment-service`, `payment-ipn`, Order và worker bằng Compose.

Không cần quyền Refund để dùng luồng ghi nhận hoàn thủ công hiện tại. QueryDr của merchant từng trả lỗi 99; HTTP 200 kèm lỗi này không xác nhận giao dịch.

Tham số và chữ ký tham chiếu [tài liệu chính thức VNPAY](https://sandbox.vnpayment.vn/apis/docs/truy-van-hoan-tien/querydr%26refund.html). Kiểm thử: `python -m pytest backend/services/payment/tests -q` từ thư mục gốc.


## Chuyển merchant Sandbox

Mỗi phiên mới lưu `merchant_code`. Migration `0004_session_merchants` gắn merchant cho các phiên cũ, giữ nguyên số tiền và kết quả. Khi nâng cấp bình thường, mã lấy từ `VNPAY_TMN_CODE`; nếu đã chuẩn bị chuyển cấu hình, `VNPAY_LEGACY_TMN_CODE` phải là merchant đã tạo các phiên đang có. Không có mã để backfill thì migration dừng.

Merchant đang dùng nằm ở `VNPAY_TMN_CODE` / `VNPAY_HASH_SECRET`. Giữ merchant trước đó trong `VNPAY_LEGACY_TMN_CODE` / `VNPAY_LEGACY_HASH_SECRET` khi vẫn còn phiên cần kiểm tra. Callback phải có chữ ký hợp lệ và mã merchant trùng với phiên; merchant mới không được xác nhận phiên cũ. QueryDr của phiên cũ cũng dùng bộ khóa cũ. Hiện hỗ trợ một merchant đang dùng và một merchant trước đó; chưa ghi đè profile trước đó nếu còn phiên chưa xử lý.

`VNPAY_PAYMENT_URL` lấy từ email cấp merchant, `VNPAY_QUERY_URL` theo cấu hình API của merchant. Các giá trị tương ứng của merchant cũ là `VNPAY_LEGACY_PAYMENT_URL` và `VNPAY_LEGACY_QUERY_URL`. Chỉ chấp nhận HTTPS, đúng đường dẫn và hai hostname Sandbox `sandbox.vnpayment.vn`, `sandbox.vnpaytest.vn`; không cho URL tùy ý nhận dữ liệu đã ký.

Trên VM hiện tại, điền khóa mới trong `.deploy/vnpay-next.env` bằng user `ecommerce`. File staging quyền 0600 không tự bật cấu hình. Quy trình: phát hành code mới với khóa hiện có → kiểm tra các phiên đã gắn đúng merchant → sao lưu `.env` riêng tư → chuyển bộ cũ sang các trường LEGACY, đặt bộ mới thành active → preflight → tạo lại `payment-service` và `payment-ipn` bằng đúng image digest đang phát hành → kiểm tra cấu hình và một giao dịch Sandbox mới. Không tự gán thành công/thất bại cho các phiên cũ.
