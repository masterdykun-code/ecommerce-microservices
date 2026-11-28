# Giám sát ứng dụng và worker

## Chạy tại máy local

Giữ nguyên `.env` hiện có. File này đã có mật khẩu Grafana ngẫu nhiên sau lần bổ sung giám sát. Với bản clone mới, `python scripts/configure-secrets.py --init` sinh mật khẩu cùng các secrets khác.

```sh
docker compose -f compose.yml -f compose.resources.yml -f compose.monitoring.yml up -d --build --wait --wait-timeout 240
python scripts/check-stack.py --monitoring
```

| Công cụ | URL local | Nội dung |
|---|---|---|
| Cửa hàng/Nginx | http://localhost:8080 | Frontend và API |
| Grafana | http://localhost:3000 | User `admin`; mật khẩu `GRAFANA_ADMIN_PASSWORD` trong `.env` |
| Prometheus | http://localhost:9090 | Targets, PromQL và rules |
| Alertmanager | http://localhost:9093 | Alert đang hoạt động; chưa gửi thông báo ngoài nếu chưa cấu hình receiver |

Stack kèm giám sát có 18 container khi bật cả notification-worker, không gồm Mailpit. Email dùng SMTP trong `.env`; chỉ thêm `compose.mail.yml` khi chủ động thử hộp thư nội bộ, vì overlay này thay cấu hình SMTP thật.

Dashboard `Commerce Cloud Operations` được provision từ `deploy/monitoring/grafana/`. Datasource `commerce-prometheus` trỏ Prometheus nội bộ. Không mở các cổng giám sát ra Internet; trên VM truy cập qua SSH tunnel.

## Metrics và cách đọc

Cả 6 FastAPI có `/metrics` nội bộ; Nginx chặn đường dẫn này từ bên ngoài. Prometheus dùng DNS service discovery, scrape riêng từng IP replica mỗi 10 giây. Không mount Docker socket. Worker expose metrics nội bộ ở port 8001.

- `commerce_http_requests_total`: số request hoàn thành theo service, method, route mẫu và status. HTTP 200 của thanh toán thất bại vẫn được ghi là 200; phải đối chiếu `Order.status`/`Payment.status` để biết kết quả nghiệp vụ.
- `commerce_http_request_duration_seconds`: histogram latency; dashboard tính p95, không dùng trung bình thay cho p95.
- `process_resident_memory_bytes` và `process_cpu_seconds_total`: RAM/CPU **tiến trình Python**, không phải toàn bộ tài nguyên container. Đo container bằng `docker stats`; profile Linux `host-metrics` bổ sung số liệu host.
- `commerce_order_recovery_pending`: số đơn cần phục hồi, gồm intent chưa xong, hold hết hạn và PAID còn chờ dọn giỏ.
- `commerce_order_oldest_pending_seconds`: thời gian từ lần cập nhật gần nhất của đơn phục hồi cũ nhất. Đây không phải thời gian tạo đơn ban đầu.
- `commerce_worker_last_progress_timestamp_seconds`: worker cập nhật giữa từng job và khi nghỉ; một batch lớn không làm heartbeat cũ chỉ vì có nhiều job.
- `commerce_worker_attempts_total`: lượt complete/pending/error. PAID nhưng giỏ còn PENDING chưa được tính hoàn tất.

Worker retry có backoff 5, 10, 20… tối đa 300 giây trong bộ nhớ, giới hạn 10.000 mục. Các đơn chưa tới hạn được loại trước khi chọn batch 100, tránh che mất đơn mới. Intent nằm trong PostgreSQL nên restart không làm mất việc; lịch backoff được tạo lại sau restart. Chưa có hàng đợi broker/DLQ hoặc nhiều worker phân phối công việc.

`/health` kiểm tra database của service; health của Docker và nghiệp vụ là hai lớp kiểm tra khác nhau. Docker Compose không tự restart chỉ vì health chuyển unhealthy; restart policy xử lý khi tiến trình thoát. Cần xem alert/log để xử lý service bị treo.

## Request ID và log

Nginx sinh `X-Request-ID`, backend giữ và truyền cùng ID trong HTTP nội bộ, kể cả Auth introspection. Mỗi job worker có một ID riêng. Backend log JSON chứa service, route mẫu, method, status, duration và ID; không ghi body, token, mã OTP hoặc query string. Uvicorn access log trong image đã tắt để tránh log URL có dữ liệu người dùng.

```sh
docker compose logs --since=5m gateway order-service payment-service product-service cart-service
```

Dùng ID từ response để tìm một luồng. Log được rotate 10 MiB × 3 file mỗi container. Chưa có Loki/ELK hoặc distributed tracing collector; request ID giúp nối log, không tạo trace waterfall đầy đủ.

## Cảnh báo và lưu trữ

`deploy/monitoring/alerts.yml` có 5 rule: service không khả dụng, tỷ lệ 5xx cao, backlog phục hồi quá lâu, truy vấn metrics database lỗi và worker ngừng tiến triển. File `alert-tests.yml` kiểm 8 tình huống bằng promtool, gồm mất hẳn DNS target và trường hợp còn một replica khỏe. Rules cần giữ điều kiện trong 1–2 phút để hạn chế báo động ngắn khi khởi động. Maintenance có thể tạo alert; đặt silence có thời hạn nếu đã cấu hình kênh thông báo thật.

Prometheus giữ tối đa 7 ngày/1 GB time series. Named volume giữ dashboard storage, metrics và alert state qua recreate. Vì cùng VM với ứng dụng, giám sát này cũng dừng nếu VM mất; muốn phát hiện VM mất hoàn toàn cần uptime monitor/notification ngoài VM.

Kiểm tra cấu hình bằng `docker compose -f compose.yml -f compose.monitoring.yml exec -T prometheus promtool check config /etc/prometheus/prometheus.yml`. Phiên bản đã chọn theo [Prometheus releases](https://prometheus.io/download/) và [Grafana releases](https://github.com/grafana/grafana/releases); cập nhật có kiểm thử khi bản vá mới xuất hiện.


Email giao dịch: Order cung cấp `commerce_notification_outbox{state="DEAD"}` để đếm email cần xử lý và `commerce_notification_oldest_pending_seconds` để theo dõi hàng đợi chậm. SMTP worker có healthcheck riêng. Thư cũ được giữ bằng trạng thái HELD trước khi bật gửi sự kiện mới; HELD không tính là thư chờ gửi. Lỗi gửi thư không làm sai trạng thái tiền/đơn.
