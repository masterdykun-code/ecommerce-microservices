# Rà soát project

Cập nhật ngày 29/11/2026. Phạm vi: mã nguồn đang làm trên nhánh `duy`, Docker local và các kiểm thử của project.

## Chức năng hiện có

| Nhóm | Trạng thái |
|---|---|
| Tài khoản | Email/Google, xác thực email, quên mật khẩu, hồ sơ và đổi số qua email |
| Sản phẩm | SKU, ảnh, tìm kiếm, bộ lọc, tồn kho, ngừng/mở bán |
| Mua hàng | Giỏ, giá từ server, mã giảm giá, phí ship, giữ hàng, chống yêu cầu lặp |
| Thanh toán | VNPAY Sandbox, IPN có chữ ký, giữ chờ khi chưa rõ kết quả |
| Đơn hàng | Theo dõi thanh toán/giao hàng, mã vận đơn, đặt lại đơn thất bại |
| Đổi trả | Khách yêu cầu, admin duyệt/nhận hàng, ghi nhận hoàn thủ công, nhập kho một lần |
| Đánh giá | Sau giao hàng, sửa/xóa của mình, phản hồi và quản trị |
| Vận hành | Báo cáo, CSV, audit, email, health/metrics, backup/restore, script release và CI |

Không phát hiện thiếu luồng chính trong phạm vi đồ án. Sandbox, hoàn tiền thủ công, cập nhật giao hàng thủ công và đổi số qua email là lựa chọn hiện tại, không phải phần bị bỏ dở.

## Những lỗi vừa sửa

- Công cụ đối chiếu dữ liệu chưa cộng phí ship, yêu cầu mọi đơn paid phải còn kho COMMITTED và giỏ APPLIED. Đã tính thêm hàng RETURNED có yêu cầu hợp lệ, khoản hoàn thủ công và giỏ đang chờ cập nhật; bổ sung kiểm thử dữ liệu đúng/sai.
- Hộp thoại đổi trả giữ dữ liệu cũ khi admin khác đã xử lý. Sau phản hồi 409, hộp thoại được làm mới, bỏ xác nhận cũ và không tiếp tục gửi thao tác trên trạng thái lỗi thời.
- Hướng dẫn trên web vẫn nói trả tiền xong được đánh giá; đã đổi thành nhận hàng xong mới đánh giá.

## Source đã dọn

- 53 file trong `frontend/src` và 69 module ứng dụng trong 6 service đều có đường sử dụng qua ứng dụng, worker hoặc CLI. Giữ cấu trúc theo service.
- Xóa script xem trước cũ `frontend/scripts/inspect.mjs` và báo cáo lỗi thời `frontend/TESTING.md`; browser test và tài liệu kiểm chứng hiện hành thay thế.
- Gom 4 hướng dẫn cũ về tài khoản/giỏ/mua hàng/admin vào [tài khoản và giỏ](account-and-cart.md) và [nghiệp vụ mua hàng](commerce-operations.md). Đã xóa các file trùng và sửa liên kết.
- Bỏ component `TextLink` không có nơi gọi, import thừa và 39 selector CSS của giao diện cũ. Giữ các class sinh động theo trạng thái.
- Rút tài liệu kiểm chứng về kết quả hiện tại. Thêm quy tắc bỏ qua cấu hình editor/cache để không đẩy file cá nhân lên Git.

Bản sao trước khi xóa ở `.tools/source-cleanup-backup`, không đưa lên Git. Migration, test, dữ liệu, `.env`, backup, ảnh đang dùng và công cụ triển khai được giữ. Bảng lịch sử provider/đối soát cũ không phải dữ liệu thừa để tự xóa.

## Việc nên làm tiếp

| Ưu tiên | Việc | Vị trí / cách xác minh |
|---|---|---|
| Trước báo cáo | Phát hành bản hiện tại lên VM, kiểm tra HTTPS, Google origin, liên kết email và IPN bằng URL công khai | `docs/manual-cloud-setup.md`, `docs/cloud-deployment.md`; dùng bản code/image đã kiểm thử, không chép `.env` lên Git |
| Trước báo cáo | Xác minh lịch backup và một bản sao nằm ngoài VM, tải về phục hồi thử | `deploy/systemd/commerce-backup.*`, `scripts/backup-offsite.py`; cần bucket/quyền truy cập và đường dẫn đúng trên VM |
| Khi có nhiều sản phẩm | Chuyển bộ lọc/sắp xếp/phân trang danh mục sang API; hiện React tải đủ catalog để lọc | `frontend/src/lib/api.js`, `frontend/src/pages/Products.jsx`, Product router; thử với dữ liệu lớn trước khi đổi |
| Nếu mở rộng vận hành | Trang quản lý tài khoản khách, khóa/mở và thu hồi phiên có audit | Auth Service và admin frontend; hiện chỉ có CLI tạo admin, chưa có màn hình quản lý khách |

Với báo cáo môn học, ưu tiên bằng chứng triển khai, kiểm thử lỗi, giám sát và phục hồi dữ liệu.

[Kết quả kiểm chứng](implementation-verification.md) · [Cấu trúc dữ liệu](database.md) · [Cấu hình thủ công](manual-cloud-setup.md)
