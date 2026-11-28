# Quản trị vận hành: doanh thu, mã giảm giá và đánh giá

Khu quản trị ở **http://localhost:8080/quan-ly**, yêu cầu đăng nhập tài khoản admin. Menu tài khoản có **Trang quản trị** và lối tắt **Quản lý sản phẩm**. Bốn mục trong khu quản trị gồm Tổng quan, Sản phẩm, Mã giảm giá và Đánh giá.

## Doanh thu

Báo cáo lấy dữ liệu trong Order DB, không cộng tổng giỏ hàng hay tất cả đơn đã tạo. Chỉ đơn đồng thời thỏa mãn `status=PAID`, `payment_status=SUCCEEDED`, có `payment_id` và `paid_at` mới được tính.

- Tiền hàng: tổng giá gốc của các dòng hàng đã chụp khi checkout.
- Giảm giá: số tiền ưu đãi đã xác nhận trên những đơn được tính.
- Doanh thu thanh toán: tiền hàng trừ giảm giá, bằng tổng tiền Order gửi sang Payment.
- Giá trị đơn trung bình: doanh thu thanh toán chia số đơn đã thanh toán.
- Thời điểm ghi nhận: lúc Order xác nhận cả thanh toán thành công và chốt kho. Một đơn tạo hôm trước nhưng thanh toán hôm nay được tính vào hôm nay.
- Múi giờ cố định của cửa hàng: Asia/Ho_Chi_Minh, UTC+7. Tuần bắt đầu thứ Hai; tháng/năm theo lịch. Khoảng ngày gồm cả ngày đầu và cuối, thực hiện bằng điều kiện đầu khoảng bao gồm và đầu ngày kế tiếp không bao gồm.
- Điểm không có giao dịch hiển thị số 0. Lỗi tải dữ liệu hiển thị lỗi và dấu gạch, không giả số 0.
- Bộ đếm trạng thái đơn ở phần dưới nhóm theo ngày tạo; nhãn tách rõ với doanh thu theo ngày thanh toán.
- Biểu đồ và bảng dùng cùng dữ liệu; có thể xuất CSV UTF-8 để đối chiếu.

Migration `0003_promotions_reporting` giữ tổng tiền và dòng hàng cũ, bổ sung tiền hàng/giảm giá. Đơn đã thanh toán trước khi có `paid_at` dùng `updated_at` làm mốc gần nhất và được đánh dấu `paid_at_estimated=true`; dashboard thông báo số đơn ước tính. Thời điểm của các đơn mới được ghi riêng, không thay đổi khi gửi lại payment.

Đây là doanh thu từ thanh toán demo; chưa gồm phí giao hàng, thuế, trả hàng/hoàn tiền, chi phí và lợi nhuận. Công thức vận hành này được chọn cho phạm vi hiện tại, không phải báo cáo kế toán hoàn chỉnh.

## Mã giảm giá

Order Service sở hữu mã giảm giá vì đây là một phần quyết định giá của đơn. Coupon và đơn được ghi trong cùng transaction Order DB; không thêm lời gọi HTTP sang service khuyến mãi mới.

Hỗ trợ mã áp dụng toàn đơn, loại phần trăm hoặc số tiền VND cố định, giá trị đơn tối thiểu, mức giảm tối đa cho phần trăm, thời gian bắt đầu/kết thúc theo giờ Việt Nam, tổng lượt, lượt trên mỗi khách và bật/tạm ngưng. Mã chuẩn hóa thành chữ hoa; mã và loại giảm được giữ cố định sau khi tạo. Các điều kiện khác có thể cập nhật cho đơn tương lai.

Mỗi đơn dùng tối đa một mã, không cộng dồn ưu đãi. Backend tự đọc giỏ/giá và tính tiền bằng Decimal, làm tròn hai chữ số; không nhận tổng tiền hoặc số tiền giảm do frontend quyết định. Đơn phải còn số tiền thanh toán lớn hơn 0 để phù hợp Payment hiện tại; chưa hỗ trợ đơn miễn phí, freeship hoặc ưu đãi theo từng sản phẩm.

Luồng sử dụng:

1. Kiểm tra mã trong giỏ chỉ trả giá dự kiến, chưa giữ lượt.
2. Checkout đọc lại điều kiện và khóa hàng coupon bằng PostgreSQL `SELECT FOR UPDATE`. Trong cùng transaction, lưu đơn, snapshot giá/giảm và một `CouponUsage=RESERVED`.
3. Cả lượt RESERVED và CONSUMED đều tính vào hạn mức tổng và theo khách. Hai checkout đồng thời không được vượt hạn mức.
4. Chỉ chuyển CONSUMED khi đơn xác nhận PAID. Chuyển RELEASED khi đã xác nhận hủy, payment thất bại và trả kho, hoặc Catalog từ chối giữ kho một cách xác định.
5. Timeout hoặc phản hồi sai dữ liệu giữ lượt RESERVED để tiếp tục chính đơn đó. Frontend lưu cùng Idempotency-Key và mã trong session để retry.
6. Đổi mã bằng cùng checkout key bị từ chối. Gửi payment lặp không tăng doanh thu hay lượt dùng.
7. Đơn đã tạo giữ nguyên mức giảm ngay cả khi admin sửa điều kiện, hết thời hạn mã hoặc tạm ngưng mã. Điều kiện mới áp dụng cho checkout mới.
8. Giới hạn tổng mới thấp hơn số lượt đã dùng/đang giữ bị từ chối. Mã dùng tạm ngưng thay cho xóa để giữ liên kết lịch sử.

Worker đã tự đối soát ý định đã lưu và hủy đơn chờ thanh toán hết hạn giữ hàng. Chỉ trả kho/lượt mã khi đã xác nhận kết quả; timeout tiếp tục được đối soát. Xem [tài khoản và vận hành mới](identity-and-operations.md).

## Đánh giá và bình luận

Trang sản phẩm hiển thị sao, bình luận, bộ lọc số sao và phản hồi riêng của Mộc. Khách chỉ tạo đánh giá khi Order xác nhận đã thanh toán, đã giao sản phẩm và chưa hoàn tiền; mỗi tài khoản/sản phẩm có một đánh giá đang lưu. Khách sửa/xóa đánh giá của chính mình. API đọc đánh giá của bản thân giúp khách sửa được cả khi đánh giá nằm ngoài trang đầu của danh sách.

Admin có danh sách phân trang, lọc sản phẩm/sao/đã phản hồi và tìm nội dung bình luận; có thể tạo/sửa/xóa phản hồi và xóa đánh giá không phù hợp. Phản hồi không thay đổi bình luận hoặc số sao của khách; nội dung hiển thị dưới dạng văn bản, không render HTML. Khi khách sửa nội dung hoặc số sao, phản hồi cũ được gỡ để cửa hàng trả lời đúng phiên bản mới. Chỉ sửa lại cùng giá trị không làm mất phản hồi.

Migration Review `0002_shop_replies` chỉ bổ sung trường phản hồi, người phản hồi và thời điểm; giữ nguyên nội dung, số sao và bằng chứng mua hàng trước đó. API công khai không trả UUID người quản trị phản hồi.

## API

Tất cả các endpoint sau đi qua Nginx hiện có, giữ prefix của service.

| API | Quyền | Công dụng |
|---|---|---|
| GET /orders/admin/revenue?period=day&start_date=2026-11-01&end_date=2026-11-30 | Admin | Báo cáo; period nhận day/week/month/year, khoảng tối đa 10 năm |
| GET /orders/admin/coupons?offset=0&limit=25 | Admin | Danh sách, trạng thái, lượt đã dùng/đang giữ/còn lại |
| POST /orders/admin/coupons | Admin | Tạo ưu đãi |
| PUT /orders/admin/coupons/{id} | Admin | Cập nhật đầy đủ điều kiện, giữ mã và loại giảm |
| PATCH /orders/admin/coupons/{id}/status | Admin | Bật/tạm ngưng với body is_active |
| POST /orders/coupons/preview | Đăng nhập | Kiểm tra trên giỏ thật với body coupon_code |
| POST /orders/checkout | Đăng nhập | Body có thể thêm coupon_code; vẫn cần Idempotency-Key |
| GET /reviews/admin/list | Admin | Danh sách với product_id, rating, has_reply, search, offset, limit |
| PUT /reviews/{id}/reply | Admin | Body comment; tối đa 2000 ký tự |
| DELETE /reviews/{id}/reply | Admin | Gỡ phản hồi, giữ đánh giá khách |
| GET /reviews/mine?product_id=1 | Đăng nhập | Đánh giá của chính người gọi hoặc null |
| GET /reviews?product_id=1&rating=5 | Công khai | Lọc đánh giá theo sao |

Các route admin kiểm tra JWT/role trên server; 401 khi chưa xác thực, 403 khi không phải admin. Tổng tiền trong response là chuỗi thập phân. Chi tiết đơn bổ sung subtotal_amount, discount_amount, coupon_code và paid_at; total_amount là số tiền sau giảm.

## Chạy và xác minh

Từ thư mục gốc, khi Docker Desktop chạy:

```powershell
docker compose up -d --build
docker compose ps
```

Migration tự chạy khi API khởi động. Đăng nhập admin, mở /quan-ly; tạo mã 10%, đơn tối thiểu 100.000 VND, giảm tối đa 20.000 VND, tổng 2 lượt, mỗi khách 1 lượt, thời gian hiệu lực bao gồm hiện tại.

Với giỏ 185.000 VND, kiểm tra mức giảm 18.500 VND và số tiền thanh toán 166.500 VND. Sau thanh toán thành công, dashboard phải tăng đúng 166.500 và một đơn; gửi payment lặp không tăng thêm. Thử kết quả thất bại trên đơn khác: doanh thu không tăng và lượt mã được trả. Kiểm tra mã hết hạn, chưa bắt đầu, tạm ngưng và hết lượt đều báo lý do.

Khách đã thanh toán và nhận hàng viết bình luận 3 sao. Admin lọc 3 sao và trả lời; trang sản phẩm phải giữ 3 sao/nội dung gốc và hiển thị phản hồi riêng. Khách chưa mua không được tạo đánh giá, customer không truy cập được API admin.

Chạy test từng service riêng (cùng tên package app):

```powershell
.venv/Scripts/python.exe -m pytest backend/services/order/tests -q
.venv/Scripts/python.exe -m pytest backend/services/review/tests -q
cd frontend
npm test
npm run build
cd ..
.venv/Scripts/python.exe -m pytest frontend/tests/test_browser.py -q -s
.venv/Scripts/python.exe backend/testsupport/check_postgres_promotions.py
```

Công cụ cuối dùng image Order hiện tại, tạo database PostgreSQL tạm với tên admin_features_test_<uuid>, kiểm tra tranh chấp hạn mức tổng và theo khách, trả lượt, nhóm báo cáo và ranh giới UTC+7, rồi chỉ xóa database tạm đó. Không thêm đơn giả vào database vận hành.

## Tham khảo vận hành

- [Shopify Amount off discounts](https://help.shopify.com/en/manual/discounts/discount-types/percentage-fixed-amount): phần trăm/số tiền cố định, điều kiện đơn, thời gian và hạn mức lượt. Project chọn một mã toàn đơn cho phạm vi đồ án.
- [Shopify Sales reports](https://help.shopify.com/en/manual/reports-and-analytics/shopify-reports/report-types/default-reports/sales-report) và [Analytics dashboard](https://help.shopify.com/en/manual/reports-and-analytics/shopify-reports/overview-dashboard/using-the-overview-dashboard): tách doanh số, giảm giá và giá trị đơn trung bình. Project định nghĩa riêng doanh thu chỉ sau xác nhận thanh toán.
- [Shopify quản lý đánh giá](https://help.shopify.com/en/manual/online-sales-channels/shop/product-reviews/manage): phản hồi riêng của cửa hàng và phản hồi cần cập nhật khi khách sửa đánh giá. Project chưa có thông báo push/email hoặc đánh giá có ảnh/video.


## Kết quả xác minh tại workspace ngày 16/11/2026

- Bộ Order đầy đủ đã chạy: 105 passed; sau khi bổ sung ba trường hợp bất biến/giới hạn và hoàn thiện quy tắc, bộ coupon/report được chạy lại: 29 passed. Tổng các trường hợp Order khác nhau đã thực thi thành công là 108 (78 hồi quy, 29 coupon/report, 1 migration mới).
- Bộ Review: 40 passed, gồm quyền phản hồi và migration giữ bình luận cũ; frontend unit: 8 passed; production build thành công.
- Playwright: 10 passed qua sáu API thật và Nginx với SQLite tạm; pytest wrapper 1 passed, 1 skipped cho biến thể direct không phục vụ web. Có kiểm tra tiền giảm, tiền gửi Payment, doanh thu không tăng khi replay/failure, lượt mã và bình luận/phản hồi thực tế.
- PostgreSQL thật: hai bài tranh chấp tổng lượt/theo khách đều chỉ cho một trong hai yêu cầu đồng thời thành công; trả lượt rồi dùng lại được. Nhóm day/week/month/year và ranh giới UTC+7 khớp số tiền mong đợi; đơn PAYMENT_CONFIRMING không được tính.
- Docker build và cập nhật Order/Review/Gateway thành công; 13/13 container healthy; cả sáu API báo database ok. Migration Order là 0003_promotions_reporting và Review là 0002_shop_replies.
- Trước nâng cấp đã lưu pg_dump của Order/Review trong .tools/admin-upgrade-backups/. Số đơn/đánh giá vận hành trước và sau đều bằng nhau (0/0 tại lần kiểm tra này); dữ liệu có sẵn được kiểm tra riêng bằng migration tests với bản ghi mẫu. Database tạm dùng kiểm thử PostgreSQL đã được xóa sau test.

Ảnh desktop/mobile từ bài test được lưu trong frontend/test-results/ (đã ignore). Có cảnh báo deprecation hiện hữu từ Starlette/Alembic; không có test thất bại còn tồn tại ở các phạm vi đã hoàn tất.

Kiểm tra Alembic autogenerate trên cả hai database PostgreSQL sau nâng cấp không phát hiện chênh lệch schema so với model. Bản sao lưu của lần cập nhật được ghi trong `.tools/admin-upgrade-latest-backup.txt`; thư mục `.tools` bị loại khỏi Git và Docker build.
