# Kiểm chứng tính năng và triển khai

## Chuẩn bị VM ngày 28/11/2026

Đã kết nối SSH bằng host key được lưu và kiểm tra StrictHostKeyChecking. Lỗi mạng được xác định ở rule SSH cho phép IPv6 trong khi client dùng Public IPv4; lỗi OpenSSH tiếp theo được xử lý bằng cách tắt quyền kế thừa và chỉ giữ quyền đọc key cho chủ sở hữu trên đúng file `.pem` Windows. Key và backup metadata quyền nằm ngoài phần mã nguồn được commit.

Máy thực tế là Ubuntu 24.04.5 LTS x86_64, hệ điều hành nhận khoảng 7,6 GiB RAM, root filesystem 38 GiB. Đã cài Docker Engine **29.10.1**, Compose **v5.8.1**, bật Docker service, tạo user triển khai `ecommerce` và clone develop vào `/opt/ecommerce-microservices`. `.env` trên VM được sinh mới, quyền **0600**, owner `ecommerce`. Container `hello-world` đã chạy thành công và tự xóa sau test. User triển khai gọi `docker ps` được.

VM chưa chạy stack thương mại điện tử; chưa có domain được cấu hình hoặc SMTP/SMS thật. User vẫn cần tạo subdomain DuckDNS và điền các thông tin ngoài hệ thống theo [hướng dẫn thủ công](manual-cloud-setup.md). Dữ liệu demo và secrets trên máy Windows không được tự sao chép sang VM.

CI của commit `649d0ad` đã chạy trên GitHub: sáu job backend, frontend và Compose/PostgreSQL/monitoring/backup đều success. Job browser lỗi ở collection vì `gateway/tests/test_gateway.py` import `unused_port` từ module tên `conftest`, trong khi lệnh chung đã nạp conftest của Order. Đã tái hiện lỗi bằng lệnh collect chung; workflow được sửa để chạy Gateway và HTTP trong hai tiến trình độc lập, phù hợp cách chạy riêng các service của project. Sau sửa đã chạy riêng **59 test Gateway** và **20 test HTTP**, tất cả passed; actionlint exit 0. Theo dõi lượt CI sau sửa tại [GitHub Actions](https://github.com/masterdykun-code/ecommerce-microservices/actions).


### Kiểm tra Nginx CI trên Linux và kết nối nhà cung cấp

Lượt CI sau khi tách collection đã chạy đến Nginx và phát hiện bản tự biên dịch thiếu `ngx_http_sub_module`, trong khi gateway dùng `sub_filter` để sửa URL OpenAPI. Installer đã bổ sung `--with-http_sub_module` và kiểm cấu hình Nginx ngay sau build. Đã chạy lại bằng user không đặc quyền trong container Linux sạch: **59 Gateway passed**, **20 HTTP passed**; Nginx module smoke config passed. Xem [module Nginx](https://nginx.org/en/docs/http/ngx_http_sub_module.html).

Hostname DuckDNS đã được kiểm tra trỏ đúng Public IPv4 của VM, DOMAIN và email ACME đã ghi trong `.env` riêng. Người dùng chọn email/SMS thật. Đã chuẩn bị Gmail SMTP STARTTLS và Twilio mode trên VM. Kết nối STARTTLS tới Gmail thành công; HTTPS Twilio trả 401 khi chưa gửi credentials, xác nhận đường mạng/TLS tới API nhưng chưa xác minh tài khoản hoặc giao nhận SMS. Không có email/SMS nào được gửi trong các kiểm tra kết nối này.

Để hoàn tất triển khai công khai còn cần Google App Password cho SMTP, Account SID/Auth Token/Verify Service SID của Twilio, và Authorized JavaScript origin cho hostname thật. Các vị trí/cách nhập được mô tả ở mục 3.1–3.3 trong [hướng dẫn thủ công](manual-cloud-setup.md). `.env` cloud nằm trên VM, tách với `.env` trên Windows.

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
