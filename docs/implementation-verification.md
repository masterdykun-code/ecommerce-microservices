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

Đã kiểm chứng Docker local. Không coi kiểm thử provider giả là giao dịch tiền thật hoặc nghiệm thu VNPAY Live. Lần rà soát này chưa phát hành lên VM AWS, chưa xác minh timer/backup ngoài VM hoặc thư mới trong Gmail cá nhân.

Các việc cần làm tiếp nằm trong [rà soát project](project-review.md), cấu hình tại [hướng dẫn thủ công](manual-cloud-setup.md).
