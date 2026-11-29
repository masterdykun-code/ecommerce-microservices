# Kiến trúc project

Có sáu service. Mỗi service quản lý database riêng; service khác đọc/ghi qua API, không nối trực tiếp vào database đó. Trong Compose hiện tại, mỗi database chạy ở một container PostgreSQL riêng.

```mermaid
flowchart TB
    B[Trình duyệt React] --> N[Nginx: web và API Gateway]
    N --> A[Auth]
    N --> C[Product / Catalog]
    N --> T[Cart]
    N --> O[Order]
    N --> P[Payment]
    N --> R[Review]
    A --> DA[(auth_db)]
    C --> DC[(product_db)]
    T --> DT[(cart_db)]
    O --> DO[(order_db)]
    P --> DP[(payment_db)]
    R --> DR[(review_db)]
    T -->|Kiểm tra sản phẩm| C
    O -->|Đọc giỏ, dọn phần đã mua| T
    O -->|Giữ, chốt, nhả hoặc nhập lại kho| C
    O -->|Phiên thanh toán| P
    R -->|Xác nhận đã giao hàng| O
    R -->|Kiểm tra sản phẩm| C
    P --> V[VNPAY Sandbox]
    V -->|IPN có chữ ký| N
    W[Worker xử lý đơn] --> DO
    W -->|Tiếp tục đơn đang chờ| O
    M[Worker email] --> DO
    M -->|Lấy email đã xác thực| A
    M --> S[SMTP]
```

Hai worker dùng code/database của Order, không phải hai microservice mới. Mũi tên worker → Order thể hiện dùng lại hàm xử lý của Order; không tự gọi API public vòng qua Nginx.

## Mua hàng

1. Giỏ gọi Order lấy báo giá: giá hiện tại, giảm giá và phí ship.
2. Khi đặt đơn, Order kiểm tra lại sản phẩm và số điện thoại nhận hàng. Tên/giá/phí được lưu vào đơn.
3. Product giữ kho theo mã đơn. Yêu cầu lặp dùng lại biên nhận, không trừ thêm.
4. Payment tạo phiên VNPAY từ số tiền của đơn. Trình duyệt được chuyển sang Sandbox.
5. Payment kiểm tra chữ ký IPN, mã đơn, số tiền và kết quả từ VNPAY rồi lưu giao dịch. Trang trình duyệt trả về không có quyền xác nhận thành công.
6. Worker Order đọc kết quả, chốt hoặc nhả kho rồi cập nhật đơn. Thanh toán thành công thì Cart dọn đúng phần đã mua, giữ phần thêm sau đó.

Đơn `PAID` cần có payment ID và kết quả `SUCCEEDED`. Nếu mất kết nối, giữ trạng thái đang chờ để tiếp tục; không suy ra thất bại chỉ từ timeout. Phiên quá hạn có thể được truy vấn lại bằng QueryDr. Nếu API này lỗi và chưa có IPN, đơn vẫn cần chờ kết quả xác thực.

## Đặt lại, đổi trả và hoàn tiền

- Đơn thanh toán thất bại được đặt lại thành đơn mới. Giá/kho kiểm tra lại; `replaces_order_id` nối về đơn cũ.
- Đơn đã trả tiền có thể yêu cầu hủy khi chưa gửi hàng, hoặc yêu cầu trả trong thời hạn sau giao hàng.
- Admin duyệt. Với trả hàng, cần xác nhận đã nhận lại hàng trước khi hoàn tiền.
- Product nhập lại kho theo biên nhận cũ một lần. Admin ghi nhận khoản hoàn thủ công trên yêu cầu hủy/trả.
- Chỉ ghi `REFUNDED` sau khi admin xác nhận đã xử lý hoàn bên ngoài, có ghi chú và nhập kho thành công. Lưu người xác nhận, thời điểm, hình thức `MANUAL`; không gọi API Refund/QueryDr cho hoàn tiền.
- Giao dịch thu tiền và lịch sử đơn ban đầu được giữ nguyên. Báo cáo ghi khoản hoàn ở ngày xác nhận hoàn tiền.

## Email

Order ghi sự kiện email cùng lần cập nhật đơn. Worker riêng lấy sự kiện để gửi SMTP; việc SMTP lỗi không đảo kết quả thanh toán.

`PENDING` → `SENDING` → `SENT`; lỗi được thử lại có giới hạn rồi chuyển `DEAD`. `HELD` là email người vận hành muốn giữ lại, không gửi. Nếu tiến trình dừng sau khi SMTP nhận thư nhưng trước khi ghi `SENT`, một thư có thể được gửi lại; Message-ID được giữ ổn định để hỗ trợ kiểm tra.

## Bảo vệ dữ liệu

- Nginx chặn `/internal/*`; service gọi nhau bằng token nội bộ.
- JWT xác định khách/admin. Các header tự gán danh tính không được tin cậy.
- Auth kiểm tra phiên bị thu hồi; OTP lưu dạng băm, đổi số xác nhận qua email, không gửi SMS.
- Có khóa dòng, mã yêu cầu chống lặp và ràng buộc PostgreSQL ở các thao tác tiền/kho.
- Database không mở cổng ra Internet. Cloud dùng HTTPS phía trước Nginx.

Giới hạn hiện tại: một VM vẫn là điểm có thể dừng cả hệ thống; JWT/token nội bộ dùng khóa chung để dễ vận hành đồ án. Mock chỉ giữ cho kiểm thử, không dùng làm thanh toán public. Xem [dữ liệu](database.md), [triển khai](cloud-deployment.md) và [giám sát](monitoring.md).
