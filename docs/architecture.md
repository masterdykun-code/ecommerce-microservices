# Kiến trúc mục tiêu

Hệ thống dùng Nginx làm điểm vào cho trình duyệt và dùng HTTP nội bộ cho các lời gọi giữa service. Mỗi microservice sở hữu dữ liệu và database riêng. Trong môi trường phát triển, các database riêng có thể cùng chạy trên một PostgreSQL instance.

```mermaid
flowchart TB
    B["Trình duyệt React"]
    N["Nginx - Web Server / API Gateway"]

    subgraph SERVICES["Các Microservices"]
        A["Auth Service"]
        C["Catalog Service"]
        T["Cart Service"]
        O["Order Service"]
        R["Review Service"]
        P["Payment Service"]
    end

    subgraph DATABASES["PostgreSQL - database riêng theo service"]
        DA[("auth_db")]
        DC[("catalog_db")]
        DT[("cart_db")]
        DO[("order_db")]
        DR[("review_db")]
        DP[("payment_db")]
    end

    B --> N
    N --> A
    N --> C
    N --> T
    N --> O
    N --> R
    N --> P

    O -->|"Đọc giỏ khi checkout"| T
    O -->|"HTTP nội bộ: kiểm tra giá và giữ tồn kho"| C
    O -->|"HTTP nội bộ: tạo yêu cầu thanh toán"| P
    P -->|"Phản hồi kết quả demo đồng bộ"| O
    T -->|"HTTP nội bộ: kiểm tra sản phẩm và tồn kho"| C
    R -->|"HTTP: kiểm tra sản phẩm tồn tại"| C
    R -->|"HTTP nội bộ: xác nhận đã thanh toán sản phẩm"| O

    A --> DA
    C --> DC
    T --> DT
    O --> DO
    R --> DR
    P --> DP
```

## Trách nhiệm và quyền sở hữu dữ liệu

| Service | Trách nhiệm | Database sở hữu |
|---|---|---|
| Auth | Đăng ký, đăng nhập, phát token và quản lý vai trò | `auth_db` |
| Catalog | Sản phẩm, giá, trạng thái bán và tồn kho | `catalog_db` |
| Cart | Giỏ hàng theo khách hàng, lưu product ID và số lượng | `cart_db` |
| Order | Checkout, bản chụp giá/tên sản phẩm, trạng thái giao hàng | `order_db` |
| Review | Đánh giá từ khách đã thanh toán, quyền sửa/xóa và thống kê điểm | `review_db` |
| Payment | Giao dịch, phương thức, trạng thái và mã tham chiếu của cổng thanh toán | `payment_db` |

Database có thể dùng chung một PostgreSQL server trong Compose, nhưng mỗi service chỉ được cấp quyền vào database của mình. Không tạo foreign key xuyên database; dùng ID và API để trao đổi giữa các miền dữ liệu. `order_items` lưu bản chụp tên và đơn giá để lịch sử đơn hàng không đổi khi Catalog cập nhật sản phẩm.

## Luồng checkout và thanh toán

1. Trình duyệt gửi yêu cầu checkout qua Nginx đến Order Service.
2. Order Service đọc giỏ từ Cart Service, lấy giá hiện tại và lưu đơn cùng bản chụp sản phẩm ở trạng thái `CHECKOUT_PENDING` trước khi gọi giữ kho. Unique key theo khách hàng chống tạo đơn lặp.
3. Order gọi `POST /internal/stock/reservations` ở Catalog với `order_id`. Chỉ chuyển sang `PENDING_PAYMENT` khi Catalog xác nhận đúng reservation `RESERVED`; timeout để lại `CHECKOUT_PENDING` cho retry cùng key. Các lời gọi giữa service dùng HTTP nội bộ, không đi vòng qua Nginx.
4. Client gọi `POST /orders/{order_id}/pay` với outcome demo. Order lưu `PAYMENT_PENDING` và outcome, gọi `POST /internal/payments` với số tiền/currency đã lưu và UUID đơn làm idempotency key. Payment ghi giao dịch của mình và trả kết quả đồng bộ `SUCCEEDED`/`FAILED`.
5. Order kiểm tra dữ liệu phản hồi rồi lưu payment ID, kết quả và trạng thái `PAYMENT_CONFIRMING` hoặc `PAYMENT_RELEASING`. Order gọi `POST /internal/stock/reservations/{order_id}/commit` khi thành công hoặc `/release` khi thất bại. Chỉ chuyển sang `PAID`/`PAYMENT_FAILED` sau khi Catalog xác nhận. Nếu timeout, retry `/pay` cùng outcome tiếp tục từ trạng thái đã lưu. API hủy trước thanh toán dùng `CANCEL_PENDING` → `CANCELLED` tương tự.
6. Khách có thể gửi `POST /reviews` cho sản phẩm đã thanh toán. Review kiểm tra Catalog, gọi API nội bộ Order để xác minh customer/product có đơn `PAID` với kết quả `SUCCEEDED` và payment ID, rồi mới lưu đánh giá và order ID bằng chứng trong DB riêng. HTTP 200 của API xác minh chỉ có ý nghĩa khi `eligible` đúng và reference hợp lệ.

Mỗi customer/product có tối đa một review đang lưu, rating nguyên 1–5. Chủ đánh giá sửa/xóa; admin có quyền xóa kiểm duyệt. Điểm trung bình tính từ `COUNT`/`SUM` tại Review DB, không cập nhật chéo vào Catalog. Các ID product/customer/order là tham chiếu logic, không phải foreign key xuyên database; order ID chứng minh mua hàng không trả qua API Review công khai. Đọc/sửa/xóa review đã có không phụ thuộc vào Catalog/Order đang hoạt động.

Các lời gọi giữ/chốt/nhả tồn kho và tạo payment cần idempotency key để retry không giữ hàng hoặc ghi giao dịch hai lần. Vì mỗi service có database riêng, luồng này không dùng một transaction SQL chung; Order điều phối trạng thái và xử lý bù khi một bước thất bại.

## Luồng truy cập và bảo mật

- Nginx là cổng vào công khai; API nội bộ giữa các service chỉ khả dụng trong Docker network.
- Auth đã có đăng ký, đăng nhập và `/auth/me`, lưu mật khẩu băm Argon2id. Đăng ký công khai chỉ tạo customer; admin được người vận hành tạo bằng CLI.
- Mỗi service dùng package `backend/shared/security` xác minh bearer JWT HS256: chữ ký, subject UUID, role, thời hạn, issuer và audience. Cart/Order/đọc Payment lấy người dùng từ subject; Product chỉ cho admin sửa dữ liệu. `X-User-ID` và `X-Role` không quyết định danh tính hoặc quyền.
- Order đọc giỏ qua `/internal/carts/{customer_id}` với UUID đã xác minh. Các route Cart nội bộ, Product `/internal/stock/*` và Payment `/internal/payments` đều yêu cầu `X-Internal-Token`; JWT admin không cấp quyền gọi nội bộ.
- Review tạo đánh giá từ UUID trong JWT và hỏi Order qua `/internal/orders/purchase-eligibility` bằng token nội bộ; không nhận customer ID hoặc order reference tự gán từ client. Đơn đang xác nhận kho/thanh toán chưa cấp quyền đánh giá.
- Payment hiện chỉ mô phỏng, không nhận/lưu dữ liệu thẻ hoặc gọi provider. Khi tích hợp cổng thật cần thay outcome demo bằng giao dịch và webhook được xác thực.
- Không công khai cổng PostgreSQL hoặc các route `/internal/...` ra Internet.

JWT dùng khóa HS256 chung để đồ án dễ cấu hình; service xác minh vẫn giữ khóa ký nên chưa cách ly quyền phát token. Access token mặc định 30 phút, có session ID và kiểm tra thu hồi qua Auth introspection; đổi mật khẩu/logout vô hiệu phiên cũ. Chưa có refresh-token flow. Khi Auth không trả lời, route được bảo vệ fail closed; đây cũng là dependency cần giám sát. Hướng triển khai lớn hơn là khóa bất đối xứng/JWKS và chính sách cache thu hồi có thời hạn.

Compose local chỉ publish gateway ở localhost:8080. Cloud thêm Caddy HTTPS phía trước; backend/database không publish port host. Mỗi database có internal network riêng, service sở hữu kết nối với network đó và backend network. Prometheus truy cập `/metrics` nội bộ; Nginx không cho trình duyệt gọi `/metrics` hay `/internal/*`.

## Trạng thái hiện thực trong workspace

React/Vite ở `frontend/`, Nginx ở `gateway/`, sáu service ở `backend/services/`, mã security/telemetry chung ở `backend/shared/security/`. Catalog vẫn có đường dẫn code `product` để tương thích project. Mỗi service có PostgreSQL và Alembic riêng. ID customer/product/order là liên kết logic xuyên service, không có foreign key xuyên database.

Luồng đã có: xác thực email/Google → xác minh điện thoại → hồ sơ/địa chỉ → thêm giỏ → checkout lấy giá server và giữ kho → Payment mock → chốt/trả kho → cập nhật trạng thái → dọn đúng snapshot giỏ → đánh giá sản phẩm đã mua. Order điều phối qua HTTP; Payment trả kết quả cho lời gọi đó, chưa có callback/webhook từ provider. Payment/inventory/cleanup đều idempotent.

Order worker chạy tiến trình riêng, dùng cùng code và Order DB. Worker phục hồi các intent chưa xong, nhả hold hết hạn và retry dọn giỏ của đơn đã PAID. Checkout snapshot giá/địa chỉ/thế hệ giỏ, không lấy lại giá từ frontend khi trả tiền. Trạng thái giao hàng tách khỏi trạng thái thanh toán. Product lưu URL ảnh trong PostgreSQL; ảnh upload nằm volume backend product_media, ảnh mẫu tĩnh có thể nằm frontend. Volume ảnh dùng chung cho các replica trên cùng VM.

Monitoring dùng Prometheus/Grafana/Alertmanager, request ID truyền qua các lời gọi HTTP. Release có CI, image theo SHA/digest, migration tách riêng, backup/restore thử trước nâng cấp; offsite backup cần cấu hình S3. Xem [triển khai](cloud-deployment.md), [giám sát](monitoring.md) và [lab lỗi/chia tải](cloud-experiments.md). Chưa có cổng thanh toán thật, hoàn tiền, broker hay kiến trúc chịu mất cả VM.

## Khuyến mãi và báo cáo vận hành

Order DB bổ sung coupons/coupon_usages; đây là dữ liệu giá của đơn và được giữ trong cùng transaction với đơn, không truy cập trực tiếp database service khác. Coupon row lock giới hạn cả tổng lượt và lượt theo khách. Snapshot subtotal/discount/total cố định khi tạo đơn; chuyển PAID ghi paid_at riêng để nhóm báo cáo theo giờ Việt Nam. Revenue API chỉ dành cho admin và không tính đơn chờ, hủy hoặc thất bại. Review DB sở hữu phản hồi của cửa hàng, tách với nội dung/số sao do khách quản lý. Frontend admin gọi các API qua gateway, không tự tính tổng doanh thu từ danh sách giỏ/đơn tải về. Xem [quy tắc vận hành](admin-operations.md).
