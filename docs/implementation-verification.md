# Kết quả kiểm chứng

Cập nhật ngày 29/11/2026. Tài liệu này ghi trạng thái hiện hành; nhật ký phát triển cũ được lưu trong lịch sử Git. Bản gốc trước khi dọn nằm ở `.tools/source-cleanup-backup` trên máy local.

## Phạm vi đã kiểm tra

- 6 API, Nginx, worker xử lý đơn và worker email trên Docker local.
- Toàn bộ service, shared security, script vận hành, frontend và trình duyệt Edge.
- Đối chiếu Order/Payment/Catalog/Cart bằng dữ liệu đang có; kiểm tra tiền, phí ship, chủ đơn, hàng trả và biên nhận trừ giỏ.
- SMTP thử nghiệm, chữ tiếng Việt qua mã hóa/giải mã, bản xem trước desktop/mobile. Không gửi email thật hoặc lệnh VNPAY để chạy test.

## Kết quả chạy lại

| Phần | Kết quả |
|---|---|
| Shared security, 6 service, gateway và script | 583 passed, gồm 28 trường hợp HTTP giữa service |
| Frontend unit | 30 passed |
| Trình duyệt Edge | 39 trường hợp qua pytest wrapper: 1 passed, 1 skipped theo thiết kế cho biến thể direct |
| Build và định dạng | Vite build, Ruff và Prettier đạt |
| Liên kết tài liệu | Các đường dẫn và anchor trong tài liệu hiện hành hợp lệ |

Chạy bằng `python scripts/run-tests.py --browser`. Có cảnh báo deprecation hiện hữu từ TestClient/Alembic; không có test lỗi. Phần PostgreSQL cạnh tranh/migration đã được kiểm tra trong các lần nâng cấp trước; lần này chạy thêm đối chiếu dữ liệu thật bằng công cụ chỉ đọc, không tạo giao dịch mới.

## Dọn source

Xóa 6 file xem trước/tài liệu cũ, gom hướng dẫn, bỏ `TextLink` không dùng và 39 selector CSS cũ. Có bản sao trước xóa trong `.tools/source-cleanup-backup`. Không đổi schema hoặc dữ liệu mua hàng. Bản gateway/frontend đã được cập nhật Docker local sau khi kiểm thử.

Đã sửa công cụ kiểm tra phí ship/hàng trả và hộp thoại đổi trả khi gặp thay đổi từ admin khác. Chi tiết trong [rà soát project](project-review.md).

## Dữ liệu local

Lần đối chiếu mới nhất: 7 đơn đã thanh toán, 1 thất bại, 2 đã hủy, 1 khoản hoàn đã ghi nhận; giỏ đang chờ cập nhật bằng 0. Tiền hàng, giảm giá, phí ship, Payment, tồn kho và biên nhận Cart khớp. Công cụ chỉ đọc dữ liệu:

```sh
python backend/testsupport/check_live_checkout_state.py
python scripts/check-stack.py --monitoring
```

Nếu có người đang checkout/hoàn tiền, chờ xử lý xong rồi đối chiếu lại để tránh đọc lệch thời điểm giữa các database.

Migration hiện dùng: Auth `0007_expiry_indexes`, Product `0006_product_lifecycle`, Cart `0002_paid_cart_cleanup`, Order `0009_manual_refunds`, Payment `0003_refunds`, Review `0003_admin_audit`. Migration giữ số tiền và lịch sử cũ; không xóa để dọn thư mục.

Các lần nâng cấp trước đã backup và phục hồi thử 6 database tạm, kiểm tra ảnh và đối chiếu số dòng. Snapshot local gần nhất trước nâng cấp nghiệp vụ nằm tại `.tools/manual-refund-backup`. Lần dọn source này không migration hoặc thay đổi dữ liệu mua hàng.

## Quy tắc cần giữ

- Thanh toán VNPAY Sandbox cần chữ ký và dữ liệu hợp lệ. Thiếu IPN/kết quả truy vấn thì giữ chờ, không tự gán thành công.
- Hoàn tiền do cửa hàng xử lý bên ngoài, admin ghi nhận với người/thời điểm/ghi chú. Website không tự chuyển tiền. Lịch sử provider cũ được giữ riêng.
- Email cũ `HELD` không tự gửi. Lỗi email không đổi kết quả thanh toán.
- Số điện thoại duy nhất; lần đầu không cần mã, đổi số qua email, không xóa số đã lưu.
- Đánh giá mới chỉ sau giao hàng; giữ các đánh giá lịch sử.

## Giới hạn của kết quả

Đã kiểm chứng Docker local và triển khai AWS ở bản ghi dưới đây. Thử lỗi/thử tải dùng lab local riêng, provider giả và email tắt. Không coi kết quả lab là năng lực của VM AWS hoặc nghiệm thu VNPAY Live. Chưa tự đăng nhập Google, nhận mã email thật hoặc hoàn tất giao dịch Sandbox trên domain cloud bằng tài khoản người dùng.

Các việc cần làm tiếp nằm trong [rà soát project](project-review.md), cấu hình tại [hướng dẫn thủ công](manual-cloud-setup.md).


## Triển khai AWS và minh chứng ngày 29/11/2026

- Website: **https://mocdongian.duckdns.org**, IP `54.169.209.43`.
- SHA phát hành: `2736fec2de06191a08093ea2558a5ab411a4d4a0`. [CI develop thành công](https://github.com/masterdykun-code/ecommerce-microservices/actions/runs/46242741309), [publish 7 image thành công](https://github.com/masterdykun-code/ecommerce-microservices/actions/runs/46266568038). Chạy `release.py` qua SSH; chưa chạy workflow deploy GitHub.
- Release đã pull/chốt digest, sao lưu, restore thử, migrate đủ 6 DB và kiểm tra HTTPS/metrics. Nhãn revision của image ứng dụng khớp SHA.
- 20 container, 7 nhóm metrics nghiệp vụ cùng node-exporter/Prometheus đều UP; Grafana database OK. Cổng backend/DB/monitoring không truy cập được từ mạng ngoài; `/internal/*` và `/metrics` qua gateway trả 404.
- Chứng chỉ hợp lệ tới 27/02/2027; HTTP chuyển HTTPS bằng 308. SMTP TLS/auth thành công, không gửi thư để chạy test. Google config có Client ID, cookie Secure/HttpOnly.
- Trình duyệt Edge đã đăng nhập admin, đọc bảng 8 sản phẩm và chụp 4 ảnh storefront/admin. Mobile rộng 390px không tràn ngang, không có ảnh hỏng hay HTTP lỗi từ ứng dụng.

VM mới có 1 admin, 8 sản phẩm, 0 đơn và 0 email chờ tại thời điểm backup. Đối chiếu dữ liệu cloud chỉ đọc đã qua; chưa có giao dịch cloud để dùng làm bằng chứng mua hàng thật. Dữ liệu mua hàng local được giữ nguyên.

### Sao lưu

Timer backup 03:00 và cleanup 03:30 giờ Việt Nam đã bật; chạy thử cả hai service có `Result=success`, exit 0. Snapshot `backups/offsite-20261129T133243Z` chứa đúng 6 dump, ảnh và manifest; 6 DB tạm trên VM đã restore và đối chiếu số dòng thành công.

Bản tải về `backups/cloud-offsite-20261129T133243Z` trên Windows được phục hồi thử lần nữa vào 6 DB tạm: exit 0, khoảng **16,27 giây**, checksum ảnh hợp lệ. Đây là số đo với dữ liệu nhỏ, không phải RTO cam kết. Chưa có S3; timer hiện chỉ giữ backup trên VM, bản ngoài VM đã tải thủ công về máy cá nhân.

### Thử lỗi và chia tải local

Lab `commerce-lab-d05dec8c65bc` dùng volume, tài khoản giả và secrets riêng; email tắt, thanh toán mock. Cả 4 nhóm đều qua: Cart ngừng rồi phục hồi, thanh toán thất bại/gửi lặp/đảo trạng thái sai, hết kho trước checkout, Payment timeout và Order restart/retry. Đọc PostgreSQL trực tiếp xác nhận tiền, kho, payment và giỏ; không chỉ kiểm HTTP. Worker dọn giỏ sau phục hồi khoảng 2,90 giây; timeout đo được 4,14 giây. Lab đã tự dọn đúng container/volume của nó.

| Catalog | Request | Request/giây | p95 | HTTP lỗi | Kiểm tra nội dung |
|---|---:|---:|---:|---:|---:|
| 1 replica | 6.180 | 123,35 | 199,36 ms | 0% | 100% đạt |
| 2 replica | 8.531 | 170,33 | 121,98 ms | 0% | 100% đạt |

Tải 10 → 30 → 50 người dùng ảo, mỗi mức 15 giây, giảm tải 5 giây. Hai replica nhận 4.266 và 4.265 request, chứng minh có chia tải. Đây là một lần đo trên Docker local; chưa đại diện cho tải trên EC2 hoặc khả năng chịu mất VM.

Bộ minh chứng ở `results/cloud-report-20261129/` và `results/cloud-report-20261129.zip`: ảnh, kết quả lab, health/metrics, digest image, CI, manifest backup và log restore đã lọc. Không kèm `.env`, token, mật khẩu hay database dump. Các thư mục `results/` và `backups/` không đưa lên Git.

Những thao tác còn cần chủ tài khoản thực hiện nằm ở đầu [hướng dẫn cấu hình](manual-cloud-setup.md#trạng-thái-vm-ngày-29112026): Google origin, merchant IPN, giao dịch Sandbox và nhận thư mới.


## Kiểm thử chuyển merchant Sandbox

Bản bổ sung chuyển merchant đã chạy `scripts/run-tests.py --browser` thành công: **604 backend/gateway/script**, **30 frontend**, wrapper trình duyệt **1 passed / 1 skipped** cho 39 tình huống. Các ca mới kiểm tra merchant cũ/mới, chữ ký, chống xác nhận chéo và URL redirect giả mạo.

Image Payment mới được chạy trong container một lần để kiểm tra PostgreSQL riêng: backfill `merchant_code` của phiên cũ, 5 request tạo phiên đồng thời, callback lặp của cả hai merchant, từ chối dùng merchant mới xác nhận phiên cũ và chặn downgrade khi có lịch sử nhiều merchant. Database tạm được dọn; không sửa database local đang chạy. Migration mới của Payment là `0004_session_merchants`.

Các kiểm thử dùng bộ khóa giả. File merchant thật mới được chủ project điền riêng trên VM trong `.deploy/vnpay-next.env`, không thuộc Git. Kết quả giao dịch thật của merchant mới vẫn cần kiểm tra sau khi kích hoạt trên AWS.
