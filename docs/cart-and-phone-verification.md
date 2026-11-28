# Giỏ hàng, tồn kho và xác nhận điện thoại

## Kiểm tra bằng giao diện local

1. Mở http://localhost:8080, đăng nhập, vào **Hồ sơ cá nhân** hoặc mở giỏ hàng.
2. Nhập số điện thoại (09… hoặc +84…), chọn **Gửi mã SMS**, sau đó **Xem tin nhắn SMS thử nghiệm**. Nhập mã 6 số và chọn **Xác nhận số điện thoại**.
3. Chế độ hiện tại là **thử nghiệm local**. Không có SMS gửi tới điện thoại thật. Hộp tin nhắn chỉ đọc được khi đăng nhập đúng tài khoản và chỉ bật trong môi trường development.
4. Mua 2 sản phẩm: lúc tạo đơn, số lượng có thể bán trong Catalog giảm 2 để giữ hàng; giỏ vẫn giữ 2 trong khi chờ thanh toán. Thanh toán thành công: đơn PAID, payment SUCCEEDED, reservation COMMITTED, giỏ trừ 2. Kho không bị trừ thêm lần nữa lúc trả kết quả thanh toán.
5. Thanh toán thất bại: PAYMENT_FAILED/FAILED, reservation RELEASED, kho được hoàn, giỏ còn nguyên. Gửi lại cùng yêu cầu không tạo giao dịch hoặc trừ thêm kho/giỏ.
6. Admin mở `/quan-ly?tab=orders`: tìm mã ngắn như `#9A9461C2`, tên hoặc số người nhận; kết hợp bộ lọc thanh toán/giao hàng. Trên điện thoại, bảng cuộn ngang trong vùng bảng; trang không tràn ngang.

Một tài khoản chỉ có một số điện thoại đã xác nhận hiện hành, và mỗi số chỉ được dùng cho một tài khoản. Số được chuẩn hóa trước khi kiểm tra (09… và +84… là cùng một số); Auth có unique index `uq_users_phone` trên PostgreSQL và chặn trùng khi yêu cầu mã lẫn lúc xác nhận. Số đã có người dùng trả HTTP 409; kể cả hai tài khoản cùng xác nhận cũng chỉ một tài khoản thành công. Số còn trống chỉ được gắn vào tài khoản sau khi đúng OTP. Đổi số phải nhập mã mới; số cũ vẫn được giữ đến khi xác nhận thành công. Hồ sơ không cho PATCH số khác để bỏ qua OTP. Xóa số sẽ xóa dấu xác nhận. Đơn cũ giữ nguyên số nhận hàng trong snapshot.

## API và dữ liệu

| API | Điều kiện và kết quả |
|---|---|
| POST `/auth/phone/request-code` | Bearer token còn hiệu lực; body phone; 202 trả challenge_id, phone chuẩn hóa, thời hạn và delivery_mode; không trả mã |
| GET `/auth/phone/test-message` | Bearer của chính chủ; chỉ local/development; no-store; trả mã để thử nghiệm |
| POST `/auth/phone/verify` | phone + challenge_id + code; đúng mã mới lưu phone, phone_verified_at, method; replay 400 |
| GET `/internal/auth/phone-eligibility` | Chỉ token nội bộ; Order xác nhận số nhận hàng thuộc tài khoản hiện tại |
| POST `/internal/carts/{customer_id}/complete-checkout` | Chỉ token nội bộ; Order gửi order_id và snapshot số lượng giỏ sau PAID/SUCCEEDED; Cart ghi biên nhận và trừ giỏ trong cùng transaction |

Mã có hiệu lực 10 phút, tối đa 5 lần nhập sai, gửi lại sau 60 giây, tối đa 6 lần/giờ/tài khoản. Mã kiểm tra bằng HMAC. `test_code` rõ chỉ tồn tại trong hộp thư thử nghiệm local, được xóa khi xác nhận hoặc khóa mã; Twilio không lưu mã rõ. Các endpoint nội bộ không đi qua gateway public. Chặn mới ở checkout với REQUIRE_VERIFIED_PHONE=true; đơn đã tạo trước đó vẫn có thể thanh toán.

Cart giữ generation UUID cho mỗi lần thêm dòng và hai bộ đếm tổng thêm/tổng bớt. Checkout lưu generation + mốc tổng thêm. Nhờ đó thanh toán chỉ trừ các đơn vị còn thuộc snapshot, không ăn vào sản phẩm thêm sau đó hoặc đã xóa rồi thêm lại. `cart_completions.order_id` duy nhất giúp retry/mất phản hồi không trừ hai lần. Giá/tổng tiền và số lượng đơn là snapshot bất biến; giỏ thay đổi sau checkout không thay đơn.

Order tách `cart_cleanup_status` khỏi trạng thái tài chính: PENDING, APPLIED, NOT_REQUIRED. Khi Cart gián đoạn sau thanh toán, đơn vẫn PAID; worker tự thử lại. Có thể gọi lại `/orders/{id}/pay` với **cùng outcome** để đồng bộ; payment_id vẫn giữ nguyên. Giao diện làm mới giỏ sau kết quả thành công, theo dõi cập nhật đang chờ và có nút thử lại.

Với đơn cũ chưa có generation/mốc đơn vị: worker chỉ trừ dòng giỏ được tạo và cập nhật trước thời điểm tạo đơn. Nếu đã sửa/thêm lại sau đó thì giữ nguyên để tránh xóa nhầm. APPLIED nghĩa là đã đối chiếu xong an toàn, không bảo đảm mọi dòng giỏ cũ đều bị xóa trong trường hợp thiếu snapshot.

## Cấu hình

Local `.env`:

```dotenv
APP_ENV=development
SMS_BACKEND=local
REQUIRE_VERIFIED_PHONE=true
```

Chạy `docker compose -f compose.yml -f compose.mail.yml up -d --build` để giữ Mailpit email local. Sau lần cập nhật này Auth chạy migration 0005_unique_user_phone, Cart 0002_paid_cart_cleanup, Order 0006_paid_cart_cleanup; không xóa volume. Backup trước migration bằng `python scripts/backups.py backup backups/before-phone-cart --maintenance`.

Adapter Twilio Verify đã chuẩn bị và kiểm thử bằng mock; chưa gửi SMS thật. Khi có tài khoản, điền TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_VERIFY_SERVICE_SID trực tiếp vào .env và đổi SMS_BACKEND=twilio. Tài liệu provider: [gửi xác nhận](https://www.twilio.com/docs/verify/api/verification), [kiểm tra kết quả](https://www.twilio.com/docs/verify/api/verification-check). HTTP 200 chỉ được chấp nhận nếu trạng thái approved và đúng số/verification ID. `compose.cloud.yml` bắt buộc APP_ENV=production, vô hiệu hộp tin thử và không chấp nhận dấu xác nhận local; các số đã thử local phải xác nhận lại qua dịch vụ thật.

## Kiểm thử tự động

Chạy từng suite bằng tiến trình riêng để tránh trùng module `app` giữa microservices:

```powershell
.\.venv\Scripts\python.exe -m pytest backend/services/auth/tests -q --basetemp=.tools/test-auth-phone
.\.venv\Scripts\python.exe -m pytest backend/services/cart/tests -q --basetemp=.tools/test-cart-paid
.\.venv\Scripts\python.exe -m pytest backend/services/order/tests -q --basetemp=.tools/test-order-paid
npm.cmd --prefix frontend run build
.\.venv\Scripts\python.exe -m pytest frontend/tests/test_browser.py -q -s --basetemp=.tools/test-browser-phone
.\.venv\Scripts\python.exe backend/testsupport/check_postgres_cart_cleanup.py
.\.venv\Scripts\python.exe backend/testsupport/check_postgres_inventory.py
.\.venv\Scripts\python.exe backend/testsupport/check_postgres_identity.py
```

Browser chạy qua Nginx thật và 6 API dùng SQLite tạm, có OTP local. Các script PostgreSQL tạo database tên commerce_verify_<UUID>, đọc số lượng/biên nhận/khóa thực tế, rồi chỉ xóa database tạm của chúng. Không coi HTTP 200 là thành công nghiệp vụ.


## Kiểm tra số duy nhất và đổi số

1. Tài khoản A xác nhận một số; tài khoản B nhập cùng số ở dạng 0… hoặc +84… phải nhận 409, không được tạo mã và không đổi dữ liệu hồ sơ.
2. A nhập một số mới còn trống. Trước khi đúng mã hoặc nhập sai, số cũ vẫn còn nguyên. Đúng mã thì đổi số và giải phóng số cũ. PATCH hồ sơ không thể bỏ qua OTP.
3. PostgreSQL chống xác nhận đồng thời bằng unique index; xung đột được rollback và trả 409, không làm mất số cũ hoặc ghi audit xác nhận giả. NULL vẫn cho phép nhiều tài khoản chưa nhập số.
4. Dữ liệu cũ trùng số phải chọn chủ số trước migration; migration không tự chọn hoặc xóa dữ liệu. Trong lần sửa local này, theo lựa chọn của người dùng, số chung giữ cho tài khoản admin; hai tài khoản khách cần xác nhận số khác. Tài khoản/đơn hàng và snapshot nhận hàng cũ được giữ nguyên.
5. Kiểm chứng riêng trên PostgreSQL: `python backend/testsupport/check_postgres_phone_uniqueness.py`. Script dùng image Auth vừa build, tạo container/database UUID tạm rồi dọn đúng tài nguyên tạm; không sửa tài khoản đang dùng.
