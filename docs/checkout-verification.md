# Kiểm tra checkout với Docker Compose và PostgreSQL

Các ví dụ `outcome=success/failure` trong tài liệu này dành cho **mock ở CI/lab riêng** (`PAYMENT_PROVIDER=mock`, `APP_ENV=development`). Storefront hiện mặc định VNPAY Sandbox; xem [cấu hình và kiểm thử thanh toán tự động](../backend/services/payment/README.md). API mock bị chặn khi chạy VNPAY.

Hướng dẫn này kiểm tra Nginx → Auth/Product/Cart/Order/Payment demo → chốt/trả tồn kho → Review sau thanh toán. Mọi request phía client dùng chung `http://localhost:8080`; backend trao đổi trực tiếp trong Docker network. Các lệnh dùng cổng gateway và tên database/user mặc định; nếu đã thay `.env`, thay các giá trị tương ứng. Payment mô phỏng kết quả, không xử lý tiền thật. Các API người dùng dùng bearer JWT; không dùng `X-User-ID` để đăng nhập.

## 1. Khởi động

Mở Docker Desktop hoặc Docker Engine, tạo `.env` từ `.env.example` nếu chưa có. Với `.env` cũ, bổ sung `REVIEW_*`, `GATEWAY_*`, `AUTH_RATE_LIMIT`, `AUTH_*`, `JWT_SECRET_KEY`, `ACCESS_TOKEN_MINUTES`, `PAYMENT_*` và `INTERNAL_API_TOKEN` từ file mẫu. Dùng khóa JWT ngẫu nhiên ít nhất 32 byte, chung cho sáu API; token nội bộ là một giá trị khác, chung cho Product/Cart/Order/Payment/Review. Chạy từ thư mục gốc:

```powershell
docker compose -f compose.yml up -d --build --wait
docker compose ps
docker compose exec gateway nginx -t
Invoke-RestMethod http://localhost:8080/health
Invoke-RestMethod http://localhost:8080/health/product
Invoke-RestMethod http://localhost:8080/health/cart
Invoke-RestMethod http://localhost:8080/health/order
Invoke-RestMethod http://localhost:8080/health/payment
Invoke-RestMethod http://localhost:8080/health/auth
Invoke-RestMethod http://localhost:8080/health/review
```

Stack cơ bản gồm 15 container khi bật email (6 DB, 6 API, gateway và 2 worker); các healthcheck phải healthy. Ba container giám sát là tùy chọn. SMTP dùng cấu hình `.env`, không cần Mailpit. `/health` chỉ xác nhận Nginx còn phản hồi; `/health/{service}` mới kiểm tra API và DB tương ứng. Nếu migration/khởi động lỗi, xem `docker compose logs gateway auth-service product-service cart-service order-service payment-service review-service`. Migration tự chạy và Review có database riêng; không cần xóa volume cũ. Docker build API và gateway dùng context gốc; Dockerfile API nằm trong `backend/services/` và cài package `backend/shared/security`, gateway dùng `gateway/Dockerfile` để build frontend.

Swagger cùng origin ở `/docs/auth`, `/docs/product`, `/docs/cart`, `/docs/order`, `/docs/payment`, `/docs/review`. Cấu hình mặc định không publish các cổng 8001–8006; debug trực tiếp cần `docker compose -f compose.yml -f compose.debug.yml up -d --build`. Dùng lại cấu hình mặc định cho các bước qua gateway bên dưới.

Tạo admin bằng CLI, nhập và xác nhận mật khẩu ít nhất 12 ký tự. Không có tài khoản admin mặc định:

```powershell
docker compose exec auth-service python -m app.create_admin --email admin@example.com
```

Nếu email admin đã tồn tại, dùng tài khoản đó để đăng nhập; CLI không tự đổi quyền/mật khẩu tài khoản cũ.

## 2. Đăng nhập, tạo sản phẩm, thêm giỏ và checkout

```powershell
$adminCredential = Get-Credential -UserName admin@example.com -Message 'Dang nhap admin da tao bang CLI'
$adminBody = @{
    email = $adminCredential.UserName
    password = $adminCredential.GetNetworkCredential().Password
} | ConvertTo-Json
$adminLogin = Invoke-RestMethod -Method Post -Uri http://localhost:8080/auth/login `
    -ContentType application/json -Body $adminBody
$adminHeaders = @{ Authorization = "Bearer $($adminLogin.access_token)" }

# Tai khoan rieng cho lan chay demo; thay mat khau mau khi su dung ngoai demo.
$customerBody = @{
    email = "student-$([guid]::NewGuid().ToString('N'))@example.com"
    password = 'Student-demo-password-123'
} | ConvertTo-Json
$registered = Invoke-RestMethod -Method Post -Uri http://localhost:8080/auth/register `
    -ContentType application/json -Body $customerBody
$emailBody = @{ email = $registered.email } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://localhost:8080/auth/email/request-code `
    -ContentType application/json -Body $emailBody
# Mo http://127.0.0.1:8025, lay ma 6 chu so cua email vua dang ky.
$verificationCode = Read-Host 'Ma xac thuc email'
$verifyBody = @{ email = $registered.email; code = $verificationCode } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://localhost:8080/auth/email/verify `
    -ContentType application/json -Body $verifyBody
$customerLogin = Invoke-RestMethod -Method Post -Uri http://localhost:8080/auth/login `
    -ContentType application/json -Body $customerBody
$customerId = $registered.id
$checkoutHeaders = @{
    Authorization = "Bearer $($customerLogin.access_token)"
    'Idempotency-Key' = [guid]::NewGuid().ToString()
}
Invoke-RestMethod http://localhost:8080/auth/me -Headers $checkoutHeaders
$product = Invoke-RestMethod -Method Post -Uri http://localhost:8080/products `
    -Headers $adminHeaders -ContentType application/json -Body '{"name":"Checkout demo","price":"12.25","stock":5}'
Invoke-RestMethod http://localhost:8080/products
Invoke-RestMethod -Method Put -Uri "http://localhost:8080/cart/items/$($product.id)" `
    -Headers $checkoutHeaders -ContentType application/json -Body '{"quantity":2}'
# Lưu số điện thoại vào hồ sơ trước bước này; nếu đã có số thì đổi qua xác nhận email (xem cart-and-phone-verification.md).
$checkoutBody = @{ shipping = @{ full_name = 'Nguyen Van A'; phone = '0901234567'; address = '123 Nguyen Trai'; city = 'Ho Chi Minh' } } | ConvertTo-Json -Depth 3
$order = Invoke-RestMethod -Method Post -Uri http://localhost:8080/orders/checkout `
    -Headers $checkoutHeaders -ContentType application/json -Body $checkoutBody
$order
Invoke-RestMethod "http://localhost:8080/products/$($product.id)"
```

Đơn phải ở `PENDING_PAYMENT`, tổng tiền `24.50`, đúng một dòng có quantity `2`, giá `12.25`; tồn kho sản phẩm còn `3`.

Token mặc định hết hạn sau 30 phút. Nếu API trả `401` vì token hết hạn, đăng nhập lại cùng tài khoản và thay header `Authorization`, giữ nguyên idempotency key để retry đơn đang xử lý.

## 3. Đối chiếu PostgreSQL

```powershell
docker compose exec -T order-db psql -U orders -d order_db -c "SELECT id, customer_id, status, total_amount, last_error FROM orders WHERE id = '$($order.id)';"
docker compose exec -T order-db psql -U orders -d order_db -c "SELECT product_id, product_name, quantity, unit_price FROM order_items WHERE order_id = '$($order.id)';"
docker compose exec -T product-db psql -U product -d product_db -c "SELECT id, stock FROM products WHERE id = $($product.id);"
docker compose exec -T product-db psql -U product -d product_db -c "SELECT order_id, status FROM inventory_reservations WHERE order_id = '$($order.id)';"
docker compose exec -T product-db psql -U product -d product_db -c "SELECT product_id, quantity FROM inventory_reservation_items WHERE order_id = '$($order.id)';"
docker compose exec -T cart-db psql -U cart -d cart_db -c "SELECT product_id, quantity FROM cart_items WHERE customer_id = '$customerId';"
docker compose exec -T auth-db psql -U auth -d auth_db -c "SELECT id, email, role, is_active, split_part(password_hash, chr(36), 2) = 'argon2id' AS argon2_hash FROM users WHERE id = '$customerId';"
```

Đối chiếu cả bản ghi reservation `RESERVED`, dòng giữ hàng đúng quantity `2`, đơn `PENDING_PAYMENT` và tồn kho `3`. Giỏ vẫn có dòng hàng; bước này chưa tự xóa giỏ.

## 4. Gửi lại và hủy

```powershell
$retry = Invoke-RestMethod -Method Post -Uri http://localhost:8080/orders/checkout `
    -Headers $checkoutHeaders -ContentType application/json -Body $checkoutBody
if ($retry.id -ne $order.id) { throw 'Retry created a different order' }
Invoke-RestMethod -Method Post -Uri "http://localhost:8080/orders/$($order.id)/cancel" -Headers $checkoutHeaders
Invoke-RestMethod -Method Post -Uri "http://localhost:8080/orders/$($order.id)/cancel" -Headers $checkoutHeaders
Invoke-RestMethod "http://localhost:8080/products/$($product.id)"
```

Trước khi hủy, retry phải giữ đúng UUID và không trừ kho lần hai. Sau hai lần hủy, cả hai phản hồi phải là `CANCELLED`, tồn kho bằng `5`. Chạy lại SQL ở bước 3: chỉ một đơn cho key này, reservation `RELEASED`, dữ liệu đơn `CANCELLED`.

## 5. Hết hàng và service không phản hồi

Tạo sản phẩm khác bằng JWT admin có stock `1`, đăng ký/đăng nhập customer mới, thêm quantity `1` vào giỏ rồi đặt stock về `0` bằng `PATCH /products/{id}/stock` với JWT admin và `expected_stock_version` vừa đọc. Checkout bằng JWT customer và key mới phải trả `409`; database không có đơn thành công hoặc giữ hàng cho giỏ đó. Đây là kiểm tra lại kho sau khi thêm giỏ.

Với giỏ còn hàng và key mới, chạy `docker compose stop product-service`, gọi checkout và kiểm tra `503`; sau đó `docker compose start product-service` và retry cùng key. Dừng service trước khi đọc giá sẽ không tạo đơn. Nếu timeout xảy ra ở bước giữ kho, đơn sẽ còn `CHECKOUT_PENDING` và response chứa order ID; retry phải dùng lại UUID này. Tình huống phản hồi giữ kho bị mất sau khi Catalog đã commit được kiểm tra tự động trong `test_checkout.py`.

Để kiểm tra quyền sở hữu và trạng thái: đăng nhập customer khác rồi gọi chi tiết/hủy/thanh toán đơn, mong đợi `404`; gateway loại `X-User-ID`/`X-Role` do client gửi và backend dùng JWT. Dùng customer tạo/sửa sản phẩm phải `403`; chỉ gửi `X-User-ID` mà thiếu JWT phải `401`. Thử `PATCH /orders/{id}` với `{"status":"PAID"}`, mong đợi `405`; checkout lại key của đơn đã hủy phải `409` và không có lần trừ kho mới. Mọi `/internal/*` qua gateway phải `404`, kể cả có JWT admin hoặc token nội bộ. Nếu gọi trực tiếp backend bằng override debug, các route này yêu cầu token nội bộ và trả `401` khi thiếu/sai.

Khi kiểm tra cạnh tranh trên PostgreSQL, gửi đồng thời checkout cùng key rồi đối chiếu: chỉ một bản ghi trong `orders`, một reservation, một lần trừ kho. Gửi các key khác nhau khi lượng yêu cầu vượt stock: chỉ các đơn có reservation thành công được ở `PENDING_PAYMENT`, stock luôn không âm. Các kiểm tra khóa hàng PostgreSQL này cần môi trường Docker đang chạy; không được suy ra từ test SQLite.

## 6. Thanh toán thành công, thất bại và yêu cầu lặp

Đơn ở bước 4 đã hủy. Dùng giỏ hiện tại để tạo đơn mới với key mới rồi thanh toán thành công:

```powershell
$checkoutHeaders['Idempotency-Key'] = [guid]::NewGuid().ToString()
$paidOrder = Invoke-RestMethod -Method Post -Uri http://localhost:8080/orders/checkout `
    -Headers $checkoutHeaders -ContentType application/json -Body $checkoutBody
$paid = Invoke-RestMethod -Method Post -Uri "http://localhost:8080/orders/$($paidOrder.id)/pay" `
    -Headers $checkoutHeaders -ContentType application/json -Body '{"outcome":"success"}'
$paid
$paidRetry = Invoke-RestMethod -Method Post -Uri "http://localhost:8080/orders/$($paidOrder.id)/pay" `
    -Headers $checkoutHeaders -ContentType application/json -Body '{"outcome":"success"}'
if ($paidRetry.payment_id -ne $paid.payment_id) { throw 'Retry created another payment' }
Invoke-RestMethod -Uri "http://localhost:8080/payments/$($paid.payment_id)" -Headers $checkoutHeaders
Invoke-RestMethod "http://localhost:8080/products/$($product.id)"
```

Mong đợi đơn `PAID`, payment `SUCCEEDED`, tổng tiền `24.50`, currency `VND`, tồn kho bằng `3`. Gửi lại không sinh giao dịch hoặc trừ kho lần hai. Thêm lại sản phẩm vào giỏ quantity `2`, key mới, để mô phỏng một đơn thanh toán thất bại:

```powershell
$checkoutHeaders['Idempotency-Key'] = [guid]::NewGuid().ToString()
$failedOrder = Invoke-RestMethod -Method Post -Uri http://localhost:8080/orders/checkout `
    -Headers $checkoutHeaders -ContentType application/json -Body $checkoutBody
$failed = Invoke-RestMethod -Method Post -Uri "http://localhost:8080/orders/$($failedOrder.id)/pay" `
    -Headers $checkoutHeaders -ContentType application/json -Body '{"outcome":"failure"}'
$failed
Invoke-RestMethod -Method Post -Uri "http://localhost:8080/orders/$($failedOrder.id)/pay" `
    -Headers $checkoutHeaders -ContentType application/json -Body '{"outcome":"failure"}'
Invoke-RestMethod "http://localhost:8080/products/$($product.id)"
```

**HTTP 200 ở đây không có nghĩa thanh toán thành công:** phải thấy đơn `PAYMENT_FAILED`, payment `FAILED`. Reservation của đơn này phải `RELEASED`; tồn kho quay lại `3` vì đơn thành công trước đó đã mua 2 sản phẩm. Gửi lại `failure` phải giữ nguyên payment ID và tồn kho. Đổi outcome cho một trong hai đơn đã xử lý, hoặc gọi API hủy chúng, phải trả `409`.

Đối chiếu PostgreSQL cho hai đơn:

```powershell
docker compose exec -T order-db psql -U orders -d order_db -c "SELECT id, status, total_amount, currency, payment_id, payment_status FROM orders WHERE id IN ('$($paidOrder.id)', '$($failedOrder.id)');"
docker compose exec -T payment-db psql -U payments -d payment_db -c "SELECT id, order_id, amount, currency, status FROM payments WHERE order_id IN ('$($paidOrder.id)', '$($failedOrder.id)');"
docker compose exec -T payment-db psql -U payments -d payment_db -c "SELECT order_id, COUNT(*) FROM payments WHERE order_id IN ('$($paidOrder.id)', '$($failedOrder.id)') GROUP BY order_id;"
docker compose exec -T product-db psql -U product -d product_db -c "SELECT order_id, status FROM inventory_reservations WHERE order_id IN ('$($paidOrder.id)', '$($failedOrder.id)');"
docker compose exec -T product-db psql -U product -d product_db -c "SELECT id, stock FROM products WHERE id = $($product.id);"
```

Mỗi đơn có đúng một giao dịch; ID, số tiền và currency giữa Order/Payment phải khớp. Reservation tương ứng là `COMMITTED` cho đơn thành công, `RELEASED` cho đơn thất bại. Sau PAID/SUCCEEDED, giỏ trừ các đơn vị snapshot một lần; thất bại giữ giỏ. Xem [quy tắc trừ giỏ và đổi số](cart-and-phone-verification.md).

## 7. Payment hoặc Catalog không phản hồi khi thanh toán

Tạo một đơn mới ở `PENDING_PAYMENT`, dừng Payment bằng `docker compose stop payment-service`, rồi gọi `/orders/{id}/pay` với outcome `success`. Mong đợi `503`, dữ liệu đơn ở `PAYMENT_PENDING`, chưa được hủy đơn hoặc đổi outcome. Khởi động lại Payment bằng `docker compose start payment-service` và retry cùng URL/body: phải dùng lại đơn đó và có đúng một giao dịch cuối cùng.

Với đơn mới khác, dừng Product **sau checkout**, giữ Payment hoạt động rồi gọi `/pay`. Payment có thể đã ghi kết quả nhưng Order phải còn `PAYMENT_CONFIRMING` (success) hoặc `PAYMENT_RELEASING` (failure), có `payment_id` và `payment_status`; không được tự coi là đã chốt/trả kho. Khởi động Product và retry cùng `/pay`/outcome để hoàn tất; không tạo thêm giao dịch. Các trường hợp mất phản hồi **sau khi** Payment/Catalog đã commit được kiểm tra bằng HTTP transport giả lập trong `test_payment_flow.py`.

Gửi đồng thời nhiều yêu cầu `/pay` cùng outcome cho một đơn rồi kiểm tra PostgreSQL: đúng một payment và một lần chốt/trả kho. Gửi `/pay` và `/cancel` đồng thời: chỉ một luồng được nhận, luồng còn lại phải bị từ chối theo trạng thái. Cần chạy các kiểm tra cạnh tranh này trên PostgreSQL thật; SQLite không thay thế kiểm tra khóa hàng.

## 8. Đánh giá sản phẩm sau thanh toán

Dùng customer ở bước 6 đã có `$paidOrder` cho `$product`. JWT trong `$checkoutHeaders` vẫn phải còn hiệu lực:

```powershell
$reviewBody = @{ product_id = $product.id; rating = 5; comment = 'Purchased product' } | ConvertTo-Json
$review = Invoke-RestMethod -Method Post -Uri http://localhost:8080/reviews `
    -Headers $checkoutHeaders -ContentType application/json -Body $reviewBody
$review
Invoke-RestMethod "http://localhost:8080/reviews?product_id=$($product.id)"
Invoke-RestMethod "http://localhost:8080/reviews/summary?product_id=$($product.id)"
Invoke-RestMethod -Method Patch -Uri "http://localhost:8080/reviews/$($review.id)" `
    -Headers $checkoutHeaders -ContentType application/json -Body '{"rating":4,"comment":"Updated review"}'
Invoke-RestMethod "http://localhost:8080/reviews/summary?product_id=$($product.id)"
```

Mong đợi tạo mới `201`, đúng customer/product, `verified_purchase: true`. Với sản phẩm demo mới chỉ có một review, điểm ban đầu `5.00`, sau PATCH `4.00`, count vẫn 1. POST lại cùng customer/product phải `409`; rating ngoài 1–5 hoặc tự gửi customer ID/proof phải `422`. Response công khai không có order ID chứng minh mua hàng.

Đối chiếu DB **trước khi xóa**:

```powershell
docker compose exec -T review-db psql -U reviews -d review_db -c "SELECT id, customer_id, product_id, rating, comment, verified_order_id FROM reviews WHERE id = '$($review.id)';"
docker compose exec -T review-db psql -U reviews -d review_db -c "SELECT COUNT(*), ROUND(AVG(rating), 2) FROM reviews WHERE product_id = $($product.id);"
docker compose exec -T order-db psql -U orders -d order_db -c "SELECT id, status, payment_status, payment_id FROM orders WHERE id = '$($paidOrder.id)';"
docker compose exec -T product-db psql -U product -d product_db -c "SELECT id, stock FROM products WHERE id = $($product.id);"
```

Review phải lưu order reference tương ứng một đơn `PAID` có kết quả `SUCCEEDED` và payment ID. Nếu có nhiều đơn thành công cho cùng sản phẩm, Order chọn một đơn thành công gần nhất. Sau sửa review, rating DB là 4; tồn kho không đổi do review. Đăng nhập customer khác rồi sửa/xóa review phải `404`, tự thêm `X-User-ID`/`X-Role` không vượt quyền. Admin không được sửa nội dung người khác nhưng được xóa:

```powershell
Invoke-RestMethod -Method Delete -Uri "http://localhost:8080/reviews/$($review.id)" -Headers $adminHeaders
Invoke-RestMethod "http://localhost:8080/reviews/summary?product_id=$($product.id)"
docker compose exec -T review-db psql -U reviews -d review_db -c "SELECT COUNT(*) FROM reviews WHERE id = '$($review.id)';"
```

Mong đợi `204`, review count bằng 0 và summary không còn đánh giá (`average_rating: null` nếu đây là review duy nhất). Xóa không thay đổi đơn, giao dịch hoặc tồn kho. Sau xóa, khách đủ điều kiện có thể gửi đánh giá mới.

Với **customer/product chưa từng có đơn PAID**, thử viết review khi chưa mua hoặc chỉ có đơn chưa trả tiền/thất bại: phải `403`, SQL không có bản ghi review. Một đơn thất bại mới không làm mất quyền nếu khách đã có lần mua thành công khác cùng sản phẩm. Dừng Order/Product rồi tạo review cho sản phẩm chưa có review phải `503`, không lưu dữ liệu; đọc/sửa/xóa review đã có vẫn dùng Review DB. API kiểm tra mua hàng `/internal/orders/purchase-eligibility` qua gateway phải `404`.

## Kết quả thực tế ngày 11/11/2026

| Kiểm tra | Kết quả |
|---|---|
| `pytest backend/shared/security/tests -q` | 19 passed |
| `pytest backend/services/auth/tests -q` | 15 passed |
| `pytest backend/services/product/tests -q` | 23 passed |
| `pytest backend/services/cart/tests -q` | 10 passed |
| `pytest backend/services/payment/tests -q` | 17 passed |
| `pytest backend/services/order/tests -q` | 53 passed: 46 test Order/HTTP giả lập, 6 test năm service qua HTTP thật, 1 test nâng migration với dữ liệu cũ |
| `docker compose config --quiet` | Exit code 0; có cảnh báo không đọc được Docker config của tài khoản |
| `alembic upgrade head --sql` ở Order và Payment | Sinh SQL PostgreSQL thành công, gồm migration bổ sung workflow Payment; chưa áp dụng lên PostgreSQL thật |
| `alembic upgrade head --sql` ở Auth | Sinh SQL PostgreSQL thành công cho bảng users; chưa áp dụng lên PostgreSQL thật |

Tổng cộng **137 test đạt**, chạy bằng Python trong `.venv`. Cài bằng `python -m pip install -r backend/requirements-dev.txt` từ gốc; chạy từng suite trong tiến trình pytest riêng. Bộ test HTTP chạy năm service, áp dụng migration thật trên SQLite, bật foreign key và đọc SQL ở năm database. Test đăng ký/đăng nhập Auth lấy JWT thật, kiểm tra phân quyền/giả header, giữ/hủy kho, hết hàng, thanh toán thành công/thất bại và gửi lặp. Test transport giả lập kiểm tra dữ liệu HTTP thành công sai nghiệp vụ, timeout và phản hồi bị mất sau khi Payment/Catalog đã ghi dữ liệu. Có cảnh báo deprecation của Starlette TestClient dùng httpx và Alembic về `path_separator`; không có test thất bại.

Docker CLI báo không kết nối được pipe `docker_engine`; chưa build/chạy container, áp dụng migration lên PostgreSQL thật hoặc xác minh cạnh tranh bằng khóa PostgreSQL. Các bước Compose/PostgreSQL phía trên là phần cần chạy thêm khi Docker Engine sẵn sàng. Thanh toán hiện là mô phỏng đồng bộ; chưa có cổng thanh toán thật, webhook hoặc worker tự đối soát.

## Kiểm tra gateway và kết quả ngày 12/11/2026

Qua `http://localhost:8080`, xác minh thêm:

```powershell
curl.exe -i http://localhost:8080/internal/stock/reservations
curl.exe -i -H 'X-Internal-Token: pretend-internal-token' http://localhost:8080/internal/payments
Invoke-RestMethod http://localhost:8080/health
Invoke-RestMethod http://localhost:8080/health/order
```

Hai lệnh đầu phải `404` do Nginx chặn, không chuyển tới backend. Dừng `order-service`, `/orders` qua gateway phải `503` nhưng `/health` của gateway vẫn `200`. Khởi động lại Order rồi gửi lại thao tác đúng key/outcome; kiểm tra dữ liệu SQL và trạng thái thực tế, không kết luận từ gateway health. Lỗi nghiệp vụ `409`/`503` có `order_id`/`order_status` do Order trả phải giữ nguyên qua Nginx.

Login/register mặc định có rate `10r/m`, burst 10 theo IP; khi vượt giới hạn trả `429` và `Retry-After: 60`. Nếu chạy quá nhiều tài khoản demo trong thời gian ngắn, chờ hoặc điều chỉnh `AUTH_RATE_LIMIT` ở môi trường local. Body vượt 1 MiB bị gateway từ chối với `413`. `/docs/{service}` và schema `/openapi/{service}.json` phải trỏ đúng API và health của service.

| Kiểm tra trong bước Gateway | Kết quả thực tế |
|---|---|
| `pytest gateway/tests -q` với Nginx Windows 1.30.6 | 35 passed, không skip |
| `pytest backend/services/order/tests -q` | 61 passed: 46 unit/transport, 14 HTTP (7 trực tiếp + 7 qua Nginx), 1 migration |
| `nginx -t` | Chạy thành công cho các cấu hình render trong test |
| `docker compose config --quiet` | Hợp lệ |
| `docker compose -f compose.yml -f compose.debug.yml config --quiet` | Hợp lệ |
| Kiểm tra cấu hình Compose đã render | Mặc định chỉ gateway publish; debug mở 5 API trên `127.0.0.1` |

Tổng cộng **96 test trong phạm vi Gateway/Order đạt**. Có kiểm tra method/path/query/body, JWT/idempotency headers, bỏ header nội bộ/giả danh, URL mã hóa tới `/internal`, Swagger/health, lỗi nghiệp vụ, rate limit, body limit, timeout/ngắt kết nối và phục hồi không tự retry POST. Test HTTP chạy năm API thật, migration và SQL trên năm SQLite file; cùng bộ luồng mua hàng chạy trực tiếp và qua Nginx thật.

Nginx portable chính thức đã tải vào `.tools` để kiểm thử; thư mục này bị loại khỏi Git/Docker build. Test tự tìm binary hoặc dùng `NGINX_BINARY`, tự dừng các tiến trình đã tạo. Docker Engine vẫn chưa chạy: chưa build/chạy image Linux, kiểm tra Docker DNS đổi IP hoặc PostgreSQL thật. Các cảnh báo deprecation của Starlette/Alembic và cảnh báo quyền đọc Docker config không làm các kiểm tra trên thất bại. Xem [Gateway README](../gateway/README.md) để chạy đủ test và hiểu các giới hạn.

## Kết quả bước Review ngày 12/11/2026

| Kiểm tra | Kết quả thực tế |
|---|---|
| `pytest backend/services/review/tests -q` | 38 passed |
| `pytest backend/services/order/tests -q` | 77 passed: 56 unit/transport, 20 HTTP (10 trực tiếp + 10 qua Nginx), 1 migration |
| `pytest gateway/tests -q` với Nginx Windows 1.30.6 | 39 passed, gồm định tuyến/schema/health Review |
| `alembic upgrade head --sql` ở Review | Sinh SQL PostgreSQL thành công cho bảng reviews, unique/rating constraints và index |
| Cấu hình Compose mặc định và debug | Hợp lệ; Review được thêm với database riêng |

Tổng cộng **154 test trong phạm vi Review/Order/Gateway đạt**, không có test gateway bị skip. HTTP test chạy sáu API thật, migration trên sáu SQLite file và kiểm tra qua cả Nginx lẫn cổng trực tiếp. Đã đối chiếu row review, customer, rating, order reference, điểm trung bình sau sửa/xóa và trạng thái mua hàng; kiểm tra giả header, review lặp, đơn chưa thanh toán/thất bại, admin moderation, proof sai dù HTTP 200 và service timeout.

Docker Engine vẫn chưa chạy nên chưa áp dụng migration hoặc kiểm tra cạnh tranh trên PostgreSQL thật. Khi Docker sẵn sàng, chạy các lệnh ở bước 8 và thử POST review đồng thời: chỉ một dòng cho cặp customer/product, các request còn lại `409`, summary không tăng lặp. Kiểm thử bằng SQLite/Nginx Windows không thay thế bước kiểm tra Linux/PostgreSQL.

## Phần mở rộng đã có

Google, xác thực/quên mật khẩu bằng mã, phiên thu hồi được, hạn giữ kho, worker, giao hàng, ảnh upload và audit: [hướng dẫn mới](identity-and-operations.md). Kiểm tra cạnh tranh PostgreSQL bằng `check_postgres_inventory.py`, `check_postgres_identity.py`, `check_postgres_promotions.py` trong backend/testsupport.
