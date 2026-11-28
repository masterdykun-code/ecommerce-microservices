# Mộc — storefront React + Vite

Giao diện tiếng Việt cho project hiện tại: nền kem, xanh olive, typography Be Vietnam Pro + Lora tự lưu trữ, ảnh thật, khoảng cách thoáng và lưới sản phẩm bốn cột trên desktop/hai cột trên điện thoại. Không cần tài khoản dịch vụ bên ngoài để chạy giao diện.

## Chạy giao diện

Từ thư mục gốc, dùng Node.js 24 trở lên:

```powershell
cd frontend
npm ci
npm run dev
```

Mở **http://127.0.0.1:5173**. Vite chuyển các request API sang **http://127.0.0.1:8080**; đổi backend qua biến `API_PROXY_TARGET` nếu cần. Không cấu hình URL nội bộ Docker trong trình duyệt. Nếu backend chưa chạy hoặc catalog trống, trang hiển thị bộ sưu tập mẫu có nhãn rõ và khóa nút mua; đây không phải dữ liệu đã lưu vào database.

Chạy đầy đủ với PostgreSQL bằng Compose từ thư mục gốc:

```powershell
docker compose up -d --build
docker compose exec auth-service python -m app.create_admin --email admin@example.com
python scripts/seed-demo.py --email admin@example.com
```

Mật khẩu admin được nhập tương tác, không có tài khoản/mật khẩu mặc định trong ứng dụng. Mở **http://localhost:8080** để dùng bản production: Dockerfile gateway build frontend rồi Nginx phục vụ cả web và API cùng origin, không thêm container frontend. Migration Product `0003_product_presentation` bổ sung danh mục và ảnh; các sản phẩm cũ giữ giá/tồn kho, danh mục mặc định `Khác`. Script seed chỉ tạo những tên chưa có, không ghi đè giá/tồn kho hiện hữu. Không chạy seed đồng thời từ nhiều cửa sổ.

## Những phần đã kết nối API

| Giao diện | Hành vi |
|---|---|
| `/` | Catalog thật, tìm kiếm tên/mô tả, lọc danh mục, sắp xếp giá/mới nhất |
| `/san-pham/:id` | Chi tiết, tồn kho, chọn số lượng, đánh giá đã xác minh mua hàng |
| Đăng nhập/tạo tài khoản | `/auth/register`, `/auth/login`, `/auth/me`; role do server xác định |
| Giỏ hàng bên phải | Đọc/thêm/sửa/xóa; kiểm tra lại tồn kho từ server |
| Đặt hàng/thanh toán | Checkout idempotency, chọn kết quả demo thành công/thất bại, phục hồi request chưa rõ kết quả |
| `/don-hang` | Đơn của chính mình, tiếp tục thanh toán, hủy đơn phù hợp trạng thái, xác nhận lại checkout đang chờ |
| `/quan-ly` | Tổng quan doanh thu, sản phẩm, mã giảm giá, quản lý và phản hồi đánh giá |

API thay đổi kèm giao diện: Product thêm `category`, `image_url`, query `category`; Order thêm `POST /orders/{id}/retry-checkout` body `{}` để chủ đơn tiếp tục **cùng** thao tác đã lưu. API kiểm tra quyền và trạng thái trên server. Không tạo đơn mới khi khôi phục đơn đang chờ.

JWT lưu trong `sessionStorage`, không lưu mật khẩu; đăng xuất/xóa phiên khi token không hợp lệ. Thanh toán chỉ báo thành công khi `status=PAID` **và** `payment_status=SUCCEEDED`. `HTTP 200` với `PAYMENT_FAILED` vẫn là thất bại. Khóa checkout/lựa chọn thanh toán giữ trong phiên để thử lại cùng thao tác khi mất phản hồi. Sau thanh toán PAID/SUCCEEDED, server trừ các đơn vị đã mua khỏi giỏ một lần; hàng thêm sau checkout được giữ lại. Cart mất kết nối không đảo trạng thái thanh toán: worker cập nhật lại và giao diện báo đang chờ. Tiền tính bằng số nguyên phần trăm trên giao diện; tổng server mới là số có thẩm quyền.

Đây là phạm vi đồ án: thanh toán demo, chưa có vận chuyển thực, upload ảnh, quên mật khẩu hay refresh token. Danh sách sản phẩm được tải theo các trang 100 rồi lọc/sắp xếp phía client, phù hợp catalog nhỏ; catalog lớn cần tìm kiếm/lọc/sắp xếp và phân trang trên server. Mỗi lần tải giỏ hiện đọc thêm chi tiết từng sản phẩm; giỏ lớn cần API batch. Trước khi triển khai công khai cần HTTPS và kiểm thử PostgreSQL theo tài liệu gốc.

## Kiểm tra

```powershell
# Trong frontend
npm test
npm run build

# Từ thư mục gốc; cần Python dependencies và Nginx thật như gateway/README.md
.venv/Scripts/python.exe -m pytest frontend/tests/test_browser.py -q -s
```

Browser test dùng Playwright + **Microsoft Edge** (`channel: msedge`). Máy chưa có Edge có thể cài Edge hoặc đổi channel/browser trong `playwright.config.js`. Fixture dùng lại bộ sáu API của Order trong tiến trình riêng và SQLite tạm, migration thật, Nginx thật phục vụ bản `dist`. Tài khoản admin test chỉ được tạo trong database tạm. Biến thể direct của fixture được skip vì browser cần gateway phục vụ HTML. Test này không dùng/ghi vào dữ liệu Compose.

Backend nằm trong `backend/`; cài Python dependencies từ gốc bằng `python -m pip install -r backend/requirements-dev.txt`. Browser fixture nạp bộ test HTTP từ `backend/services/order/tests/test_interservice.py` và helper từ `backend/testsupport/`.

Xem [kết quả kiểm tra thực tế](TESTING.md) cho lần triển khai này.

Bao phủ: danh mục/tìm kiếm/chi tiết và reload URL; mobile menu/không tràn ngang; tạo tài khoản → giỏ → checkout → thanh toán → đánh giá; kiểm tra tổng/trạng thái/tồn kho thật qua API; thanh toán lặp; `HTTP 200` nhưng payment thất bại; mất phản hồi checkout rồi retry cùng key; catalog offline có nhãn và khóa mua. Các test gateway xác nhận HTML/static MIME đúng và các route nội bộ vẫn bị chặn. Test backend đối chiếu SQL và migration, tách khỏi test browser.

Xác minh thủ công:

1. Mở cửa hàng ở desktop và điện thoại, tìm `cốc`, chọn danh mục và đổi thứ tự giá.
2. Đăng ký tài khoản với mật khẩu tối thiểu 12 ký tự; thêm sản phẩm, đổi số lượng, kiểm tra tạm tính.
3. Đặt đơn và thử thanh toán **thành công**; vào Đơn hàng, đối chiếu trạng thái/tổng; viết đánh giá trên sản phẩm vừa mua.
4. Đặt đơn mới và chọn **thất bại**; kiểm tra đơn báo thất bại, tồn kho được trả lại, không có thông báo thành công.
5. Đăng nhập admin; mở menu tài khoản → Quản lý sản phẩm; thử tạo/sửa sản phẩm có ảnh `/images/mug.jpg`, đặt tồn kho 0 và kiểm tra nút mua bị khóa.
6. Kiểm tra database PostgreSQL theo [hướng dẫn mua hàng](../docs/checkout-verification.md); browser test SQLite không thay thế kiểm thử PostgreSQL.

## Tham khảo thiết kế

- [MUJI Việt Nam](https://www.muji.com.vn/vn): cách nhóm đồ dùng hằng ngày, ưu tiên sản phẩm và ảnh.
- [UNIQLO Việt Nam](https://www.uniqlo.com/vn/vi/): điều hướng cửa hàng theo nhóm sản phẩm, thông tin mua hàng rõ ràng.
- Giao diện, tên Mộc và nội dung trong repo được xây riêng; không sử dụng logo, source code hoặc ảnh của các thương hiệu tham khảo. Ảnh minh họa riêng từ Unsplash, nguồn trong [ASSETS.md](ASSETS.md).

## Cấu trúc

`src/pages/` chứa Home/Product/Orders/Admin; `src/components/` chứa header/footer, modal tài khoản, cart, payment và thành phần dùng chung; `src/Store.jsx` quản lý phiên và thao tác API; `src/lib/` chứa HTTP, tiền và lưu phiên; `src/data/catalog.json` dùng chung cho mẫu offline và script seed; `public/images/` chứa ảnh đã tải để chạy cùng origin; `tests/` chứa unit và browser tests.

## Quản trị doanh thu, ưu đãi và bình luận

Khu quản trị mới có bốn mục; xem [hướng dẫn vận hành](../docs/admin-operations.md) để biết cách tính doanh thu, giữ/trả lượt mã, quyền phản hồi và cách kiểm tra. Giao diện hiển thị dữ liệu từ Order/Review API, có trạng thái lỗi/rỗng và hỗ trợ điện thoại. Mã giảm giá được kiểm tra trong giỏ và xác nhận lại khi checkout; đơn và thanh toán hiển thị tiền hàng, giảm giá và tổng sau giảm. Trang sản phẩm có lọc sao, bình luận và phản hồi riêng của Mộc.


## Tìm tên sản phẩm, xem thêm và thanh đầu trang

- Ô tìm kiếm mở dropdown theo **tên**, có ảnh/giá và hỗ trợ tiếng Việt không dấu. Dùng ↑/↓ rồi Enter để mở sản phẩm; Enter khi chưa chọn gợi ý mở trang kết quả. Escape, bấm ra ngoài hoặc chuyển trang sẽ đóng dropdown.
- Dropdown và danh sách trang chủ hiển thị 8 sản phẩm đầu, mỗi lần **Xem thêm** thêm tối đa 8, giữ các món đã hiện. Nút tự ẩn khi hết; danh sách chính trở về 8 khi đổi danh mục/từ khóa/sắp xếp. Catalog chỉ có 8 sản phẩm thì không hiện nút.
- Header ghim ở đầu màn hình khi cuộn trên desktop và mobile; các liên kết đến khu vực sản phẩm chừa khoảng cho header. Dropdown có vùng cuộn riêng để không vượt màn hình.
- Phân trang hiển thị này dùng catalog mà Store đã tải (API theo các trang 100); chưa thay API/backend thành phân trang 8 trên server. Với catalog lớn cần bổ sung API lọc/sắp xếp phía server.
- `tests/browser/catalog.spec.js` kiểm tra 25 sản phẩm giả lập riêng trong context trình duyệt, không thêm dữ liệu giả vào PostgreSQL đang dùng; kiểm tra 8→16→24→25, bộ lọc, tìm không dấu, bàn phím và cuộn trên màn hình 390px/1440px.

Không còn dãy số trang 1, 2, 3…; danh sách chỉ mở thêm từng 8 bằng **Xem thêm**. URL cũ có `trang` vẫn hiển thị 8 sản phẩm đầu an toàn.

## Số điện thoại của tài khoản

Mỗi số chỉ dùng cho một tài khoản, kể cả cách nhập 09… và +84… tương đương. Đổi số tại Hồ sơ cá nhân: nhập số khác còn trống, gửi mã và xác nhận. Số cũ được giữ cho đến khi mã mới đúng; sau đổi thành công số cũ có thể được tài khoản khác xác nhận. Số đã được dùng trả 409 và không tạo mã mới. Xem [hướng dẫn OTP](../docs/cart-and-phone-verification.md).
