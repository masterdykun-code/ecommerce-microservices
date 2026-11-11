# Kết quả kiểm tra tại workspace

Sau khi gom backend vào `backend/`, đã chạy lại thành công build, 5 unit test frontend, 7 browser test và toàn bộ 247 test backend/Gateway. Xem [bảng kiểm tra cấu trúc mới](../backend/README.md#kết-quả-kiểm-tra-sau-khi-tổ-chức-lại-thư-mục). Các số liệu bên dưới ghi lại lần triển khai frontend ban đầu; đường dẫn lệnh đã cập nhật theo cấu trúc hiện tại.

Đã chạy trên Windows với Node.js 25.8.2, Edge headless, Nginx native 1.30.6 và Python virtualenv hiện có.

| Lệnh / phạm vi | Kết quả thực tế |
|---|---|
| `npm test` trong frontend | 5 passed |
| `npm run build` trong frontend | Passed, tạo `dist/` |
| Playwright qua `pytest frontend/tests/test_browser.py -q -s` | 7 browser tests passed; pytest wrapper 1 passed, 1 skipped (biến thể direct không phục vụ web) |
| `pytest backend/services/product/tests -q` | 30 passed, gồm metadata, URL ảnh, migration bảo toàn sản phẩm cũ |
| `pytest backend/services/order/tests -q` | 78 passed, gồm phục hồi checkout theo chủ đơn và các luồng HTTP trực tiếp/qua gateway |
| `pytest gateway/tests -q` | 40 passed, gồm HTML/static/deep links và chặn API nội bộ |
| Alembic Product `upgrade head --sql` | Sinh SQL PostgreSQL thành công; không kết nối database |
| `docker compose config --quiet` | Passed; Docker CLI có cảnh báo không đọc được config người dùng |
| Docker Engine / PostgreSQL Compose | Chưa chạy được: không có named pipe `docker_engine` |

Browser kiểm tra dữ liệu thật của sáu service chạy riêng và Nginx, dùng SQLite tạm; gồm trạng thái đơn/kết quả payment, tổng tiền, tồn kho sau thành công/thất bại, request lặp và review đã mua. Chưa xác minh Docker image build, Docker DNS, PostgreSQL locking/concurrency hoặc VM Linux. Các suite Auth/Cart/Payment/Review/security độc lập không chạy lại toàn bộ trong lần thay đổi frontend; chúng tham gia bài test tích hợp HTTP.

Ảnh desktop/mobile được tạo từ ứng dụng đang chạy và kiểm tra trực quan, lưu ở `.tools/frontend-preview/desktop.png` và `mobile.png` (artifact local, không đưa vào Git/Docker). Ảnh này dùng bộ sưu tập mẫu được ghi nhãn; test mua hàng dùng dữ liệu đã seed vào database tạm. Mobile viewport 390px không tràn ngang. Các test có cảnh báo deprecation hiện hữu từ Starlette/Alembic, không có lỗi kiểm thử sau khi hoàn tất.

Các bước kiểm tra đầy đủ trên PostgreSQL và trình duyệt thủ công nằm trong [README](README.md) và [checkout-verification](../docs/checkout-verification.md).
