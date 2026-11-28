# Kiểm chứng tính năng và triển khai

## 28/11/2026 — Hoàn thiện nghiệp vụ, dọn mã nguồn và nâng cấp Docker local

Đây là kết quả mới nhất. Các mục phía dưới giữ lại lịch sử, có thể mô tả cấu hình hoặc số lượng container của các lần trước.

### Đã thay đổi

- SKU duy nhất, ngừng bán/mở bán lại; giữ sản phẩm và đơn cũ. Gỡ API trừ kho trực tiếp cũ.
- Phí ship 25.000đ, miễn từ 500.000đ sau giảm giá. Backend tính quote và lưu phí vào đơn; đơn cũ giữ phí 0, tổng cũ không đổi.
- Đặt lại đơn thanh toán thất bại thành đơn mới, kiểm tra lại giá/tồn kho.
- Đánh giá mới sau khi giao hàng; giữ đánh giá lịch sử.
- Khách yêu cầu hủy/trả; admin duyệt, xác nhận nhận lại hàng và hoàn toàn bộ. Payment lưu khoản hoàn riêng, giữ giao dịch thu gốc. Kết quả chưa rõ tiếp tục chờ, không gửi lệnh hoàn lặp.
- Báo cáo lọc mock/VNPAY, có phí ship, tiền hoàn và doanh thu ròng. Thời điểm hoàn quyết định kỳ ghi nhận khoản hoàn.
- Bỏ API đối soát thủ công, giữ IPN/QueryDr phục hồi tự động và dữ liệu lịch sử.
- Tách form sản phẩm, tính tổng giỏ và thao tác sau mua thành các file riêng; định dạng frontend/backend, bỏ 27 import thừa. Thêm kiểm tra định dạng vào CI.
- README gốc, backend, frontend và 6 service đã viết lại. Thêm sơ đồ dữ liệu và hướng dẫn tự kiểm tra; các chỗ cần cấu hình thủ công có vị trí/nội dung trong `manual-cloud-setup.md`.

### Kết quả kiểm thử

| Phần | Kết quả |
|---|---|
| Backend, shared security, gateway, scripts | 561 passed; gồm 28 kiểm thử HTTP giữa các service |
| Frontend unit | 30 passed |
| Trình duyệt Edge với 6 API thật và database tạm | 37 passed; wrapper có 1 skipped vì chỉ dùng biến thể gateway |
| PostgreSQL | 9 script qua kiểm tra migration, cạnh tranh tồn kho, mã giảm giá, giỏ, tài khoản, worker, VNPAY giả và email giả |
| Khóa hoàn tiền sau sửa lỗi | 8 lượt × 8 yêu cầu đồng thời, một ý định hoàn và một email kết quả mỗi lượt |
| Kiểm tra lại sau sửa khóa | 39 kiểm thử liên quan và 3 luồng browser passed |
| Kiểm tra mã/build | Ruff, Prettier, Vite build, Compose local/mail/cloud, Nginx config passed |

Lượt PostgreSQL bổ sung tìm ra deadlock giữa thao tác hoàn và khóa cha của email outbox. Đã sửa các nhánh tiếp tục giao dịch để luôn khóa Order trước ReturnRequest; kiểm tra đồng thời lặp lại không còn lỗi.

Có cảnh báo deprecation từ TestClient/Alembic trong bộ test; không có lỗi test còn mở. Các giao dịch hoàn, SMTP và VNPAY trong test đều giả lập; không gửi thư thật hoặc hoàn giao dịch có sẵn để chạy kiểm thử.

### Dữ liệu và Docker local

- Sao lưu tại `.tools/completion-backup-final`: 6 dump PostgreSQL, ảnh và manifest. Đã phục hồi thử vào 6 database tạm, đối chiếu số dòng/checksum ảnh.
- Đã áp dụng Auth `0007_expiry_indexes`, Product `0006_product_lifecycle`, Payment `0003_refunds`, Order `0008_commerce_operations`.
- Sau migration, toàn bộ dòng/cột cũ của 25 bảng (186 dòng trước dọn) khớp dấu kiểm tra trước nâng cấp. Sau các thao tác được phép, 22 bảng còn lại vẫn khớp; ba bảng thay đổi là phiên hết hạn, mã hết hạn và email được giữ lại.
- 10 thư trước `2026-11-28T15:18:35+00:00` chuyển `HELD`, không xóa và không gửi. Notification worker đã bật cho sự kiện mới. Lần kiểm tra cuối: 10 HELD, 0 SENT.
- Dọn 10 phiên đăng nhập và 1 mã email hết hạn sau dry-run, giữ thêm ít nhất 1 ngày. Không xóa tài khoản hoặc lịch sử mua hàng.
- Đối chiếu 10 đơn: số tiền, chủ đơn, Payment, biên nhận Cart và tồn kho đều khớp; không tồn âm hoặc trùng số điện thoại. Schema cả 6 database khớp model, 27 bảng nghiệp vụ.
- 18 container đang chạy; các container có healthcheck đều healthy. `check-stack --monitoring` và `preflight --monitoring` đạt.

### Còn cần làm bên ngoài

Chỉ cập nhật Docker local trong lần này; **VM AWS chưa nhận phiên bản mới**, lịch dọn Auth chưa cài trên VM. Hướng dẫn ở [cấu hình thủ công](manual-cloud-setup.md#các-cấu-hình-mới-cần-kiểm-tra), [lịch dọn phiên](manual-cloud-setup.md#dọn-phiên-đăng-nhập-trên-vm).

Chưa xác minh Refund với merchant VNPAY đang dùng. Merchant cần hỗ trợ Refund; QueryDr 99 vẫn cần kiểm tra với VNPAY. Không coi test provider giả là xác nhận hoàn tiền ngoài hệ thống. Cập nhật `STORE_PUBLIC_URL` theo URL thật trước khi gửi email cho khách ngoài máy local.


## 28/11/2026 — Bỏ đối soát thủ công khỏi admin theo yêu cầu

Tab Thanh toán giữ danh sách/lọc và xem dữ liệu, đổi nút Đối chiếu thành **Chi tiết**. Đã gỡ form lý do, POST đối soát, đếm ngược, lỗi/lịch sử truy vấn khỏi giao diện. Chi tiết/Tải trạng thái chỉ GET Payment và Order; không gọi VNPAY hoặc tự sửa trạng thái. Cảnh báo khi số tiền/trạng thái Payment và Order mâu thuẫn và nhật ký email được giữ.

Chỉ thay frontend và hướng dẫn. IPN, API vận hành có audit, QueryDr tự động của phiên hết hạn và worker xử lý đơn được giữ nguyên; không migration hay thay đổi dữ liệu PostgreSQL. Bỏ nút không sửa lỗi QueryDr bên ngoài: nếu thiếu IPN và truy vấn tự động không có kết quả xác thực, đơn có thể tiếp tục chờ, cần kiểm tra merchant VNPAY.

Kiểm thử trong lượt này: **21 Payment VNPAY + 12 Order VNPAY flow = 33 backend passed**, **29 frontend unit passed**, **5 Edge browser passed** (GET chỉ đọc/pending không thành paid, đơn đã paid không có form truy vấn, cảnh báo số tiền sai, retry email giả, quyền khách). Browser wrapper: 1 passed, 1 skipped theo thiết kế. Có cảnh báo TestClient deprecation; không có test lỗi. Vite build và Docker gateway build đạt; gateway local đã cập nhật. Không gửi email thật, không tạo thanh toán/truy vấn VNPAY trong lượt này; SMTP worker không được khởi động.

## 28/11/2026 — Điều tra tiếp giao dịch 15752466 và sửa bố cục thông báo

Đơn mới `07AC641B` có payment 15752466 SUCCEEDED/00, ledger cùng số tiền 690.000 VND, Order PAID, cleanup APPLIED. PostgreSQL xác nhận reservation COMMITTED cho 1 sản phẩm 1, tồn còn 9 và biên nhận Cart đã loại đúng 1 đơn vị. Không đổi tài chính/kho/giỏ trong lượt điều tra.

Hai truy vấn chỉ đọc có kiểm soát: giao dịch 15752425 đổi duy nhất IP sang IP công khai máy chủ; giao dịch 15752466 đổi duy nhất Request ID sang số. Cả hai vẫn nhận HTTP 200 với mã 99, không chữ ký, khoảng 0,17–0,22 giây. Chưa chứng minh nguyên nhân nằm ở IP, Request ID hay cấu hình merchant; cần phía VNPAY kiểm tra QueryDr. Không tiếp tục truy vấn lặp, không thử hoàn tiền hoặc tạo thanh toán.

Thông báo chi tiết trước đó vô tình dùng class flex dành cho nhãn trong bảng, khiến hai đoạn bị chia cột. Đã tách class riêng, xếp đoạn dọc, tăng khoảng cách/độ dễ đọc. Frontend build và Docker gateway build đạt; ca Edge có lỗi 99 trên đơn PAID đạt trên desktop và mobile, không tràn ngang. Gateway local đã cập nhật; SMTP worker không được khởi động. Không đổi logic thanh toán/backend trong lượt này.

Mẫu nội dung gửi hỗ trợ merchant đã thêm ở cuối [hướng dẫn thủ công](manual-cloud-setup.md#mẫu-nội-dung-gửi-hỗ-trợ-vnpay-cho-lỗi-querydr-99); chưa gửi thay người dùng.

## 28/11/2026 — Chẩn đoán QueryDr trả 99 và bảo toàn thanh toán

Đã đọc phản hồi thực tế của API Sandbox: HTTP 200, JSON chỉ có `vnp_ResponseCode=99`, `vnp_Message=Unexpected error`, không có chữ ký/kết quả giao dịch. Lần thử sau khi bổ sung mã giao dịch provider vẫn trả 99 (Payment trả 503 trong khoảng 0,30 giây). Chưa có bằng chứng xác định nguyên nhân nội bộ của merchant/Sandbox; không báo QueryDr đã hoạt động thành công.

Đã sửa: mã chẩn đoán cho phép sẵn (`QUERY_PROVIDER_99`, timeout, HTTP, chữ ký, định dạng…), thông báo admin phân biệt lỗi truy vấn với kết quả thanh toán cũ, hiển thị giờ truy vấn, cooldown 300 giây thống nhất với Retry-After/UI. Lỗi 94 dùng 429. Các phản hồi lỗi không chữ ký không thể làm thay đổi tài chính; kết quả thành công vẫn kiểm HMAC và binding. Order giữ đủ thời gian chờ cho QueryDr. Đã build và cập nhật riêng Payment, Order, order-worker và gateway local.

Kết quả kiểm thử trong lượt này:

| Nhóm | Kết quả thực tế |
|---|---|
| Payment toàn bộ | **63 passed**, 1 cảnh báo deprecation TestClient |
| Order đối soát + VNPAY flow | **20 passed**, 1 cảnh báo deprecation TestClient |
| Frontend unit | **29 passed** |
| Trình duyệt Edge | **5 passed**: pending HTTP 200, Retry-After, retry email giả, quyền admin, QueryDr 99 trên đơn PAID |
| Frontend build / Docker build | Thành công |
| Health qua gateway | 6/6 service `status=ok`, `database=ok` |

Browser wrapper ban đầu không truy cập được Windows Temp; chạy lại với `--basetemp` riêng trong `.tools` đã đạt 1 passed, 1 skipped (direct bị bỏ qua theo thiết kế). Kiểm thử không gửi email thật.

Đọc PostgreSQL trước/sau xác nhận đơn `5EC53705` vẫn PAID, payment 690.000 VND/mã 15752425 vẫn SUCCEEDED/00, số tiền và thời điểm xác nhận không đổi. Reservation COMMITTED cho 1 đơn vị sản phẩm 1, tồn khả dụng vẫn 10. Biên nhận Cart đã trừ đúng 1 sản phẩm 1, dòng sản phẩm 2 còn trong giỏ được giữ nguyên. So sánh đầy đủ dữ liệu tài chính/giỏ/kho trước-sau đều khớp. Chỉ cập nhật chẩn đoán/thời điểm truy vấn qua API; không sửa dữ liệu tài chính bằng tay.

SMTP notification-worker vẫn chưa chạy, không bị khởi động trong lần cập nhật này. Những số liệu và trạng thái cấu hình ở các mục phía dưới là các lần kiểm tra trước, không thay thế kết quả mới nhất ở đây.

## 28/11/2026 — Email giao dịch qua outbox và admin đối soát

Code và image đã hoàn thiện; Auth, Payment, Order, worker tài chính và gateway local đã cập nhật. SMTP worker đã build và kiểm thử riêng, **chưa khởi động gửi thư thật**: bước duyệt tự động từ chối lệnh bật worker vì có thể gửi dữ liệu đơn tới email khách và yêu cầu xác nhận rõ. Các kiểm thử chỉ dùng SMTP sink loopback hoặc sender giả, không gửi Gmail và không chủ động truy vấn VNPAY merchant thật.

Email được ghi cùng transaction trạng thái đơn, gồm đặt hàng, thanh toán thành công/thất bại, hủy/hết hạn, gửi hàng và giao hàng. Worker riêng dùng lease/token, SKIP LOCKED, retry/backoff tối đa 6 lượt, DEAD và Message-ID theo event. Recipient lấy qua Auth nội bộ, phải đủ điều kiện; không nhận email/nội dung tùy ý từ client. Lỗi SMTP không đổi trạng thái tiền/đơn. Không backfill lịch sử cho đơn cũ. Sau khi SMTP chấp nhận nhưng trước khi ghi SENT, crash vẫn có thể gây gửi lại; đây không phải cam kết gửi đúng một lần tuyệt đối.

Admin tại `/quan-ly?tab=payments` có danh sách, lọc, phân trang, so sánh Payment/Order, QueryDr có xác thực chữ ký, cooldown Retry-After, idempotency key và audit lý do/người thực hiện. HTTP 200 với operation=PENDING vẫn được hiển thị đang chờ. Không có thao tác tự gán PAID. Nhật ký email/đưa DEAD về PENDING có ở cả chi tiết Đơn hàng và Thanh toán; chỉ admin thao tác và phải ghi lý do.

| Kiểm tra | Kết quả thực tế |
|---|---|
| Auth pytest | **96 passed** |
| Order pytest, gồm HTTP trực tiếp và Nginx | **172 passed** |
| Payment pytest | **42 passed** |
| Scripts/preflight/release pytest | **27 passed** |
| Frontend unit | **28 passed** |
| Browser chọn lọc | **6 passed**: 4 ca đối soát/email/quyền/cooldown mới và 2 ca quản trị/giao hàng hồi quy |
| Email HTML | **18/18** kiểm tra layout: 6 mẫu × 320/390/768 px, không tràn ngang |
| SMTP tích hợp | Đặt → thanh toán → gửi → giao tạo 4 thư; worker chạy lại không gửi thêm trong cả HTTP trực tiếp và qua Nginx |
| PostgreSQL riêng | Giữ đơn legacy qua migration; 5 sender chỉ claim/gửi giả 1 lần; lease hết hạn được phục hồi; 5 admin request trùng chỉ query giả 1 lần và ghi 1 audit |
| Worker startup | Container riêng network=none, email disabled: heartbeat và SIGTERM shutdown đều qua |
| Stack local | Sáu health/data/private-route/request ID, bảy metrics job và Grafana đều qua |

Đã sao lưu pg_dump Order/Payment/Auth vào `.tools/notifications-backup-*` trước migration. `0007_notifications_reconcile` chỉ thêm outbox, bảng thao tác đối soát và note nullable cho audit. Sau nâng cấp giữ đủ **7 đơn, 7 payment và 6 tài khoản cũ**; DB `notification_check_<uuid>` đã dọn. Không có email đang chờ tại lần kiểm tra sau migration. Worker thật vẫn chưa chạy, nên stack thực tế có 17 container; khi bật thêm worker sẽ có 18 (không có Mailpit).

Đã sửa thụt lề sai của `compose.cloud.yml` từ bản cập nhật trước và kiểm tra Compose local/cloud parse thành công khi cung cấp DOMAIN/ACME_EMAIL mẫu. Đã tích hợp worker vào resources, release image/dừng writers, preflight và CI; chưa triển khai VM. CI/lab vẫn tắt email thật. Cảnh báo deprecation FastAPI/httpx và Alembic có sẵn không làm test thất bại.

Các vị trí/lệnh/tham số cần chỉnh và cách tự xác minh nằm ở [Order README](../backend/services/order/README.md#email-giao-dịch-và-hàng-đợi-bền-vững) và cuối [manual-cloud-setup](manual-cloud-setup.md). `.env` đã có queue flag và STORE_PUBLIC_URL; dùng lại SMTP đang hoạt động. Mẫu xem trước với dữ liệu giả ở `.tools/email-previews/order_*.html`, không đưa vào Git. Khi người vận hành đồng ý bật gửi thật, mới start notification-worker và xác minh bằng một đơn Sandbox mới cùng Inbox/Spam.

## 28/11/2026 — Tích hợp VNPAY Sandbox và thanh toán tự động

Đã cập nhật Docker local: Payment, Order, order-worker và gateway. Storefront dùng VNPAY Sandbox, không còn chọn kết quả thủ công trong luồng mặc định. Mock giữ riêng cho CI/lab development. Chưa phát hành VM và chưa có merchant/IPN công khai để thực hiện giao dịch qua cổng VNPAY bên ngoài.

Payment tạo phiên bền vững với giá từ đơn, URL ký HMAC-SHA512, thời gian GMT+7 và số tiền Decimal nhân 100. IPN xác thực chữ ký/merchant/số tiền/mã giao dịch, chống query ký trùng và giao dịch provider dùng cho hai đơn. Ledger terminal không bị ghi đè bởi kết quả mâu thuẫn. Return URL chỉ hiển thị trạng thái backend theo chủ đơn. Worker xử lý xác nhận hoặc trả kho, trừ giỏ theo snapshot; timeout không tự coi là thất bại. Hết hạn link dùng QueryDr có xác thực chữ ký để đối soát; kết quả chưa chắc chắn tiếp tục giữ trạng thái chờ. Thời điểm provider thanh toán được dùng cho báo cáo doanh thu khi có; dữ liệu thiếu thời gian được đánh dấu ước tính.

Kết quả thực tế:

| Kiểm tra | Kết quả |
|---|---|
| Payment pytest | **38 passed** |
| Order pytest, gồm HTTP trực tiếp và Nginx | **148 passed** |
| Gateway pytest | **61 passed** |
| Frontend unit | **25 passed** |
| Browser chọn lọc | **4 passed**: 2 luồng mock hồi quy và 2 luồng UI VNPAY |
| Preflight cloud | **6 passed** |
| Email MIME/SMTP sink hồi quy | **14 passed** |
| PostgreSQL riêng cho test | Migration giữ ledger cũ; 5 tạo phiên đồng thời → 1 phiên; 5 IPN đồng thời → 1 ledger mới |
| Stack sau cập nhật | Sáu health/data sản phẩm/private route/request ID, bảy metrics job và Grafana đều qua |

HTTP integration chạy sáu service thật và database SQLite riêng, giả lập provider bằng chữ ký test; đối chiếu Order/Payment/reservation/stock/cart trực tiếp. Worker tự chốt đơn dù không có browser return; thông báo lặp không trừ thêm kho/giỏ, hàng thêm sau checkout được giữ. PostgreSQL test tạo và xóa riêng DB `vnpay_check_<uuid>`, không gọi provider bên ngoài và không đổi dữ liệu live.

Trước migration đã lưu pg_dump riêng Payment/Order trong `.tools/vnpay-backup-*` (không vào Git). Migration `0002_vnpay_sessions` chỉ thêm bảng phiên. Sau cập nhật, **5 đơn và 5 payment cũ vẫn còn nguyên**, không có phiên test trong DB live; DB PostgreSQL tạm đã được xóa. UI desktop/mobile đã xem bằng Edge, không tràn ngang. Các warning deprecation FastAPI/httpx và cấu hình Alembic cũ không làm test thất bại.

`GET /payments/config` hiện trả `provider=vnpay_sandbox`, `configured=false`, `test_mode=true`: còn cần đăng ký merchant, điền `VNPAY_TMN_CODE`, `VNPAY_HASH_SECRET` trong `.env` và cấu hình public HTTPS IPN. Các vị trí/giá trị/lệnh Docker/thẻ test/SQL tự kiểm tra có tại [Payment Service](../backend/services/payment/README.md#cấu-hình-vnpay-thủ-công) và cuối [hướng dẫn cấu hình thủ công](manual-cloud-setup.md). Chỉ xác nhận giao dịch Sandbox bên ngoài sau khi nhận IPN hợp lệ và đối chiếu dữ liệu; kiểm thử nội bộ không thay thế bước này.

## 28/11/2026 — Gỡ Mailpit local và định dạng email Mộc

Người dùng xác nhận đã nhận được mã qua Gmail. Đã dừng và xóa riêng container `ecommerce-microservices-mailpit-1` sau khi đối chiếu nhãn project/service và xác nhận Auth dùng Gmail; container không có volume. Không xóa image hoặc dữ liệu ứng dụng. Cổng 8025 đã đóng. `compose.mail.yml` vẫn là tùy chọn kiểm thử không gửi thư thật và dùng trong CI; các lệnh khởi động thông thường đã bỏ overlay này.

Email mới có HTML cùng văn bản thuần, tên Mộc, mã 6 chữ số rõ ràng, thời hạn 10 phút, lưu ý dùng một lần và nội dung riêng cho xác thực email, đặt lại mật khẩu, đổi số điện thoại qua email. Không gửi SMS. Bố cục nằm tại `backend/services/auth/app/templates/email_code.html`; nội dung tại `app/email_templates.py` cùng service. SMTP không thay đổi, mật khẩu không được in hoặc đưa vào Git.

Kết quả thực tế:

- Toàn bộ Auth: **92 passed**, gồm 13 test mới cho MIME/UTF-8, số 0 đầu mã, ba mục đích, escape HTML, TLS/SSL, SMTP lỗi và mã không hợp lệ. Chỉ dùng SMTP giả trong test. Sau chỉnh CSS, chạy lại 13 test mới: đều qua.
- Kiểm tra bố cục ba mẫu ở độ rộng 320/390/768 px: **9/9 qua**, không tràn ngang. Preview dùng email/mã giả trong `.tools/email-previews/` (không đưa vào Git).
- Docker build và cập nhật riêng Auth local thành công; template có trong image. Gmail STARTTLS, đăng nhập và NOOP trả 250. Probe không gửi email thật.
- Stack local còn **17 container đang chạy**: 16 Docker healthcheck healthy; Alertmanager không khai báo Docker healthcheck, endpoint `/-/ready` trả `OK`. Sáu health API, dữ liệu sản phẩm, request ID, chặn route nội bộ, bảy metric job và Grafana đều qua `scripts/check-stack.py --monitoring`.

Tự xác minh: mở http://localhost:8080, yêu cầu mã mới khi hết thời gian chờ, xem Inbox/Spam, đối chiếu tiêu đề đúng thao tác và thử mã nhận được trong ứng dụng. Chỉ email mới dùng giao diện mới; email cũ giữ nguyên. Bản này đã cập nhật ở Docker local, chưa phát hành lên VM. Xem [hướng dẫn Auth](../backend/services/auth/README.md) để sửa nội dung và cập nhật container.

## 28/11/2026 — Bật Gmail SMTP cho local và kiểm tra Ubuntu

Người dùng đã điền SMTP riêng trên Windows và Ubuntu. Đã cập nhật riêng Auth local bằng `compose.yml`, `compose.resources.yml`, `compose.monitoring.yml`, bỏ override Mailpit. Gmail STARTTLS, xác thực và NOOP trả 250 đều thành công từ container Auth local và từ Ubuntu. Không có mật khẩu hoặc mã xác nhận được in vào log, không sao chép credential giữa hai môi trường. Kiểm tra không gửi email thật; cần người dùng yêu cầu mã và dùng mã nhận được để xác minh giao nhận đầy đủ.

Auth local trả delivery_mode=email; gateway/Auth healthy. Tài khoản trong ca hỗ trợ vẫn chưa xác thực, được giữ nguyên trạng thái; kiểm tra cuối không bị cooldown hoặc giới hạn giờ. Không đặt cờ verified bằng tay và không bỏ rate limit.

Bản sửa giao diện email có nhãn hộp thư thử nghiệm khi dùng Mailpit, liên kết mở hộp thư và đếm ngược gửi lại, giữ thời gian chờ khi đóng/mở. Server trả Retry-After theo thời gian còn lại; SMTP lỗi trả 503 và vô hiệu mã chưa gửi. Kiểm thử liên quan: 79 Auth, 20 frontend unit, 6 kịch bản browser email/reset/đổi số đều qua.

Ubuntu giữ `.env` riêng quyền 0600. SMTP trên VM đã đăng nhập thành công; checkout hiện vẫn ở `2eca72f745342a6e84052df35d216674375e6d05` và chưa có container ứng dụng chạy. Kết quả này xác nhận cấu hình SMTP trên VM, chưa phải phát hành website public. Khi chạy lại local với Gmail, dùng lệnh tại mục 3.1.1 của [hướng dẫn cấu hình](manual-cloud-setup.md); `compose.mail.yml` chuyển Auth về Mailpit.


## 28/11/2026 — Bỏ SMS, đổi số qua email

Đã thực hiện trong mã nguồn và Docker local. Số đầu tiên lưu trực tiếp; số đã lưu không thể xóa. Đổi số cần mã email của chính tài khoản; số cũ giữ nguyên nếu mã sai, hết hạn, SMTP lỗi hoặc số mới bị trùng. Giữ chuẩn hóa +84 và unique index. Đã xóa adapter/giao diện/cấu hình/ba API SMS; API và thao tác mới tại [hướng dẫn đổi số](cart-and-phone-verification.md).

Auth lên `0006_phone_change_email`; số hiện có, ID/email tài khoản, phiên và dữ liệu nghiệp vụ được giữ. Bảng mã SMS/dấu xác nhận SMS được thay bằng challenge email chỉ lưu HMAC. Đã backup 6 PostgreSQL và ảnh tại `backups/before-phone-email-20261128`, phục hồi thử vào DB tạm thành công; đối chiếu toàn bộ số bản ghi nghiệp vụ với backup và danh sách tài khoản/số trước–sau đều khớp. Gateway và 6 API healthy, worker healthy; ba đường dẫn SMS cũ trả 404.

Kết quả thực chạy:

| Bộ kiểm tra | Kết quả |
|---|---|
| Security / Auth / Product / Cart / Payment / Review | 25 / 74 / 33 / 17 / 17 / 40 passed |
| Order | 127 passed trong bộ đầy đủ; sau bổ sung 3 trường hợp HTTP 200 sai dữ liệu, chạy lại toàn bộ 13 test cart sync đều passed (130 trường hợp Order tổng cộng) |
| Gateway / scripts | 61 / 24 passed ở lần kiểm tra cuối |
| Frontend unit / build | 8 passed / build thành công |
| Playwright qua Nginx và 6 service | 22 passed; pytest wrapper 1 passed, 1 skipped do biến thể không dùng gateway |
| PostgreSQL riêng | Tranh chấp số lần đầu/đổi số, email code dùng đồng thời chỉ thành công một lần, giữ số cũ khi lỗi, hồ sơ và reset mật khẩu: passed; các DB tạm đã dọn |
| Backup và migration | Khôi phục 6 DB/ảnh, kiểm tra số bản ghi và giữ nguyên phone: passed |

Log local tại `.tools/phone-email-*.log` (không đưa Git). Cảnh báo deprecation Starlette/httpx và Alembic vẫn có, không làm test thất bại. Browser và kiểm tra SMTP trong E2E dùng mailbox tạm, chưa gửi email đổi số tới người thật. Local mở Mailpit ở http://localhost:8025 để đọc mã. `.env` local đã bỏ các khóa SMS; cấu hình SMTP/secret khác được giữ.

Bản cập nhật này chưa được phát hành lên VM. Trước khi dùng trên cloud, đưa mã đã kiểm thử lên develop rồi cập nhật checkout/image trên VM theo [hướng dẫn triển khai](manual-cloud-setup.md); giữ SMTP_PASSWORD đã nhập, không cần Twilio. Các ghi chép SMS và trạng thái cloud ở những lần trước bên dưới là lịch sử.


> Cập nhật 28/11/2026: đã thay xác minh SMS bằng đổi số qua email theo yêu cầu mới. Số đầu tiên lưu trực tiếp, số đã lưu không thể xóa; không còn cần Twilio. Các mục kiểm thử SMS ở các lần triển khai cũ bên dưới là lịch sử, không còn là yêu cầu hiện tại. Xem [hướng dẫn hiện hành](cart-and-phone-verification.md).


## Chuẩn bị VM ngày 28/11/2026

Đã kết nối SSH bằng host key được lưu và kiểm tra StrictHostKeyChecking. Lỗi mạng được xác định ở rule SSH cho phép IPv6 trong khi client dùng Public IPv4; lỗi OpenSSH tiếp theo được xử lý bằng cách tắt quyền kế thừa và chỉ giữ quyền đọc key cho chủ sở hữu trên đúng file `.pem` Windows. Key và backup metadata quyền nằm ngoài phần mã nguồn được commit.

Máy thực tế là Ubuntu 24.04.5 LTS x86_64, hệ điều hành nhận khoảng 7,6 GiB RAM, root filesystem 38 GiB. Đã cài Docker Engine **29.10.1**, Compose **v5.8.1**, bật Docker service, tạo user triển khai `ecommerce` và clone develop vào `/opt/ecommerce-microservices`. `.env` trên VM được sinh mới, quyền **0600**, owner `ecommerce`. Container `hello-world` đã chạy thành công và tự xóa sau test. User triển khai gọi `docker ps` được.

VM chưa chạy stack thương mại điện tử; chưa có domain được cấu hình hoặc SMTP/SMS thật. User vẫn cần tạo subdomain DuckDNS và điền các thông tin ngoài hệ thống theo [hướng dẫn thủ công](manual-cloud-setup.md). Dữ liệu demo và secrets trên máy Windows không được tự sao chép sang VM.

CI của commit `649d0ad` đã chạy trên GitHub: sáu job backend, frontend và Compose/PostgreSQL/monitoring/backup đều success. Job browser lỗi ở collection vì `gateway/tests/test_gateway.py` import `unused_port` từ module tên `conftest`, trong khi lệnh chung đã nạp conftest của Order. Đã tái hiện lỗi bằng lệnh collect chung; workflow được sửa để chạy Gateway và HTTP trong hai tiến trình độc lập, phù hợp cách chạy riêng các service của project. Sau sửa đã chạy riêng **59 test Gateway** và **20 test HTTP**, tất cả passed; actionlint exit 0. Theo dõi lượt CI sau sửa tại [GitHub Actions](https://github.com/masterdykun-code/ecommerce-microservices/actions).


### Kiểm tra Nginx CI trên Linux và kết nối nhà cung cấp

Lượt CI sau khi tách collection đã chạy đến Nginx và phát hiện bản tự biên dịch thiếu `ngx_http_sub_module`, trong khi gateway dùng `sub_filter` để sửa URL OpenAPI. Installer đã bổ sung `--with-http_sub_module` và kiểm cấu hình Nginx ngay sau build. Đã chạy lại bằng user không đặc quyền trong container Linux sạch: **59 Gateway passed**, **20 HTTP passed**; Nginx module smoke config passed. Xem [module Nginx](https://nginx.org/en/docs/http/ngx_http_sub_module.html).

Hostname DuckDNS đã được kiểm tra trỏ đúng Public IPv4 của VM, DOMAIN và email ACME đã ghi trong `.env` riêng. Người dùng chọn email/SMS thật. Đã chuẩn bị Gmail SMTP STARTTLS và Twilio mode trên VM. Kết nối STARTTLS tới Gmail thành công; HTTPS Twilio trả 401 khi chưa gửi credentials, xác nhận đường mạng/TLS tới API nhưng chưa xác minh tài khoản hoặc giao nhận SMS. Không có email/SMS nào được gửi trong các kiểm tra kết nối này.

SMTP trên VM đã được xác thực đăng nhập qua STARTTLS; chưa gửi thư thật từ ứng dụng. Để hoàn tất triển khai công khai còn cần Authorized JavaScript origin cho hostname thật và phát hành bản ứng dụng mới. Không cần cấu hình SMS. Các vị trí/cách nhập được mô tả ở mục 3.1–3.3 trong [hướng dẫn thủ công](manual-cloud-setup.md). `.env` cloud nằm trên VM, tách với `.env` trên Windows.

## Kết quả bổ sung ngày 27/11/2026

Các kiểm tra dưới đây chạy tại máy Windows với Docker Desktop Linux containers. Stack ứng dụng giữ volume hiện có; lab lỗi/tải có database/volume riêng. Kết quả local không thay cho số đo Linux Cloud VM.

| Nhóm kiểm thử | Kết quả thực tế |
|---|---|
| Shared security và telemetry/request ID | 25 passed |
| Auth, gồm OTP/unique phone/reset/session/migration | 73 passed |
| Product | 33 passed |
| Cart, gồm dọn đúng snapshot giỏ | 17 passed |
| Order unit/migration/worker | 107 passed |
| HTTP 6 service, trực tiếp và qua Nginx | 20 passed |
| Payment | 17 passed |
| Review | 40 passed |
| Nginx gateway | 56 test hiện có + 3 test trusted proxy mới đều passed |
| Script secrets/release/rollback/backup/lab boundaries | 21 passed |
| Frontend unit/build | 8 passed; Vite build thành công |
| Trình duyệt Playwright | 21 kịch bản passed qua wrapper; biến thể direct của wrapper skip theo thiết kế |
| Rule cảnh báo Prometheus | 8 tình huống passed bằng promtool |
| Workflow YAML | actionlint 1.7.7 exit 0 |
| Script Nginx cho Linux CI | Biên dịch nginx 1.30.0 trong python:3.13-slim thành công; có http_realip_module |
| Compose cloud/resources/monitoring/release | Render cấu hình thành công; API release không build lại hoặc tự chạy migration lúc startup |

Tổng backend/security/HTTP/gateway/script: **412 test passed**. Bộ test chính chạy bằng `scripts/run-tests.py --browser`; 3 test proxy mới và bộ script cuối chạy bổ sung sau khi hoàn thiện. Wrapper browser: 1 passed/1 skipped, không cộng wrapper thành một kịch bản giao diện thứ 22. Test worker bổ sung đã tái hiện lỗi batch trả 0 trước sửa và qua sau khi lọc các retry chưa tới hạn trước LIMIT; toàn bộ 107 test Order unit/migration được chạy lại. Có cảnh báo deprecation Starlette/Alembic, không có lỗi kiểm thử còn tồn đọng trong các lượt cuối.

Sáu bộ kiểm tra PostgreSQL đã chạy lại trong database tạm và đều qua:

- Worker: 100 đơn chưa tới hạn retry không chiếm hết batch; đơn mới đến hạn được xử lý và lưu đúng trong PostgreSQL tạm.
- Inventory: cạnh tranh giữ/nhả kho, form tồn kho cũ và audit persisted.
- Identity: hồ sơ lưu thật, reset grant chỉ dùng một lần khi cạnh tranh, hash mật khẩu đổi và phiên cũ bị thu hồi.
- Cart cleanup: hai request đồng thời chỉ dọn phần đã mua một lần, giữ phần thêm sau đó; overlapping snapshot và delete/re-add an toàn.
- Phone uniqueness: hai tài khoản claim cùng số chỉ một thành công; xác minh số mới atomically đổi số và giải phóng số cũ, OTP sai giữ số hiện tại.
- Promotions: giới hạn tổng/per-customer khi cạnh tranh; báo cáo ngày/tuần/tháng/năm đúng ranh giới UTC+7 và không tính payment chưa hoàn tất.

### Lỗi, timeout và khôi phục thực tế

Lab `commerce-lab-341f8101c064` có `report.json` passed. Nó kiểm tra Cart dừng, payment lặp, payment thất bại, đổi trạng thái trái phép, hết hàng và Payment bị pause không trả lời. Order giữ PAYMENT_PENDING sau timeout và sau restart tiến trình; retry hoàn tất đúng một payment. Đọc trực tiếp PostgreSQL xác nhận kho từ 20 còn 17 sau khi mua thành công tổng cộng 3 đơn vị sản phẩm, 2 biên nhận dọn giỏ, giỏ rỗng; payment thất bại được trả kho và không tạo biên nhận dọn giỏ.

Database lab có 2 PAID và 1 PAYMENT_FAILED; lần hết hàng bị từ chối trước khi tạo order.

Cart cleanup phục hồi sau khoảng 3,01 giây ở lượt đo này. Phép đo timeout Payment (gồm lời gọi và kiểm tra dữ liệu ngay sau đó) khoảng 4,18 giây. Không dùng các số local này làm cam kết phục hồi trên VM. Request ID của checkout đã được quan sát đồng thời tại Auth, Cart, Order và Product, lưu `request-correlation.json`.

Bản runner cuối đã chạy lại `--skip-load` ở lab `commerce-lab-01d50afed9b5`, exit 0: cả 4 nhóm lỗi/khôi phục qua, tự lưu 4 checkout correlation. PostgreSQL cuối có 2 PAID/1 PAYMENT_FAILED, kho 17 và 0, 2 cleanup receipt, giỏ rỗng.

### Thử tải và scale Catalog

k6 2.4.0, 10 → 30 → 50 VU, mỗi mức 10 giây rồi giảm tải 5 giây; 2 sản phẩm lab, endpoint `/products?limit=8`, Product giới hạn 1 CPU/384 MiB mỗi replica. Máy phát tải và ứng dụng cùng Docker Desktop, stack demo chính vẫn tồn tại. Chưa phải benchmark tải lớn hoặc môi trường cách ly hoàn toàn.

| Số replica | Tổng request | Request/giây | p95 | HTTP lỗi | Business checks | Request đến từng replica |
|---|---:|---:|---:|---:|---:|---|
| 1 | 4.429 | 126,54 | 204,16 ms | 0% | 100% | 4.429 |
| 2 | 6.125 | 174,51 | 131,35 ms | 0% | 100% | 3.063 / 3.062 |

Cả hai lượt đạt mục tiêu lỗi <1%, checks >99%, p95 <1 giây. Counter riêng từng replica chứng minh Nginx chia request qua DNS discovery. Đây là một lượt so sánh ngắn; không suy ra autoscaling hay tính sẵn sàng khi VM hỏng. Docker stats sau tải khoảng 72–76 MiB RAM/replica, không phải peak trong lúc tải.

Bằng chứng local bị Git bỏ qua nằm ở `results/commerce-lab-341f8101c064/`: report, PostgreSQL snapshot, request correlation, hai summary/log k6 và Docker stats. Xem [cách chạy lại](cloud-experiments.md).

### Monitoring và backup

Prometheus scrape UP đủ 7 commerce jobs (6 API + worker). Grafana đã provision dashboard 10 panel, datasource trả OK, mọi biểu thức PromQL truy vấn hợp lệ. Promtool kiểm config/rules và 8 tình huống, gồm target biến mất khỏi DNS, một replica chết nhưng replica còn lại khỏe, HTTP lỗi, backlog/database/worker lỗi. Các cổng monitoring bind localhost; `/metrics` và `/internal/...` bị gateway chặn. Alertmanager chưa có receiver ngoài hệ thống.

Backup trước thay đổi tại `backups/before-cloud-operations-20261126` đã restore thử đủ 6 database và verify ảnh. Wrapper offsite ở chế độ local đã chạy thành công, snapshot `backups/offsite-20261127T131414Z`: restore thử đủ 6 DB, khớp row counts/checksum và archive ảnh đọc được. Tổng tác vụ backup + verify khoảng 62,63 giây; chưa đo riêng downtime hoặc thời gian phục hồi toàn bộ ứng dụng. Không upload S3 vì chưa có bucket/credential.

Sau nâng cấp, dữ liệu demo thật có 4 đơn PAID khớp payment/reservation/tổng tiền và cleanup; 9 sản phẩm không âm, 1 đơn vị hiện còn trong giỏ. Đây là kiểm tra read-only; lab không sửa dữ liệu demo. Stack chính gồm 18 container chạy; Alertmanager không khai báo Docker healthcheck, 17 container còn lại có healthcheck.

### Phần cần người dùng bổ sung

[manual-cloud-setup.md](manual-cloud-setup.md) ghi vị trí và nội dung từng biến/secrets: VM/DNS, `.env`, Google origins, SMTP/Twilio, GitHub production Environment/SSH, webhook cảnh báo, S3/IAM và systemd timer. Chưa push/commit lượt này, chưa chạy GitHub CI/publish/deploy từ xa, chưa có VM/domain để xác minh chứng chỉ public, chưa gửi SMTP/SMS thật hoặc sao lưu S3 thật. Release/rollback được kiểm thử đường thành công/thất bại bằng mô phỏng orchestration và Compose; chưa tuyên bố đã release/rollback trên VM thật.

## Lịch sử các mốc kiểm chứng trước

Các số bên dưới được giữ làm lịch sử; kết quả hiện tại ở mục ngày 27/11/2026 phía trên.



## Kết quả đã chạy thực tế

| Nhóm kiểm thử | Kết quả |
|---|---|
| Auth, gồm Google claims giả lập, OTP, reset, phiên và migration tài khoản cũ | 31 passed |
| Product, gồm stale stock, upload, audit và migration | 33 passed |
| Cart | 10 passed |
| Order unit/migration, gồm hết hạn và giao hàng | 94 passed |
| Payment | 17 passed |
| Review | 40 passed |
| Shared security, gồm thu hồi phiên và Auth không phản hồi | 23 passed |
| Gateway với Nginx thật | 51 passed |
| Giao tiếp HTTP 6 service, trực tiếp và qua Nginx | 20 passed |
| Công cụ tạo/đổi bí mật, giữ .env và rollback | 2 passed |
| Frontend unit | 8 passed |
| Frontend build | Passed |
| Trình duyệt thật | 12 passed |

Tổng backend/gateway/HTTP/script: 321 test. Wrapper pytest của browser có một biến thể direct được skip có chủ đích vì cần gateway; 12 kịch bản Playwright đều đã chạy và qua. Các test này dùng dữ liệu riêng, không dùng tài khoản hay giỏ hàng của người dùng.

Sau khi tách GET cấu hình Google khỏi hạn mức gửi thông tin đăng nhập, đã chạy thêm 14 test Gateway liên quan Google/đường dẫn nội bộ/deep links: tất cả qua. Có cảnh báo deprecation từ Starlette/Alembic; chúng không làm test thất bại.

## PostgreSQL và SMTP

- Inventory: hai yêu cầu giữ kho cạnh tranh chỉ một thành công, form admin cũ trả 409, hai lần điều chỉnh cùng phiên bản chỉ một được lưu, hai yêu cầu hoàn cùng reservation chỉ hoàn một lần; kiểm tra cả tồn kho và audit trong database tạm.
- Identity: hai yêu cầu dùng cùng mã reset đồng thời chỉ một thành công; password hash thực tế đổi, mã bị tiêu thụ và phiên cũ mất hiệu lực.
- Promotions: khóa tổng lượt/per-customer khi cạnh tranh, trả lượt sau giải phóng xác nhận; báo cáo ngày/tuần/tháng/năm, ranh giới UTC+7 và loại thanh toán chưa hoàn tất.
- Live Compose: đăng ký/xác thực/reset qua Nginx → Auth → PostgreSQL → SMTP Mailpit; mật khẩu cũ bị từ chối, Cart từ chối JWT trước reset. Tài khoản/email smoke test được xóa đúng theo định danh ngẫu nhiên sau kiểm tra; không xóa dữ liệu người dùng.
- Google Client ID do người dùng cung cấp đã cấu hình trong `.env` bị Git bỏ qua. Nút GIS hiển thị trên `http://localhost:8080`, Client ID khớp, không có console error trong lần kiểm tra. Chưa chọn tài khoản/cấp quyền Google thật.

## Docker, dữ liệu và triển khai

Đã build đủ backend, worker và frontend/gateway. Đã chạy migration trên sáu PostgreSQL hiện có. Đã tạo snapshot trước nâng cấp tại `backups/before-identity-upgrade-20261116-ready`, thử restore đủ sáu database tạm và đối chiếu số dòng; checksum/archive ảnh cũng hợp lệ. Snapshot sau nâng cấp tại `backups/after-identity-upgrade-final` cũng đã restore thử đủ sáu database, đối chiếu số dòng và kiểm tra archive ảnh thành công. Lượt kiểm tra cuối xác nhận 15/15 container healthy, sáu health API/database hợp lệ và Nginx chặn API nội bộ. Thư mục backup và .env không được commit hay đưa vào Docker build context.

JWT/internal token và mật khẩu sáu database local đã được thay bằng giá trị ngẫu nhiên; role PostgreSQL được đổi tương ứng. `scripts/preflight.py` local qua. Cấu hình Caddy đã được `caddy validate` xác nhận hợp lệ trong container tạm. Dockerfile API dùng exec để Uvicorn nhận tín hiệu dừng trực tiếp khi bảo trì.

## Những bước cần tự xác minh

1. Chọn tài khoản Google trên trình duyệt, kiểm tra Authorized JavaScript origins và trường hợp liên kết email đã tồn tại. Authorized redirect URIs để trống với luồng GIS đang dùng.
2. Điền SMTP thật nếu muốn nhận thư trong Gmail/hộp thư cá nhân. Mailpit hiện chỉ nhận thư tại máy.
3. Điền domain, ACME email và thông tin VM, kiểm tra chứng chỉ/HTTPS, firewall và Google origins trên domain thật. Cấu hình hợp lệ không có nghĩa đã deploy Cloud thành công.
4. CI đã được thêm nhưng chưa có kết quả chạy trên GitHub của các thay đổi chưa push.

Hướng dẫn: [tài khoản và vận hành](identity-and-operations.md), [Linux VM và khôi phục](cloud-deployment.md). Thanh toán và giao hàng vẫn là mô phỏng theo phạm vi đồ án.


## Cập nhật hồ sơ và giao diện đơn hàng

- Thiết kế lại thẻ đơn: ảnh sản phẩm, khoảng đệm, địa chỉ riêng, tiến trình và vận đơn; kiểm tra desktop và màn hình 390px không tràn ngang.
- Trang `/tai-khoan` cập nhật họ tên, số điện thoại, ngày sinh và địa chỉ, lưu qua `PATCH /auth/me`. Đã xác minh reload vẫn đúng và giỏ hàng điền sẵn dữ liệu vừa lưu. Không sửa snapshot nhận hàng của đơn đã tạo.
- Quên mật khẩu: email chưa đăng ký trả 404 và không tạo/gửi mã; chỉ khi xác nhận mã hợp lệ mới hiện trường mật khẩu mới. Quyền reset dùng một lần, có hạn, gắn với đúng email. SMTP lỗi không chuyển bước.
- 48 test Auth qua, gồm quyền sở hữu hồ sơ, dữ liệu sai, cấm sửa email/role, phiên đã thu hồi, reset grant hết hạn/dùng lại/bị thay thế.
- 37 test Gateway liên quan qua; 8 test frontend qua; frontend build qua. Bộ trình duyệt có 14 kịch bản qua; wrapper direct được skip có chủ đích vì browser cần Gateway.
- PostgreSQL: hồ sơ được ghi/đọc lại đúng kiểu ngày sinh và số điện thoại chuẩn hóa; hai yêu cầu cùng quyền reset chỉ một thành công, mật khẩu/phiên cũ không còn hợp lệ. Database tạm đã được xóa sau kiểm thử.
- Auth DB đã được sao lưu riêng trong `.tools` trước migration thêm cột; các tài khoản và đơn hàng hiện hữu được giữ nguyên. Migration mới chỉ thêm cột nullable. Đã cập nhật Auth và Gateway đang chạy, giữ cấu hình Mailpit hiện hành; kiểm tra cuối 15/15 container healthy.


## Cập nhật giỏ sau thanh toán, admin đơn hàng và OTP điện thoại — 17/11/2026

- Admin orders: bộ lọc có kiểu dáng thống nhất, tìm mã đơn ngắn #XXXXXXXX, bảng trạng thái thanh toán/giao hàng, chi tiết tiền hàng và lịch sử; desktop và 390px không tràn trang. Nhãn trợ năng của bảng nằm trong containing block để không làm root tràn ngang.
- Checkout lưu generation/mốc số lượng giỏ; chỉ PAID/SUCCEEDED mới đồng bộ. Biên nhận Cart và thay đổi số lượng cùng transaction, nên replay hoặc mất phản hồi không trừ lặp. Không xóa sản phẩm thêm sau checkout; thất bại hoàn kho và giữ giỏ. Worker phục hồi riêng bước đồng bộ giỏ.
- Hồ sơ và giỏ có xác nhận điện thoại. Server xác thực phiên, chủ mã, số, challenge, thời hạn, giới hạn thử/gửi. Checkout hỏi Auth qua HTTP nội bộ, không tin cờ giao diện. Local inbox chỉ cho chính chủ, không gửi SMS thật; APP_ENV=production chặn local proof/inbox.

| Kiểm tra thực chạy | Kết quả |
|---|---|
| Auth, toàn bộ suite sau chỉnh sửa cuối | 64 passed |
| Cart, gồm migration bảo toàn dữ liệu cũ | 17 passed |
| Order toàn bộ suite, HTTP trực tiếp và qua Nginx | 123 passed; sau đó thêm một test worker mới, chạy file cleanup/phone 10 passed (có 9 ca đã nằm trong 123) |
| Gateway, toàn bộ suite | 56 passed |
| Frontend hàm tiện ích | 8 passed |
| Script cấu hình | 2 passed |
| Browser trên 6 API thật, Nginx, SQLite tạm | 16 kịch bản passed; wrapper direct skip có chủ đích vì browser cần Gateway |
| PostgreSQL Cart tạm | 2 yêu cầu đồng thời trừ đúng 2 đơn vị, 1 biên nhận, giữ 3 đơn vị thêm sau; replay/đơn cùng snapshot/xóa rồi thêm lại giữ đúng giỏ |
| PostgreSQL Catalog tạm | khóa giữ hàng, stale admin form, cập nhật cạnh tranh, release idempotent và audit qua |
| PostgreSQL Auth tạm | xác nhận phone local lưu đúng, hồ sơ đọc lại đúng, reset grant chỉ dùng một lần dưới cạnh tranh và thu hồi phiên cũ |
| PostgreSQL dữ liệu đang dùng, kiểm tra chỉ đọc | 2 PAID khớp Payment/SUCCEEDED, tiền và quantity khớp reservation/COMMITTED; Cart có biên nhận APPLIED, tổng 1 đơn vị đã dọn an toàn, hiện 0 đơn vị trong giỏ; 8 sản phẩm không có stock âm |
| Frontend build, build 8 image API/worker/gateway, preflight local, git diff --check | Thành công |

Các test PostgreSQL tạm đã tự xóa đúng database commerce_verify_<UUID>; dữ liệu kinh doanh không bị test này sửa. Worker chủ động đối chiếu các đơn PAID cũ theo yêu cầu sửa giỏ; chỉ trừ dòng giỏ cũ đủ điều kiện thời gian, không bịa metadata cho đơn cũ.

Đã backup 6 DB và ảnh tại `backups/before-cart-phone-20261117` trước migration. Auth lên `0004_phone_verification`, Cart `0002_paid_cart_cleanup`, Order `0006_paid_cart_cleanup`. Không xóa volume/tài khoản/đơn. Cảnh báo deprecation Starlette/httpx và Alembic path_separator vẫn còn; không làm test thất bại. Twilio adapter chỉ được kiểm thử giả lập, chưa gọi gửi SMS thật. Hướng dẫn: [giỏ hàng và OTP local](cart-and-phone-verification.md).


## Dropdown tìm tên, xem thêm 8 sản phẩm và header ghim — 17/11/2026

- Tách `ProductSearch` dùng catalog hiện có: dropdown ảnh/tên/giá, tìm theo tên ưu tiên đúng dấu rồi tìm không dấu khi cần. Hỗ trợ ↑/↓/Enter, Escape, bấm ra ngoài, xóa từ khóa và mở lại cùng từ khóa. Dropdown có vùng cuộn riêng và mở thêm 8 mỗi lần.
- Trang chủ hiển thị 8, mở thêm 8 cho đến hết. Giữ thứ tự và sản phẩm đã hiện; đổi danh mục/từ khóa/sắp xếp đặt lại 8. Chỉ hiện nút khi còn sản phẩm. Không thêm sản phẩm giả vào dữ liệu đang chạy để ép hiện nút.
- Header dùng sticky trên desktop/mobile, giữ logo/tìm kiếm/tài khoản/giỏ khi cuộn. Mobile dành đủ chiều cao cho 2 hàng, kiểm tra toàn bộ logo trong viewport; các anchor có khoảng chừa header.
- `npm test`: 8 passed; Vite build thành công; image Gateway build thành công; `git diff --check` qua.
- Browser: toàn bộ 19 kịch bản passed trên 6 API + Nginx dùng SQLite tạm. Sau chỉnh khoảng cách header mobile, chạy lại 7 kịch bản liên quan (gồm catalog/dropdown/sticky, menu mobile, admin doanh thu/đơn hàng, hồ sơ) đều passed; wrapper direct skip có chủ đích vì browser dùng Gateway.
- Test catalog giả lập 25 sản phẩm riêng trong browser context: 8→16→24→25, không lặp/mất hàng, ẩn nút ở cuối, lọc/sắp xếp/tìm kiếm đúng trên toàn bộ danh sách. Test viewport 390px và 1440px khi đã cuộn, không tràn ngang.
- Đây là phân trang hiển thị phía frontend; Store vẫn lấy API theo trang 100, phù hợp quy mô catalog đồ án hiện tại. Chưa thay backend hoặc schema/database trong bước này.

Kiểm tra trực tiếp sau cập nhật Docker: 15/15 container healthy, HTML/assets khớp bản build; catalog thực lúc kiểm tra có 9 sản phẩm, trang hiển thị 8 rồi mở thêm 1 và ẩn nút. Bấm gợi ý mở đúng ID/tiêu đề sản phẩm; trên mobile 390px đã cuộn vẫn thấy toàn bộ logo/header và gợi ý. Kiểm tra chỉ đọc, không sửa dữ liệu cửa hàng.


## Phân trang số cho danh sách sản phẩm — 17/11/2026

Đã bổ sung liên kết trang 1, 2, 3… với trước/sau, trang hiện tại và dấu … khi có nhiều trang. Mỗi trang tối đa 8 sản phẩm; link giữ bộ lọc, lưu tham số trang trong URL và đưa focus/màn hình về tiêu đề danh sách. Xem thêm vẫn mở tiếp 8 từ nhóm hiện tại; chọn số trang thu lại đúng nhóm 8. Đổi danh mục/từ khóa/sắp xếp đặt lại trang 1; trang sai được xử lý an toàn.

Kết quả thực chạy: 22 kịch bản browser passed, 8 test tiện ích frontend passed, Vite/Gateway image build và git diff --check qua. Browser kiểm tra chia nhóm đúng không lặp, trang cuối 1 sản phẩm, kết hợp Xem thêm, reload/Back/Forward, giữ/reset bộ lọc, URL không hợp lệ, danh sách 81 sản phẩm với dấu … và viewport 390px không tràn ngang. Wrapper direct skip có chủ đích vì browser dùng Nginx.

Đã cập nhật Gateway Docker local và kiểm tra trực tiếp chỉ đọc: catalog thực có 9 sản phẩm, trang 1 hiện 8, trang 2 hiện đúng sản phẩm còn lại và reload giữ số trang. Assets khớp build, 15/15 container healthy. Không thay backend/schema/database trong bước này. Chi tiết hành vi trong [frontend README](../frontend/README.md).


## Bỏ số trang; điện thoại duy nhất, có thể đổi — 17/11/2026

- Đã gỡ dãy trang số/trước/sau, giữ Xem thêm 8; URL trang cũ không làm mất nhóm sản phẩm đầu. Giữ tìm tên và header ghim.
- Auth chuẩn hóa số và kiểm tra chủ số trước gửi mã/lúc xác nhận, unique index PostgreSQL chống tranh chấp. Đổi số chỉ sau OTP mới đúng; sai mã/xung đột giữ nguyên số cũ, đúng mã giải phóng số cũ.
- Kết quả: Auth 73 passed, frontend tiện ích 8 passed, 21 kịch bản browser passed (wrapper direct skip có chủ đích vì cần Gateway). Build frontend/Auth/Gateway qua.
- PostgreSQL tạm qua: ép hai tài khoản vượt kiểm tra rảnh số đồng thời, unique index chỉ cho 1 thành công/1 lỗi 409; bên thua giữ số cũ và không có audit xác nhận giả. Mã sai giữ số cũ; đổi thành công giải phóng số để tài khoản khác xác nhận. Database/container kiểm thử tạm được dọn.
- Đã backup Auth tại `.tools/auth-before-unique-phone-20261117T023905.dump`, thử khôi phục vào database UUID tạm thành công với 3 tài khoản trước khi sửa dữ liệu đang dùng.
- Theo lựa chọn rõ ràng của người dùng: giữ số chung cho `admin@example.com`, bỏ số/dấu xác nhận và mã đang chờ ở đúng 2 tài khoản khách, ghi audit `PHONE_DUPLICATE_CLEARED`. Cả 3 tài khoản còn nguyên. Không ghi số thật/email cá nhân vào tài liệu này.
- Migration thực `0005_unique_user_phone` đã áp dụng, unique index tồn tại, không còn nhóm số trùng. Kiểm tra chỉ đọc 4 đơn PAID hiện có khớp Payment/tiền/số lượng/reservation; 9 sản phẩm stock không âm, giỏ vẫn giữ 1 đơn vị hiện có.
- Kiểm tra trực tiếp Docker/mobile: 9 sản phẩm mở từ 8 bằng Xem thêm; không còn nav trang số kể cả URL cũ.
