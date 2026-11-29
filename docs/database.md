# Database và quan hệ dữ liệu

Có **27 bảng nghiệp vụ** trong 6 PostgreSQL database. Mỗi database còn có `alembic_version` để biết migration đang dùng.

| Database | Bảng |
|---|---|
| `auth_db` | `users`, `auth_sessions`, `email_codes`, `auth_audit`, `phone_change_challenges` |
| `product_db` | `products`, `inventory_reservations`, `inventory_reservation_items`, `stock_adjustments`, `admin_audit`, `inventory_movements` |
| `cart_db` | `cart_items`, `cart_completions` |
| `order_db` | `orders`, `order_items`, `coupons`, `coupon_usages`, `order_events`, `admin_audit`, `notification_outbox`, `payment_reconciliations`, `return_requests` |
| `payment_db` | `payment_sessions`, `payments`, `refunds` |
| `review_db` | `reviews`, `admin_audit` |

## Quan hệ chính

Đường liền dưới đây là khóa ngoại cùng database. Đường chấm là liên kết bằng ID giữa service hoặc bằng chứng lịch sử; không phải khóa ngoại xuyên database.

```mermaid
erDiagram
    USERS ||--o{ AUTH_SESSIONS : "phiên đăng nhập"
    USERS ||..o{ ORDERS : "khách đặt"
    USERS ||..o{ CART_ITEMS : "giỏ riêng"
    PRODUCTS ||..o{ CART_ITEMS : "tham chiếu sản phẩm"
    ORDERS ||--|{ ORDER_ITEMS : "bản chụp khi đặt"
    PRODUCTS ||..o{ ORDER_ITEMS : "mã sản phẩm"
    ORDERS ||..o| INVENTORY_RESERVATIONS : "giữ kho theo đơn"
    INVENTORY_RESERVATIONS ||--|{ INVENTORY_RESERVATION_ITEMS : "số lượng giữ"
    ORDERS ||..o| CART_COMPLETIONS : "biên nhận dọn giỏ"
    ORDERS ||..o| PAYMENTS : "kết quả thu tiền"
    PAYMENT_SESSIONS ||..o| PAYMENTS : "phiên trước kết quả cuối"
    PAYMENTS ||--o| REFUNDS : "lịch sử hoàn qua cổng"
    ORDERS ||--o| RETURN_REQUESTS : "yêu cầu hủy hoặc trả"
    RETURN_REQUESTS ||..o| REFUNDS : "tham chiếu lịch sử cũ"
    COUPONS ||--o{ COUPON_USAGES : "lượt dùng"
    ORDERS ||--o| COUPON_USAGES : "giữ lượt theo đơn"
    ORDERS ||--o{ NOTIFICATION_OUTBOX : "sự kiện email"
    ORDERS ||--o{ ORDER_EVENTS : "lịch sử xử lý"
    ORDERS ||..o{ REVIEWS : "bằng chứng mua"
    PRODUCTS ||..o{ REVIEWS : "sản phẩm được đánh giá"
```

## Dữ liệu giống nhau nhưng cần giữ

- `order_items.product_name`, `unit_price` là bản chụp. Đổi tên/giá sản phẩm không làm đổi đơn cũ.
- `orders.shipping`, mã giảm giá và `shipping_fee` giữ thông tin tại lúc đặt.
- `payment_sessions` theo dõi phiên đang chờ và lưu `merchant_code` của merchant tạo phiên. Đổi merchant không làm phiên cũ chuyển sang bộ khóa mới. `payments` là kết quả thu tiền cuối. Đơn mock cũ có thể có payment mà không có phiên VNPAY.
- `orders.payment_status` phục vụ xử lý đơn. Payment vẫn sở hữu sổ giao dịch; hai bên được kiểm tra qua API.
- `cart_completions` và biên nhận kho chống trừ giỏ/trừ kho lặp. Không dọn chúng như cache.

## Ràng buộc cần biết

- SKU, email và số điện thoại đã lưu là duy nhất; một số điện thoại chưa nhập có thể là NULL.
- Giá > 0, tồn kho >= 0, số lượng dòng hàng > 0.
- Tổng đơn = tiền hàng − giảm giá + phí vận chuyển.
- Đơn `PAID` cần payment ID và kết quả `SUCCEEDED`; chỉ đơn đã thanh toán mới được giao hàng.
- Yêu cầu hoàn thủ công lưu `refund_method=MANUAL`, người xác nhận và thời điểm trong `return_requests`. Ràng buộc database yêu cầu người/thời điểm xác nhận khi chọn MANUAL. Giao dịch thu tiền giữ nguyên; bảng `refunds` chỉ còn là lịch sử provider cũ.
- Mỗi khách/sản phẩm có một đánh giá. Quyền tạo đánh giá mới cần đơn đã giao và chưa hoàn tiền.

## Phần cũ và dữ liệu tạm

`inventory_movements` và `payment_reconciliations` được giữ để đọc lịch sử/nâng cấp database cũ. API trừ kho trực tiếp và đối soát thủ công cũ đã gỡ. Bảng trống không tự động có nghĩa là bảng cần xóa.

`auth_sessions`, `email_codes`, `phone_change_challenges` được dọn khi đã hết hạn quá thời gian giữ. Mặc định giữ thêm 1 ngày; không dọn tài khoản, audit hoặc lịch sử tiền/kho. Lệnh `python scripts/auth-cleanup.py` chỉ xem trước; thêm `--apply` mới xóa dữ liệu tạm đủ điều kiện.

Migration mới chỉ thêm/backfill dữ liệu cần thiết. Đơn cũ có phí ship bằng 0 và giữ nguyên tổng tiền. Không xóa hoặc sửa các migration đã chạy; sao lưu trước khi nâng cấp.
