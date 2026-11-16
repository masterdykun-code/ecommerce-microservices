# Review Service

FastAPI và PostgreSQL riêng (`review_db`) quản lý đánh giá từ khách đã thanh toán sản phẩm. Danh tính lấy từ bearer JWT; Review kiểm tra sản phẩm qua Catalog và bằng chứng mua hàng qua API nội bộ của Order.

## Chạy

Từ gốc, bổ sung `REVIEW_DB_NAME`, `REVIEW_DB_USER`, `REVIEW_DB_PASSWORD`, `REVIEW_SERVICE_PORT` vào `.env` theo `.env.example` nếu chưa có, rồi:

```powershell
docker compose up -d --build
docker compose exec gateway nginx -t
Invoke-RestMethod http://localhost:8080/health/review
```

API qua gateway `/reviews`, Swagger `/docs/review`, schema `/openapi/review.json`. Compose tạo database/volume `review_postgres_data`, chờ Product và Order healthy, chạy migration rồi khởi động API. Cổng debug localhost 8006 chỉ mở khi dùng `compose.debug.yml`.

## Quy tắc nghiệp vụ

- Một tài khoản có tối đa một đánh giá đang lưu cho mỗi sản phẩm; unique constraint `(customer_id, product_id)` bảo vệ cả khi gửi đồng thời. POST lặp trả `409`; dùng PATCH để sửa đánh giá đã có.
- Chỉ tạo mới khi Catalog xác nhận đúng sản phẩm và Order xác nhận có một đơn chứa sản phẩm đó ở trạng thái `PAID`, `payment_status = SUCCEEDED`, có payment ID. Đơn `PAYMENT_CONFIRMING`, chưa trả tiền, thất bại hoặc đã hủy không cấp quyền. Nếu có một lần mua thành công khác cho cùng sản phẩm, khách vẫn đủ điều kiện.
- Quy tắc hiện tại xác nhận **đã thanh toán**, chưa xác nhận đã giao/nhận hàng vì project chưa có quy trình giao hàng.
- Rating là số nguyên 1–5, không nhận boolean/số thập phân/chuỗi số. Comment tùy chọn, tối đa 2.000 ký tự sau khi bỏ khoảng trắng hai đầu; chuỗi trống thành `null`.
- Chủ đánh giá được sửa rating/comment và xóa. Admin được xóa để kiểm duyệt, không sửa nội dung của người khác. Người khác sửa/xóa trả `404`; không tin `X-User-ID` hoặc `X-Role`.
- Xóa là xóa hẳn dữ liệu; khách đủ điều kiện có thể đăng lại. Chưa có ẩn đánh giá, lịch sử kiểm duyệt hoặc cơ chế khóa đăng lại.

## API

| API | Quyền | Kết quả |
|---|---|---|
| `GET /reviews?product_id=1&offset=0&limit=20` | Công khai | Danh sách theo sản phẩm, tối đa 100 dòng/trang |
| `GET /reviews/summary?product_id=1` | Công khai | `total_reviews`, `average_rating` làm tròn 2 chữ số |
| `GET /reviews/{review_id}` | Công khai | Chi tiết; không có → `404` |
| `POST /reviews` | JWT + đã thanh toán sản phẩm | Body `product_id`, `rating`, `comment`; thành công → `201` |
| `PATCH /reviews/{review_id}` | JWT chủ đánh giá | Body có ít nhất một trong `rating`, `comment`; không đổi product/customer/proof |
| `DELETE /reviews/{review_id}` | JWT chủ đánh giá hoặc admin | Thành công → `204` |
| `GET /health` | Công khai ở service | Qua gateway dùng `/health/review`; DB lỗi → `503` |

`401`: thiếu/sai JWT; `403`: chưa có đơn thanh toán thành công cho sản phẩm; `404`: sản phẩm/đánh giá không tồn tại hoặc không được sửa; `409`: đã có đánh giá; `422`: dữ liệu đầu vào sai; `502`: upstream trả HTTP/dữ liệu không đúng hợp đồng; `503`: timeout, service lỗi hoặc token nội bộ chưa cấu hình.

Ví dụ body:

```json
{"product_id": 1, "rating": 5, "comment": "Good product"}
```

Response có UUID đánh giá, customer ID, product ID, rating, comment, `verified_purchase: true`, timestamps. Order ID chứng minh mua hàng chỉ lưu trong DB, không trả trên API công khai. Client không được gửi customer ID, verified flag hoặc order ID để tự cấp quyền.

Summary dùng `COUNT` và `SUM` trên Review DB, tính `Decimal` và làm tròn half-up, ví dụ `{"product_id":1,"total_reviews":2,"average_rating":"4.50"}`. Khi chưa có đánh giá trả `total_reviews: 0`, `average_rating: null`. Sửa/xóa được phản ánh ngay sau commit, không có cache điểm hoặc cập nhật thêm vào Catalog DB.

## Giao tiếp và sở hữu dữ liệu

1. Review lấy UUID khách hàng từ JWT đã xác minh.
2. Gọi `GET /products/{id}` ở Catalog để kiểm tra sản phẩm tồn tại, không yêu cầu còn tồn kho.
3. Gọi `GET /internal/orders/purchase-eligibility?customer_id=...&product_id=...` ở Order với `X-Internal-Token`. Order tự truy vấn đơn và dòng hàng của mình; endpoint này bị gateway chặn và không nằm trong Swagger công khai.
4. Review kiểm tra lại customer/product ID, boolean eligibility và order reference. HTTP 200 với proof sai/thiếu không tạo đánh giá. Chỉ ghi Review sau khi cả hai bước xác nhận thành công.

`reviews` lưu `verified_order_id` làm bằng chứng tại thời điểm tạo, không có foreign key xuyên database hoặc quyền đọc trực tiếp Order/Catalog DB. Các request xác minh chỉ đọc nên Review không cần transaction chung với service khác. Product có thể thay đổi/xóa sau lúc xác minh; lịch sử đánh giá vẫn ở Review DB. Đọc/sửa/xóa đánh giá đã có không gọi Catalog/Order, nên vẫn hoạt động khi các service đó tạm ngừng. List/summary chỉ phản ánh dữ liệu đã lưu, không xác nhận product ID còn tồn tại trong Catalog.

Comment được lưu/trả như văn bản, chưa xử lý định dạng HTML. Frontend cần hiển thị dạng text. Chưa có lọc spam, thu hồi bằng chứng sau hoàn tiền, hoặc giới hạn tần suất riêng cho Review; giới hạn body chung của gateway và validation vẫn áp dụng.

## Kiểm thử và xác minh PostgreSQL

Từ gốc:

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest backend/services/review/tests -q
.\.venv\Scripts\python.exe -m pytest backend/services/order/tests -q
.\.venv\Scripts\python.exe -m pytest gateway/tests -q
```

Mỗi suite chạy trong tiến trình riêng do các service cùng dùng package `app`. Review unit test dùng SQLite và HTTP transport giả lập để xác nhận dữ liệu, ownership, unique/rating constraints, summary, proof sai dù HTTP 200 và service timeout. Test Order chạy sáu API, migration và luồng mua → thanh toán → review, cả trực tiếp và qua Nginx thật; đọc SQL để kiểm tra proof, rating và các trạng thái.

Xem [bước kiểm tra Review với Compose/PostgreSQL](../../../docs/checkout-verification.md#8-đánh-giá-sản-phẩm-sau-thanh-toán). PostgreSQL/Docker runtime và cạnh tranh đồng thời cần xác minh khi Docker Engine chạy; test SQLite không thay thế kiểm tra khóa hàng PostgreSQL.

## Bình luận và phản hồi cửa hàng

Trang sản phẩm có nội dung bình luận, bộ lọc sao và phản hồi riêng của Mộc. `GET /reviews/mine?product_id=...` trả đánh giá của người gọi hoặc null. Admin dùng `GET /reviews/admin/list` để lọc/phân trang, `PUT /reviews/{id}/reply` với body comment để trả lời và `DELETE /reviews/{id}/reply` để gỡ phản hồi. Quyền và bằng chứng mua hàng cũ được giữ nguyên; sửa bình luận/số sao của khách sẽ gỡ phản hồi cũ để cửa hàng cập nhật. Migration `0002_shop_replies` giữ toàn bộ đánh giá cũ. Chi tiết ở [hướng dẫn vận hành](../../../docs/admin-operations.md).
