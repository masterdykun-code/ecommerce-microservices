# Order Service

Service FastAPI điều phối checkout từ Cart, thanh toán thử nghiệm ở Payment và giữ/chốt/trả tồn kho ở Product/Catalog qua HTTP. Dữ liệu đơn nằm trong PostgreSQL `order_db` riêng; service trao đổi với các service khác qua API.

## Chạy bằng Docker Compose

Từ thư mục gốc, tạo `.env` từ `.env.example` nếu chưa có, rồi chạy:

```powershell
docker compose up -d --build
docker compose ps
```

API qua gateway: `http://localhost:8080/orders...`, Swagger `/docs/order`, health backend `/health/order`. Compose chạy migration Alembic trước khi khởi động API. Database được giữ trong volume `order_postgres_data`; cổng debug 8003 chỉ mở với [override debug](../../../gateway/README.md).

## API

Các API `/orders` yêu cầu `Authorization: Bearer <access_token>` do Auth cấp. Order xác minh JWT và lấy UUID người dùng từ subject đã ký; `X-User-ID` và role do client tự gửi không được sử dụng. Xem [Auth](../auth/README.md).

| API | Nội dung | Kết quả |
|---|---|---|
| `POST /orders/checkout` | Body `shipping` (full_name, phone, address, city), coupon_code tùy chọn, header `Idempotency-Key` từ 1–128 ký tự | `201` khi tạo xong đơn mới; `200` khi tiếp tục hoặc đọc lại cùng đơn đã giữ kho |
| `GET /orders?offset=0&limit=50` | Danh sách đơn của người dùng hiện tại | `200`, tối đa 100 đơn/trang |
| `GET /orders/{order_id}` | Chi tiết đơn, sản phẩm và đơn giá đã chụp | `200`; `404` nếu không tồn tại hoặc thuộc người khác |
| `POST /orders/{order_id}/retry-checkout` | Body `{}`; chủ đơn xác nhận lại checkout bằng key đã lưu trên server | `200` khi `PENDING_PAYMENT`; `404` nếu không sở hữu đơn, `409` nếu đã kết thúc hoặc sang thanh toán; không tạo đơn/giữ kho lần hai |
| `POST /orders/{order_id}/cancel` | Hủy đơn chưa thanh toán và trả tồn kho | `200` sau khi Catalog xác nhận `RELEASED`; gửi lại không trả kho lần hai |
| `POST /orders/{order_id}/pay` | Body `{"outcome":"success"}` hoặc `{"outcome":"failure"}` | `200` với trạng thái `PAID` hoặc `PAYMENT_FAILED` sau xác nhận kho; gửi lặp cùng outcome an toàn |
| `GET /health` | Kiểm tra kết nối database của Order | `200` hoặc `503` |

Review gọi `GET /internal/orders/purchase-eligibility?customer_id=...&product_id=...` bằng token nội bộ để xác nhận khách có đơn `PAID`, kết quả `SUCCEEDED` và payment ID cho sản phẩm. Endpoint này chỉ đọc, không public qua gateway và không hiển thị trong Swagger. HTTP 200 với `eligible: false` không phải bằng chứng mua hàng; xem [Review](../review/README.md).

`422`: đầu vào không hợp lệ; `409`: giỏ trống, thiếu hàng hoặc sai trạng thái; `502`: service trả dữ liệu sai hoặc kết quả nghiệp vụ không khớp; `503`: timeout hoặc service phụ thuộc không sẵn sàng. Client không được gửi giá, tổng tiền, customer ID hoặc trạng thái trong body checkout.

## Luồng và dữ liệu

1. Lấy người dùng từ JWT đã xác minh, đọc `/internal/carts/{customer_id}` từ Cart bằng token nội bộ và lấy `/products/{id}` từ Product cho từng dòng.
2. Kiểm tra giá, số lượng và tồn kho; lưu `orders` cùng `order_items` trong một transaction ở trạng thái `CHECKOUT_PENDING`.
3. Gọi `POST /internal/stock/reservations` với UUID của đơn và các dòng đã lưu. Chỉ chuyển sang `PENDING_PAYMENT` khi phản hồi có đúng order ID, sản phẩm, số lượng và trạng thái `RESERVED`.
4. Nếu kết quả giữ kho chưa rõ do timeout, lỗi 5xx hoặc dữ liệu sai, giữ `CHECKOUT_PENDING`, ghi `last_error` và trả lỗi kèm order ID. Retry **cùng key** tiếp tục bản chụp đã lưu; không đọc lại giỏ hay tạo UUID mới.
5. Khi hủy, lưu `CANCEL_PENDING` trước khi gọi release. Chỉ ghi `CANCELLED` khi Catalog xác nhận release đúng đơn và dòng hàng. Timeout lúc release có thể retry qua cùng API hủy.
6. Khi thanh toán, lưu outcome và `PAYMENT_PENDING`, gọi Payment với số tiền/currency của đơn và UUID đơn làm key. Chỉ lưu kết quả khi Payment trả đúng đơn, khách hàng, số tiền, currency và outcome.
7. Lưu `PAYMENT_CONFIRMING` với giao dịch thành công hoặc `PAYMENT_RELEASING` với giao dịch thất bại trước khi gọi Catalog. Sau xác nhận `COMMITTED`/`RELEASED`, chuyển sang `PAID`/`PAYMENT_FAILED`. Retry `/pay` cùng outcome tiếp tục đúng bước, không ghi giao dịch hoặc tác động kho hai lần.

```mermaid
stateDiagram-v2
    [*] --> CHECKOUT_PENDING
    CHECKOUT_PENDING --> PENDING_PAYMENT: Catalog xác nhận RESERVED
    CHECKOUT_PENDING --> CHECKOUT_FAILED: Catalog từ chối 404 hoặc 409
    CHECKOUT_PENDING --> CHECKOUT_PENDING: Timeout, retry cùng key
    PENDING_PAYMENT --> CANCEL_PENDING: Người dùng hủy
    CANCEL_PENDING --> CANCEL_PENDING: Release timeout, retry hủy
    CANCEL_PENDING --> CANCELLED: Catalog xác nhận RELEASED
    PENDING_PAYMENT --> PAYMENT_PENDING: Lưu outcome trước khi gọi Payment
    PAYMENT_PENDING --> PAYMENT_PENDING: Payment timeout, retry cùng outcome
    PAYMENT_PENDING --> PAYMENT_CONFIRMING: SUCCEEDED
    PAYMENT_PENDING --> PAYMENT_RELEASING: FAILED
    PAYMENT_CONFIRMING --> PAID: Catalog xác nhận COMMITTED
    PAYMENT_RELEASING --> PAYMENT_FAILED: Catalog xác nhận RELEASED
```

`orders` lưu UUID, người dùng, idempotency key, trạng thái, tổng tiền và lỗi gần nhất. `order_items` có foreign key tới đơn trong cùng database; chỉ lưu product ID cùng bản chụp tên, giá và số lượng. Giá dùng `Decimal`/`NUMERIC`, không tính tiền bằng float. Ràng buộc unique `(customer_id, idempotency_key)` chống tạo đơn lặp. PostgreSQL khóa hàng đơn bằng `FOR UPDATE` khi giữ/hủy kho; HTTP có timeout cấu hình qua `SERVICE_TIMEOUT_SECONDS` (mặc định 3 giây).

Một key biểu thị một lần checkout và bản chụp giỏ tại lần gọi đầu tiên ghi được đơn. Nếu người dùng chỉnh giỏ và chủ động muốn tạo đơn khác, cần key mới. Key của đơn `CHECKOUT_FAILED`, `CANCEL_PENDING` hoặc `CANCELLED` trả `409` khi gọi checkout lại. Đơn đang `CHECKOUT_PENDING` phải retry checkout để xác định kết quả giữ kho trước khi có thể hủy.

Sau khi bắt đầu thanh toán, tiếp tục bằng `/orders/{id}/pay`, không gọi lại checkout. Mỗi đơn có một giao dịch và outcome được giữ cố định từ lần gọi `/pay` đầu tiên; đổi outcome trả `409`. Hủy chỉ áp dụng trước khi bắt đầu thanh toán. Response đơn có thêm `currency`, `payment_id`, `payment_status`; chi tiết ở [Payment Service](../payment/README.md). HTTP `200` với `PAYMENT_FAILED` là kết quả thanh toán thất bại đã xử lý xong, không phải thanh toán thành công.

## Kiểm thử

Từ thư mục gốc:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest backend/services/order/tests -q
.\.venv\Scripts\python.exe -m pytest backend/services/payment/tests -q
.\.venv\Scripts\python.exe -m pytest backend/services/cart/tests -q
.\.venv\Scripts\python.exe -m pytest backend/services/product/tests -q
```

Chạy từng service bằng tiến trình pytest riêng vì các service hiện đều có package tên `app`. Không tạo lại `.venv` nếu đã có môi trường phù hợp.

- `test_checkout.py`: dùng Order database SQLite riêng và HTTP transport giả lập có trạng thái để kiểm tra tính tiền, dữ liệu đã lưu, retry, timeout trước/sau tác động giữ kho, dữ liệu HTTP 200 sai, hết hàng, hủy và quyền sở hữu đơn.
- `test_payment_flow.py`: thanh toán thành công/thất bại, dữ liệu Payment sai, timeout/mất phản hồi, xác nhận kho lỗi, retry và chống cập nhật sai trạng thái.
- `test_interservice.py`: chạy sáu API Auth/Product/Cart/Payment/Order/Review với migration trên sáu SQLite file và bật foreign key. Cùng bộ test chạy ở hai chế độ trực tiếp và qua Nginx thật, kiểm tra đăng nhập/JWT, quyền sở hữu, giao dịch, tồn kho, review, Swagger và health bằng HTTP/SQL. Chế độ gateway cần Nginx trong PATH hoặc `NGINX_BINARY`; nếu thiếu sẽ báo skip. Các tiến trình được tự dừng khi hoàn tất.
- `test_purchase_eligibility.py`: kiểm tra quyền gọi nội bộ, customer/product của đơn và trạng thái tài chính; không cấp quyền chỉ dựa vào nhãn `PAID` thiếu kết quả/payment ID.
- `test_migrations.py`: kiểm tra migration `0002_payment_workflow` giữ nguyên đơn và dòng hàng đã có từ migration `0001`.

Các test SQLite không xác minh được khóa hàng và các tình huống cạnh tranh trên PostgreSQL. Xem [hướng dẫn kiểm tra với Compose/PostgreSQL](../../../docs/checkout-verification.md).

## Giới hạn của bước này

- Payment đang mô phỏng kết quả đồng bộ; chưa có cổng thanh toán thật, callback, hoàn tiền hoặc giao hàng. Không có API cho client tự ghi trạng thái.
- Giỏ được giữ trong khi chờ thanh toán. Sau PAID/SUCCEEDED, Cart trừ đúng đơn vị snapshot một lần; worker tiếp tục nếu Cart gián đoạn và giữ nguyên hàng thêm sau checkout.
- Giá được chụp lúc bắt đầu checkout; đọc giá và giữ kho là hai HTTP request riêng. Retry dùng giá đã chụp. Nếu cần giá đồng bộ tuyệt đối với thời điểm giữ kho, Catalog phải hỗ trợ báo giá/phiên bản giá trong cùng transaction giữ kho.
- Đã có worker tự đối soát và hết hạn đơn chưa bắt đầu thanh toán. Timeout vẫn giữ trạng thái chờ cho đến khi kết quả được xác nhận; xem hướng dẫn vận hành mới.
- Demo quy ước currency chung `VND`; chưa có chuyển đổi tiền tệ hoặc nhiều lần thanh toán cho một đơn.

## Promotions and paid-order reporting

Checkout accepts an optional `coupon_code` in addition to the existing Idempotency-Key. Orders retain `subtotal_amount`, `discount_amount`, `coupon_code`, `total_amount` after discount and `paid_at`; Payment receives only the server-calculated total. `app/coupons.py` reserves one use in the Order transaction and settles it with the confirmed order outcome. `app/reporting.py` groups paid orders by day/week/month/year in Vietnam time. Admin routes are under `/orders/admin/...`; see [operations documentation](../../../docs/admin-operations.md) for API, constraints and test commands. Migration `0003_promotions_reporting` preserves previous order amounts and marks inferred historical paid timestamps.

## Nhận hàng, thời hạn và giao hàng

Đơn mới cần shipping và lưu snapshot cùng hạn giữ kho. Worker phục hồi ý định đã lưu, chỉ hoàn kho/lượt mã sau xác nhận. Admin có danh sách đơn, chuyển giao hàng tuần tự và lịch sử tách khỏi trạng thái thanh toán. API, cấu hình, test và cách xử lý đơn cũ tại [tài khoản và vận hành](../../../docs/identity-and-operations.md).

Xem [hướng dẫn giỏ hàng và xác nhận điện thoại](../../../docs/cart-and-phone-verification.md) để thử OTP local, kiểm tra tồn kho và trừ giỏ sau thanh toán.
