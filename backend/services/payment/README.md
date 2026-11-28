# Payment Service

Lưu phiên thanh toán, giao dịch thu tiền và giao dịch hoàn trong `payment_db`. Bản demo hỗ trợ `mock` khi phát triển và `vnpay_sandbox`. Sandbox không thu tiền thật.

## Luồng xử lý

Order tạo phiên theo mã đơn và chuyển khách sang VNPAY. IPN/return có chữ ký được kiểm tra với thông tin đã lưu: đơn, số tiền, mã phiên, kết quả và mã giao dịch. Order đọc kết quả qua API nội bộ; trang return trên trình duyệt không tự gán đơn thành công.

Các route công khai: `/payments/config`, `/payments/vnpay/ipn`, các route phiên VNPAY và `/payments/admin/sessions` cho admin. `/health` kiểm tra dịch vụ/database. Xem danh sách đầy đủ trong OpenAPI khi chạy môi trường phát triển.

Giao dịch trùng được xử lý theo khóa ổn định. Thiếu chữ ký, sai tiền, khác chủ đơn hoặc provider chưa xác nhận không được chuyển thành thành công. QueryDr tự động phục hồi phiên quá hạn vẫn hoạt động; nút đối soát thủ công đã bỏ.

## Hoàn tiền

`POST /internal/payments/refunds` chỉ nhận từ service có token nội bộ. Hoàn toàn bộ, tối đa một giao dịch hoàn cho mỗi payment. API lưu yêu cầu trước khi gọi provider; retry đọc lại cùng yêu cầu, không tự gửi tiền lần nữa.

Phản hồi được kiểm tra chữ ký riêng cho Refund và đầy đủ thông tin giao dịch. Chưa rõ kết quả giữ `PENDING`. Giao dịch thu ban đầu luôn giữ nguyên. Kiểm tra hoàn chờ qua API đọc; nếu không có mã hoàn từ provider, cần tra cứu merchant/hỗ trợ, không bấm tạo hoàn khác.

## Cấu hình VNPAY thủ công

Trong `.env` gốc:

```dotenv
PAYMENT_PROVIDER=vnpay_sandbox
VNPAY_TMN_CODE=MA_MERCHANT_DUOC_CAP
VNPAY_HASH_SECRET=KHOA_KY_DUOC_CAP
VNPAY_RETURN_URL=http://localhost:8080/thanh-toan/ket-qua
```

Đăng ký IPN merchant là URL HTTPS công khai kết thúc `/payments/vnpay/ipn`. Thử local có thể dùng ngrok trỏ cổng 8080; triển khai VM dùng domain thực tế. Không đưa khóa ký vào React/Git/chat. Địa chỉ return và IPN phải đúng môi trường đang chạy.

`VNPAY_QUERY_IP_ADDR` chỉ điền IP máy chủ nếu merchant yêu cầu. Không dùng IP của trình duyệt để đại diện máy chủ gọi API. Sau khi sửa `.env`, tạo lại Payment, Order và worker bằng Compose.

Merchant cần hỗ trợ API Refund. **Chưa xác minh hoàn tiền với merchant thật/Sandbox hiện tại**; kiểm thử tự động dùng provider giả. QueryDr của merchant từng trả lỗi 99; HTTP 200 kèm lỗi này không xác nhận giao dịch. Xem [việc cần làm thủ công](../../../docs/manual-cloud-setup.md).

Tham số và chữ ký tham chiếu [tài liệu chính thức VNPAY](https://sandbox.vnpayment.vn/apis/docs/truy-van-hoan-tien/querydr%26refund.html). Kiểm thử: `python -m pytest backend/services/payment/tests -q` từ thư mục gốc.
