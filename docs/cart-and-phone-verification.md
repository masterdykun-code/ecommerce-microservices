# Giỏ hàng, tồn kho và đổi số điện thoại qua email

## Quy tắc tài khoản

- Số đầu tiên: nhập trong **Hồ sơ cá nhân** rồi **Lưu thay đổi**, không cần mã. Nếu tài khoản chưa có số, lần đặt hàng đầu tiên cũng lưu số nhận hàng trực tiếp trước khi tạo đơn.
- Số đã lưu không thể xóa. Để thay, nhập số mới, chọn **Gửi mã qua email**, nhập mã nhận tại email đăng nhập và chọn **Xác nhận đổi số**. Số cũ giữ nguyên đến khi đổi thành công.
- Mỗi số chỉ thuộc một tài khoản, kể cả tài khoản không hoạt động. Dạng 09… và +84… được chuẩn hóa về cùng số. Số trùng trả 409; PostgreSQL có unique index `uq_users_phone` chống tranh chấp đồng thời.
- Không còn gửi SMS, hộp SMS thử nghiệm hoặc xác minh quyền sở hữu số điện thoại. Email chỉ xác nhận quyền thay đổi thông tin của tài khoản.
- Đơn đã tạo giữ nguyên số nhận hàng trong snapshot; đổi hồ sơ không sửa đơn cũ.

## API và dữ liệu

| API | Điều kiện và kết quả |
|---|---|
| PATCH `/auth/me` | Bearer phiên còn hiệu lực; lưu số đầu tiên hoặc giữ nguyên số; đổi trực tiếp/xóa số đã có trả 409 |
| POST `/auth/phone/change/request-code` | Body `{phone}`; cần có số hiện tại, số mới còn trống; 202 trả challenge_id và thời hạn, không trả mã; email nhận luôn là email tài khoản |
| POST `/auth/phone/change/confirm` | Body `{phone, challenge_id, code}`; đúng mã email mới thay số; replay/sai/hết hạn trả 400, số đã bị người khác dùng trả 409 |
| GET `/internal/auth/phone-eligibility` | Chỉ token nội bộ; trả matches_account; Order kiểm tra số nhận hàng khớp số đã lưu và tài khoản hoạt động |
| POST `/internal/carts/{customer_id}/complete-checkout` | Chỉ token nội bộ; sau PAID/SUCCEEDED, trừ đúng snapshot giỏ và ghi biên nhận trong cùng transaction |

Các đường dẫn cũ `/auth/phone/request-code`, `/auth/phone/verify`, `/auth/phone/test-message` đã xóa và trả 404. Endpoint nội bộ không qua gateway công khai.

Mã email có hiệu lực 10 phút, tối đa 5 lần nhập sai, gửi lại sau 60 giây, tối đa 6 lần/giờ/tài khoản. Chỉ lưu HMAC, ràng buộc với người dùng, email, số cũ, số mới và challenge ID; không lưu/trả mã rõ trong API/database/log. SMTP lỗi trả 503 và vô hiệu mã vừa tạo; số cũ giữ nguyên. Gửi mã mới vô hiệu mã trước. Xác nhận và cập nhật số trong một transaction, chỉ một yêu cầu dùng mã thành công.

## Giỏ và tồn kho

Mua 2 sản phẩm: khi tạo đơn, Catalog giữ 2 và số có thể bán giảm 2; giỏ còn nguyên khi chờ thanh toán. Thành công: Order PAID, Payment SUCCEEDED, reservation COMMITTED, giỏ trừ 2. Kho không bị trừ lần hai. Thất bại: PAYMENT_FAILED/FAILED, reservation RELEASED, hoàn kho và giữ giỏ. Retry không tạo thêm giao dịch hoặc trừ kho/giỏ lần nữa.

Cart giữ generation UUID cho mỗi lần thêm dòng và hai bộ đếm tổng thêm/tổng bớt. Checkout lưu generation + mốc tổng thêm. Nhờ đó thanh toán chỉ trừ các đơn vị còn thuộc snapshot, không ăn vào sản phẩm thêm sau đó hoặc đã xóa rồi thêm lại. `cart_completions.order_id` duy nhất giúp retry/mất phản hồi không trừ hai lần. Giá/tổng tiền và số lượng đơn là snapshot bất biến; giỏ thay đổi sau checkout không thay đơn.

Order tách `cart_cleanup_status` khỏi trạng thái tài chính: PENDING, APPLIED, NOT_REQUIRED. Khi Cart gián đoạn sau thanh toán, đơn vẫn PAID; worker tự thử lại. Có thể gọi lại `/orders/{id}/pay` với **cùng outcome** để đồng bộ; payment_id vẫn giữ nguyên. Giao diện làm mới giỏ sau kết quả thành công, theo dõi cập nhật đang chờ và có nút thử lại.

Với đơn cũ chưa có generation/mốc đơn vị: worker chỉ trừ dòng giỏ được tạo và cập nhật trước thời điểm tạo đơn. Nếu đã sửa/thêm lại sau đó thì giữ nguyên để tránh xóa nhầm. APPLIED nghĩa là đã đối chiếu xong an toàn, không bảo đảm mọi dòng giỏ cũ đều bị xóa trong trường hợp thiếu snapshot.

## Cấu hình và cập nhật Docker

Giữ SMTP thật đang dùng trong `.env` ở cả local và cloud, với TLS. Mailpit chỉ dành cho kiểm thử tùy chọn qua `compose.mail.yml`. Không cần tài khoản hay biến cấu hình Twilio. Biến `REQUIRE_ACCOUNT_PHONE=true` (mặc định) buộc số nhận hàng khớp hồ sơ; thay cho `REQUIRE_VERIFIED_PHONE` cũ.

Trước migration, sao lưu rồi cập nhật:

```powershell
.\.venv\Scripts\python.exe scripts/backups.py backup backups/before-phone-email --maintenance
docker compose -f compose.yml -f compose.resources.yml -f compose.monitoring.yml up -d --build --wait
```

Dùng đúng các file Compose đang sử dụng; cloud không dùng `compose.mail.yml`. Auth migration `0006_phone_change_email` giữ tài khoản, phiên, số hiện tại và unique index; xóa mã SMS cũ/cột dấu xác nhận SMS rồi tạo bảng mã đổi số qua email. Không xóa volume hoặc reset dữ liệu. `.env` cũ có thể bỏ SMS_BACKEND, TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_VERIFY_SERVICE_SID, thay REQUIRE_VERIFIED_PHONE bằng REQUIRE_ACCOUNT_PHONE=true. Giữ nguyên SMTP_PASSWORD và các secret khác.

## Tự xác minh

1. Tài khoản chưa có số: lưu số đầu tiên, tải lại trang, số vẫn còn; không có nút gửi SMS và không cần mã email.
2. Xóa trắng số đã lưu: không lưu được. API gửi phone=null hoặc chuỗi rỗng trả 409, số cũ còn nguyên.
3. Nhập số mới: chưa xác nhận thì số cũ còn nguyên. Mở Inbox/Spam của email tài khoản, thử mã sai rồi mã đúng. Chỉ mã đúng thay số; tải lại trang để đối chiếu. Gửi lại mã đã dùng phải thất bại.
4. Tài khoản khác nhập cùng số (cả 09…/+84…) phải báo trùng; không đổi dữ liệu. Số cũ chỉ được dùng lại sau khi chủ tài khoản đổi thành công.
5. Đặt hàng, thanh toán thành công/thất bại và đối chiếu trạng thái đơn, reservation, kho, giỏ như phần trên. Lỗi Auth/SMTP không được làm đổi số hoặc tạo đơn mới sai điều kiện.

```powershell
.\.venv\Scripts\python.exe scripts/run-tests.py --browser
.\.venv\Scripts\python.exe backend/testsupport/check_postgres_phone_uniqueness.py
.\.venv\Scripts\python.exe backend/testsupport/check_postgres_identity.py
```

Browser chạy Nginx và sáu API với database tạm, mailbox SMTP tạm; không gửi email tới người thật. Script PostgreSQL dùng database UUID tạm, kiểm tra tranh chấp thêm/đổi số, dùng mã đúng đồng thời chỉ một lần, số cũ được giữ khi lỗi, rồi dọn đúng database tạm. Không lấy HTTP 200 làm bằng chứng duy nhất.
