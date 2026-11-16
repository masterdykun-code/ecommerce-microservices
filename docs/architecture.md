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

JWT hiện dùng khóa HS256 chung để cấu hình đồ án đơn giản; các service xác minh đều giữ khóa ký nên chưa cách ly quyền phát token. Access token mặc định 30 phút, chưa có refresh/revocation. Role và trạng thái tài khoản ở các service nghiệp vụ chỉ cập nhật khi dùng token mới; xem [Auth](../backend/services/auth/README.md) về giới hạn và hướng chuyển sang public key. Compose mặc định chỉ publish gateway trên localhost:8080; backend không có cổng host. Nginx phục vụ React cùng origin, giới hạn login/register, loại header nội bộ/định danh client tự gửi và chặn `/internal/*`. HTTPS cần bổ sung khi triển khai công khai.

## Trạng thái hiện thực trong workspace

Workspace có React + Vite (`frontend/`), Nginx (`gateway/`), Auth, Product, Cart, Order, Payment demo và Review trong `backend/services/`. Compose dựng sáu API cùng sáu PostgreSQL database riêng, cộng gateway; gateway build và phục vụ web, mặc định chỉ gateway có cổng host. Luồng đã có trên giao diện: đăng ký/đăng nhập → admin tạo sản phẩm → customer thêm giỏ → checkout giữ kho → thanh toán thành công/chốt kho hoặc thất bại/trả kho → review sản phẩm đã thanh toán, cùng retry và hủy đơn chưa thanh toán. Product có danh mục và URL ảnh; dữ liệu mẫu khi backend chưa chạy được ghi nhãn và không cho mua. Chưa có tự hết hạn giữ kho, worker đối soát hoặc hoàn tiền; dọn giỏ sau mua cần thao tác rõ ràng của người dùng. Docker build API và gateway dùng context gốc. Xem [frontend](../frontend/README.md), [Review](../backend/services/review/README.md), [Gateway](../gateway/README.md) và [hướng dẫn kiểm tra checkout](checkout-verification.md).

## Khuyến mãi và báo cáo vận hành

Order DB bổ sung coupons/coupon_usages; đây là dữ liệu giá của đơn và được giữ trong cùng transaction với đơn, không truy cập trực tiếp database service khác. Coupon row lock giới hạn cả tổng lượt và lượt theo khách. Snapshot subtotal/discount/total cố định khi tạo đơn; chuyển PAID ghi paid_at riêng để nhóm báo cáo theo giờ Việt Nam. Revenue API chỉ dành cho admin và không tính đơn chờ, hủy hoặc thất bại. Review DB sở hữu phản hồi của cửa hàng, tách với nội dung/số sao do khách quản lý. Frontend admin gọi các API qua gateway, không tự tính tổng doanh thu từ danh sách giỏ/đơn tải về. Xem [quy tắc vận hành](admin-operations.md).
