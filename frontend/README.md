# Frontend Mộc

React + Vite. Cùng một giao diện có khu mua hàng, tài khoản và khu admin.

## Chạy

Từ thư mục gốc:

```powershell
npm ci --prefix frontend
npm run dev --prefix frontend
```

Mở `http://localhost:5173`. Backend cần chạy bằng Compose. Khi chạy toàn bộ bằng Docker, dùng `http://localhost:8080`; Nginx phục vụ bản build của frontend.

## Chỗ sửa chính

| Thư mục/file | Nội dung |
|---|---|
| `src/pages/` | Trang khách hàng |
| `src/pages/admin/` | Báo cáo, sản phẩm, đơn hàng, thanh toán, đổi trả |
| `src/components/` | Form, giỏ, thanh toán và thành phần dùng chung |
| `src/hooks/useCheckoutQuote.js` | Lấy giá, giảm giá và phí ship từ server |
| `src/lib/` | Gọi API, định dạng tiền/ngày và bộ lọc |
| `src/Store.jsx` | Phiên đăng nhập, giỏ và dữ liệu dùng chung |
| `src/data/`, `public/images/` | Dữ liệu/ảnh mẫu cho phần trưng bày |

Giữ phong cách kem/xanh của Mộc. Dùng nhãn ngắn, rõ việc cần làm; ưu tiên tái sử dụng `Button`, `Dialog`, `ProductImage` trong `components/UI`.

## Các luồng cần lưu ý

- Giá và phí ship trong giỏ được lấy từ `/orders/quote`; server kiểm tra lại khi đặt đơn.
- Sản phẩm ngừng bán vẫn xem được trong lịch sử nhưng không thêm giỏ/đặt mới.
- Trang VNPAY trả về chỉ đọc kết quả đã lưu, không tin cờ thành công trên URL.
- “Đặt lại và thanh toán” tạo đơn mới từ đơn thất bại; có thể nhập lại địa chỉ và mã giảm giá.
- Đánh giá mới chỉ mở sau khi giao hàng. Đánh giá cũ vẫn được giữ.
- Đổi trả/hoàn tiền có trạng thái riêng. Admin ghi nhận hoàn tiền đã xử lý bên ngoài, có xác nhận và ghi chú; website không tự chuyển tiền. `REFUND_PENDING` chưa tính là đã hoàn tất.
- Tab Thanh toán chỉ xem chi tiết. Admin xử lý yêu cầu hoàn tiền tại tab Đổi trả.

JWT lưu trong `sessionStorage`; không lưu mật khẩu. Có thể dùng email/mật khẩu ở localhost. Đăng nhập Google cần khai báo đúng origin đang mở trong Google Console.

## Kiểm thử

```powershell
npm test --prefix frontend
npm run build --prefix frontend
.\.venv\Scripts\python.exe -m pytest frontend/tests/test_browser.py -q --basetemp=.tools/test-runs/browser-manual
```

Build trước khi chạy browser test. Bộ browser dùng sáu API và database tạm; helper nằm trong `tests/browser/helpers/`. Không trỏ test vào tài khoản thật.

Định dạng mã: `npm run format`; kiểm tra định dạng: `npm run format:check`. Các component dùng chung nằm trong `src/components`, phần gọi API/định dạng trong `src/lib`, hook tính tổng giỏ trong `src/hooks`.
