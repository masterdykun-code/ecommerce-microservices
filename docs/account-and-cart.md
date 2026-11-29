# Tài khoản và giỏ hàng

## Tài khoản

Đăng ký bằng email rồi nhập mã xác thực; cũng có thể đăng nhập bằng Google. Quên mật khẩu chỉ gửi mã cho email đã đăng ký. Sau khi đổi mật khẩu, các phiên cũ bị thu hồi.

Trong **Tài khoản → Hồ sơ cá nhân**, khách sửa họ tên, ngày sinh, số điện thoại và địa chỉ mặc định. Đơn đã tạo giữ nguyên thông tin nhận hàng tại thời điểm đặt.

- Số điện thoại đầu tiên được lưu trực tiếp, không cần mã.
- Số đã có không thể xóa. Đổi số bằng mã gửi đến email của chính tài khoản; số cũ giữ nguyên tới khi xác nhận thành công.
- Số là duy nhất sau chuẩn hóa về +84. Nhập 09… và +84… của cùng một số vẫn được xem là trùng.
- Không có OTP SMS. Mã email xác nhận quyền thay đổi hồ sơ, không chứng minh quyền sở hữu số điện thoại.
- Mã email có hạn, giới hạn gửi lại và giới hạn nhập sai. SMTP lỗi không được báo gửi thành công.

Google cần khai báo đúng origin đang mở. Hướng dẫn SMTP và Google nằm trong [cấu hình thủ công](manual-cloud-setup.md). Danh sách API ở [Auth README](../backend/services/auth/README.md).

## Giỏ và tồn kho

Giỏ không giữ chỗ hàng. Khi đặt đơn, Order đọc lại giá và tồn kho từ Catalog, tính giảm giá/phí ship rồi mới giữ hàng.

| Kết quả | Kho | Giỏ |
|---|---|---|
| Đang thanh toán | Đang giữ hàng | Chưa trừ |
| Thanh toán thành công | Xác nhận phần đã giữ | Trừ phần đã mua |
| Thất bại/hủy trước thanh toán | Trả phần đã giữ | Giữ nguyên |
| Hủy/trả đơn đã thanh toán | Nhập lại một lần theo biên nhận | Không tự thêm lại |

Cart lưu phiên bản mỗi lần thêm dòng và mốc số lượng. Thanh toán xong chỉ bỏ phần thuộc lần đặt đơn đó; những món thêm sau hoặc đã xóa rồi thêm lại được giữ. Biên nhận theo mã đơn ngăn xử lý lặp.

Nếu Cart tạm không phản hồi sau thanh toán, đơn vẫn đã trả tiền và có trạng thái cập nhật giỏ đang chờ. Worker thử lại; không thu tiền hoặc trừ kho thêm. Giá, số lượng và thông tin giao hàng trong đơn không thay đổi theo giỏ/hồ sơ mới.

## Tự kiểm tra

1. Thêm hàng, đặt đơn; giỏ vẫn còn trong lúc chờ thanh toán.
2. Thêm món khác trước khi thanh toán xong. Sau thành công, chỉ phần đã mua được trừ.
3. Thanh toán thất bại: giỏ giữ nguyên, hàng đã giữ được trả lại.
4. Đổi số qua email; thử số trùng, mã sai/hết hạn và xóa số đã có đều phải bị từ chối.

Xem [kiểm tra mua hàng và SQL](commerce-operations.md), [Cart README](../backend/services/cart/README.md) và [quan hệ dữ liệu](database.md).
