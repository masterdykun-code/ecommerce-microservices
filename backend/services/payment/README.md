# Payment Service thử nghiệm

FastAPI và PostgreSQL riêng (`payment_db`) lưu giao dịch thanh toán mô phỏng. Kết quả do tham số demo `outcome` quyết định: `success` → `SUCCEEDED`, `failure` → `FAILED`. Service không gọi cổng thanh toán, xử lý tiền thật hoặc nhận dữ liệu thẻ.

## Chạy và dùng API

Từ thư mục gốc, tạo `.env` từ `.env.example` nếu chưa có. Nếu `.env` đã có, bổ sung các biến `PAYMENT_*` và `INTERNAL_API_TOKEN` từ file mẫu. Order và Payment phải có cùng token. Sau đó:

```powershell
docker compose up -d --build
```

Payment qua gateway: `http://localhost:8080/payments/{id}`, Swagger `/docs/payment`, health backend `/health/payment`. Database có volume `payment_postgres_data`; migration tự chạy trước khi API khởi động. Cổng debug 8004 chỉ mở với [override debug](../../../gateway/README.md).

Client tạo đơn qua Order rồi gọi:

```http
POST /orders/{order_id}/pay
Authorization: Bearer <access_token>
Content-Type: application/json

{"outcome":"success"}
```

Đổi thành `{"outcome":"failure"}` để mô phỏng thất bại trên **một đơn khác**. Mỗi đơn có đúng một payment attempt; gửi lại cùng outcome trả cùng giao dịch, outcome khác bị `409`. Đơn thất bại đã trả kho và ở `PAYMENT_FAILED`; muốn thử mua lại phải checkout đơn mới.

| API Payment | Đối tượng gọi | Kết quả |
|---|---|---|
| `POST /internal/payments` | Order, với `X-Internal-Token` và `Idempotency-Key` | `201` lần đầu, `200` khi gửi lặp chính xác; có thể chứa giao dịch `FAILED` |
| `GET /payments/{payment_id}` | Chủ giao dịch, bearer JWT | `200`; `404` nếu không tồn tại/khác chủ; `401` nếu token thiếu/sai/hết hạn |
| `GET /health` | Health check | `200` khi kết nối được DB, `503` khi DB lỗi |

Body nội bộ gồm `order_id`, `customer_id`, `amount`, `currency: "VND"`, `outcome`. Order lấy số tiền từ đơn đã lưu, dùng chính UUID của đơn làm idempotency key. Client không được truyền giá hoặc tổng tiền vào API `/orders/{id}/pay`. Route tạo giao dịch yêu cầu token; thiếu/sai token trả `401`, Payment chưa cấu hình token trả `503`.

Token mặc định trong Compose chỉ phục vụ demo local. Payment xác minh bearer JWT để đọc giao dịch theo subject đã ký, không tin `X-User-ID`. Xem [Auth](../auth/README.md) để đăng ký/đăng nhập. Không đưa `/internal/payments` lên gateway công khai.

## Trách nhiệm và tính nhất quán

Payment chỉ lưu kết quả giao dịch; Order điều phối trạng thái đơn và tồn kho. PostgreSQL có unique `order_id` và `idempotency_key`, check amount dương/currency/trạng thái. Số tiền lưu bằng `NUMERIC(26,2)` và tính bằng `Decimal`. Demo quy ước một currency `VND` cho Catalog, Order và Payment.

1. Order lưu `PAYMENT_PENDING` và outcome trước khi gọi Payment.
2. Payment ghi một transaction độc lập. Retry cùng key/body trả cùng ID; đổi số tiền, người dùng, đơn hoặc outcome với key cũ trả `409`. Key mới cho cùng đơn cũng bị từ chối.
3. Order kiểm tra order ID, customer ID, số tiền, currency và kết quả trước khi lưu payment ID/trạng thái. Phản hồi HTTP thành công nhưng dữ liệu sai trả `502`; đơn còn `PAYMENT_PENDING` để retry/đối soát.
4. Với giao dịch `SUCCEEDED`, Order lưu `PAYMENT_CONFIRMING`, gọi Catalog commit và chỉ ghi `PAID` sau khi Catalog xác nhận `COMMITTED`.
5. Với giao dịch `FAILED`, Order lưu `PAYMENT_RELEASING`, gọi release và chỉ ghi `PAYMENT_FAILED` sau khi Catalog xác nhận `RELEASED`.

Nếu Payment timeout, retry `/orders/{id}/pay` với **cùng outcome**. Nếu Catalog timeout sau khi Payment đã lưu kết quả, retry tiếp tục từ `PAYMENT_CONFIRMING`/`PAYMENT_RELEASING` và không tạo giao dịch nữa. Khi thanh toán đã bắt đầu hoặc đã kết thúc, API hủy đơn trả `409`, tránh hủy đè lên một giao dịch chưa rõ kết quả. HTTP `200` với trạng thái đơn `PAYMENT_FAILED` biểu thị thanh toán thất bại đã được xử lý và trả kho xong.

## Kiểm thử

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest backend/services/payment/tests -q
.\.venv\Scripts\python.exe -m pytest backend/services/order/tests -q
```

Chạy từ gốc, mỗi service trong tiến trình pytest riêng. Payment test dùng SQLite riêng để kiểm tra dữ liệu, validation, idempotency, token, quyền đọc và health. Order test có transport giả lập lỗi, và sáu tiến trình HTTP thật Auth/Product/Cart/Payment/Order/Review với migration và sáu SQLite database riêng. Xem [kiểm tra toàn luồng và PostgreSQL](../../../docs/checkout-verification.md).

## Phần còn thiếu cho triển khai thực tế

Thanh toán vẫn là mock, chưa có provider/webhook thật, hoàn tiền hoặc nhiều lần trả tiền cho cùng đơn. Order đã có hold hết hạn và worker phục hồi intent trong PostgreSQL. Khi PAID, Cart nhận đúng bản chụp dòng đã mua; biên nhận idempotent tránh trừ giỏ lặp và giữ phần người dùng thêm sau đó. Kiểm thử PostgreSQL và lab Docker đối chiếu cả payment, reservation, tồn kho và cleanup; xem [thử lỗi/khôi phục](../../../docs/cloud-experiments.md). Không dùng trạng thái HTTP 200 riêng lẻ để kết luận thanh toán thành công.
