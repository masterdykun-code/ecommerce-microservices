# Nginx API Gateway

Điểm vào HTTP duy nhất cho web React và API của project, mặc định `http://localhost:8080`. Gateway giữ nguyên đường dẫn nghiệp vụ để frontend gọi cùng một origin; backend tiếp tục xác minh JWT và quyền sở hữu dữ liệu.

## Chạy bằng Compose

Từ gốc, dùng `.env` hiện có và bổ sung các biến gateway từ `.env.example`:

```powershell
docker compose up -d --build
docker compose ps
docker compose exec gateway nginx -t
Invoke-RestMethod http://localhost:8080/health
```

Compose mặc định chỉ publish gateway trên `127.0.0.1:8080`; các service và PostgreSQL không publish cổng. Compose cơ bản có 16 container gồm 6 API nghiệp vụ, 1 API nhận IPN thuộc Payment, 6 database, gateway và 2 worker. Overlay monitoring thêm Prometheus, Grafana và Alertmanager. Admin vẫn được tạo bằng `docker compose exec auth-service python -m app.create_admin --email admin@example.com`.

| Đường dẫn công khai | Backend | Swagger | Health của service |
|---|---|---|---|
| `/auth/register`, `/auth/login`, `/auth/me` | Auth | `/docs/auth` | `/health/auth` |
| `/products`, `/products/...` | Product | `/docs/product` | `/health/product` |
| `/cart`, `/cart/...` | Cart | `/docs/cart` | `/health/cart` |
| `/orders`, `/orders/...` | Order | `/docs/order` | `/health/order` |
| `/payments/vnpay/ipn` | API nhận IPN của Payment | — | — |
| `/payments`, `/payments/...` | Payment | `/docs/payment` | `/health/payment` |
| `/reviews`, `/reviews/...` | Review | `/docs/review` | `/health/review` |

Ví dụ đăng nhập: `POST http://localhost:8080/auth/login`. API bảo vệ nhận `Authorization: Bearer <token>` như trước. Checkout cần giữ `Idempotency-Key`; retry thanh toán cần cùng order ID/outcome. Tài liệu Swagger dùng schema `/openapi/{service}.json`; đường dẫn health trong schema được đổi sang `/health/{service}` để Try it out gọi đúng backend. Route nội bộ có thể xuất hiện trong schema gốc nhưng luôn bị gateway chặn.

`GET /health` chỉ xác nhận Nginx đang phản hồi, không kiểm tra database/backend. Dùng `/health/{service}` và dữ liệu nghiệp vụ để kiểm tra toàn hệ thống. Xem [cách đối chiếu dữ liệu trong PostgreSQL](../backend/README.md#bảo-trì).

## Chặn truy cập nội bộ và giữ giao tiếp đúng

- Chỉ các đường dẫn công khai trong cấu hình được proxy. `/internal`, `/internal/*` và đường dẫn không có route trả `404`, kể cả khi client gửi token nội bộ đúng. Nginx xử lý URL chuẩn hóa trước khi chọn route; test có URL mã hóa, `..` và slash lặp.
- Gateway chuyển tiếp bearer token, idempotency key, method, query và body. Các header `X-Internal-Token`, `X-User-ID`, `X-Role`, `Forwarded`, `X-Forwarded-Prefix` do client gửi bị bỏ. Forwarded IP/protocol và request ID được gateway tự ghi.
- Order vẫn gọi Cart/Product/Payment trực tiếp trong Docker network với token nội bộ. Gateway không có khóa JWT hoặc token nội bộ trong Compose.
- Lỗi nghiệp vụ của backend như `401`, `409`, `502`, `503` giữ nguyên status/body, gồm `order_id`/`order_status` để client phục hồi. Lỗi kết nối hoặc timeout do Nginx tạo trả JSON `503`; không có HTTP 200 giả khi backend lỗi.
- Gateway tắt tự retry upstream để tránh gửi lại lệnh tạo đơn/thanh toán ngoài kiểm soát. Client retry bằng key/outcome đã có; trạng thái bền vững ở Order/Payment/Catalog quyết định kết quả thực tế.

## Cấu hình và giới hạn

| Biến `.env` | Mặc định | Ý nghĩa |
|---|---|---|
| `GATEWAY_BIND_ADDRESS` | `127.0.0.1` | Địa chỉ bind trên host |
| `GATEWAY_PORT` | `8080` | Cổng vào chung |
| `AUTH_RATE_LIMIT` | `10r/m` | Rate limit chung theo IP cho login/register; cho phép burst 10 |
| `GATEWAY_READ_TIMEOUT` | `15s` | Timeout chờ dữ liệu từ backend |

Body tối đa 1 MiB (`413` nếu vượt); kết nối upstream timeout 3 giây. Login/register bị giới hạn trả JSON `429` và `Retry-After: 60`. Giá trị rate limit dùng cú pháp Nginx. Khi cần chạy nhiều tài khoản demo nhanh, có thể đổi thành `5r/s` trong môi trường local rồi khởi động lại gateway.

Template dùng Docker DNS `127.0.0.11` với upstream `resolve`/shared zone để cập nhật địa chỉ khi container đổi IP. Image `nginx:1.30-alpine` có các tính năng cần dùng. Entry point chính thức render template; bộ lọc chỉ thay biến cấu hình gateway, giữ các biến Nginx như `$uri` và `$request_id`.

Log gồm request ID, method, URI không có query, status, thời gian và backend; không ghi body, JWT hoặc token nội bộ. Gateway trả `X-Request-ID` để đối chiếu log. Hiện chạy HTTP local và phục vụ React cùng origin, không cần CORS. Khi triển khai VM công khai cần cấu hình hostname/TLS; nếu có proxy/CDN phía trước cần cấu hình nguồn IP tin cậy cho rate limit.

## Phục vụ frontend

Dockerfile dùng context gốc, build `frontend/` bằng Node rồi copy `dist` vào image Nginx. Không cần Node runtime hoặc container frontend riêng khi chạy. Các route `/`, `/san-pham`, `/san-pham/...`, `/don-hang`, `/tai-khoan`, `/quan-ly`, `/ve-moc`, `/lien-he` trả HTML để hỗ trợ reload URL; `/assets/` phục vụ bundle có hash và cache immutable, `/images/` phục vụ ảnh cục bộ. MIME type được lấy từ Nginx. Route ngoài danh sách public vẫn `404`, không dùng SPA fallback cho toàn bộ API hoặc `/internal/*`.

Phát triển với Vite bằng `cd frontend; npm ci; npm run dev`; proxy API mặc định về gateway 8080. Chi tiết tại [frontend](../frontend/README.md). Kiểm thử static serving native cần `npm run build` trong `frontend` trước khi chạy pytest; nếu chưa build, riêng test static sẽ skip.

## Debug trực tiếp từng service

Chỉ khi cần debug local, bật override:

```powershell
docker compose -f compose.yml -f compose.debug.yml up -d --build
```

Các cổng 8001–8006 được mở trên localhost, lấy từ `*_SERVICE_PORT` trong `.env`. Chạy lại `docker compose up -d` để trở về cấu hình chỉ gateway. Override này cho phép operator local truy cập trực tiếp các service, nên không dùng cho triển khai công khai.

## Kiểm thử thật khi Docker chưa chạy

Cài dependencies từ gốc bằng `python -m pip install -r backend/requirements-dev.txt`, rồi cài Nginx chính thức vào PATH hoặc đặt `NGINX_BINARY`. Windows có thể dùng bản portable tải từ [nginx.org](https://nginx.org/en/download.html):

```powershell
$env:NGINX_BINARY = 'C:\tools\nginx-1.30.6\nginx.exe'
.\.venv\Scripts\python.exe -m pytest gateway/tests -q
.\.venv\Scripts\python.exe -m pytest backend/services/order/tests -q
```

Helper cũng tìm `.tools/nginx-*/nginx.exe` nếu đã có trong workspace. Nếu không tìm được binary, test cần Nginx sẽ báo skip; cần cài binary để chạy đủ kiểm tra. Test tự chạy `nginx -t`, tạo prefix/port riêng, khởi động Nginx thật và tự dừng tiến trình đã tạo. Trên Windows, file tạm của Nginx nằm trong `.tools/nginx-test-runs` để tránh hạn chế quyền của thư mục temp; thư mục `.tools` không được theo dõi bởi Git hoặc gửi vào Docker build.

`gateway/tests` kiểm tra định tuyến, body/query/header, chặn URL nội bộ, Swagger/health, rate limit, giới hạn body, lỗi backend, timeout, phục hồi và không tự retry POST. Test Order chạy luồng đăng ký/mua hàng/review ở hai chế độ: gọi API trực tiếp và qua Nginx thật, áp dụng migration rồi đọc SQL từ sáu SQLite database riêng.

Đã kiểm tra bằng Nginx Windows 1.30.6. Log/temp path của test được đổi sang file local; routing dùng cùng template/proxy config của image. Docker image, Docker DNS và PostgreSQL/Linux thật cần xác minh riêng khi Docker Engine hoạt động; kiểm thử Windows không xác minh hiệu năng triển khai Linux.

Nguồn kỹ thuật: [Nginx proxy và URI/retry](https://nginx.org/en/docs/http/ngx_http_proxy_module.html), [upstream DNS resolve](https://nginx.org/en/docs/http/ngx_http_upstream_module.html), [entrypoint render template của image chính thức](https://github.com/nginx/docker-nginx/blob/master/entrypoint/20-envsubst-on-templates.sh).
