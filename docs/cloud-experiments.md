# Thử lỗi, khôi phục và chia tải

## Chạy lab có dữ liệu riêng

Build image của project local trước. Runner dùng tên image `ecommerce-microservices-<service>` do Compose tại thư mục gốc tạo ra; nếu đã đổi tên project Compose, build/tag lại các image về tên này trước khi chạy.

```sh
docker compose -f compose.yml -f compose.mail.yml build
python scripts/cloud-demo.py --stage-seconds 15
```

Windows dùng `.venv\Scripts\python.exe` nếu chưa activate môi trường. Cần Docker Engine Linux containers, cổng local 18080 còn trống và subnet `172.30.20.0/24` không bị dùng. Chạy từng lab một. Có thể đổi cổng bằng `--port 18081`. Mỗi project `commerce-lab-<random>` có 6 PostgreSQL, user/sản phẩm giả lập, volume và secrets riêng; không dùng tài khoản hay database demo của bạn.

- `--skip-load`: chỉ thử nghiệp vụ/lỗi.
- `--keep`: giữ container/volume lab để xem PostgreSQL; ghi lại project name từ `results/<project>/report.json`.
- Không dùng project name của stack chính để thao tác pause/stop/xóa volume. Runner từ chối mọi tên không khớp prefix và mã ngẫu nhiên quy định; mặc định chỉ dọn volume do chính lab này tạo.

## Các điều kiện phải đúng

| Trường hợp | Kết quả cần đối chiếu |
|---|---|
| Cart dừng khi trả kết quả thanh toán | Đơn PAID, payment SUCCEEDED chỉ một bản ghi, reservation COMMITTED, tồn kho giảm đúng 2, giỏ còn 2 khi chưa liên lạc được |
| Cart chạy lại và worker phục hồi | Cleanup APPLIED, biên nhận dọn giỏ đúng order, giỏ rỗng; payment và tồn kho không bị tác động thêm |
| Payment mock thất bại, gửi lặp và đổi outcome | PAYMENT_FAILED/FAILED, reservation RELEASED, trả đủ kho, giữ giỏ; gửi failure lặp không thêm giao dịch, đổi sang success bị 409 |
| Stock hết sau lúc thêm giỏ | Checkout 409 trước khi lưu đơn; số order, payment và reservation không tăng; stock vẫn 0 |
| Payment bị pause, không trả lời | Order trả 503 nhưng PostgreSQL giữ PAYMENT_PENDING + RESERVED, chưa có payment mới; không tự kết luận thất bại cuối cùng |
| Unpause Payment và restart Order | Intent vẫn tồn tại sau restart; retry cùng outcome tạo đúng một giao dịch, PAID/COMMITTED/APPLIED, dọn giỏ đúng một lần |

Runner đọc trực tiếp 4 database Order/Payment/Product/Cart qua `psql` để xác nhận các điều kiện, kể cả lúc API bị dừng. Số tiền của từng giao dịch đã PAID phải bằng tổng đã lưu trên order. Mọi tồn kho phải không âm. File `postgres-evidence.json` chứa dữ liệu giả lập và kết quả cuối, không chứa secrets.

## Thử tải với k6 và 1–2 replica Catalog

`tests/load/catalog.js` tăng từ 10 → 30 → 50 virtual users, mỗi mức mặc định 15 giây, nghỉ 0,1 giây giữa request và giảm tải 5 giây cuối. Kiểm tra cả response list, giá, tồn kho và request ID. Ngưỡng mục tiêu cho bài demo: HTTP lỗi <1%, business checks >99%, p95 <1.000 ms. Đây là ngưỡng kiểm thử, không phải SLA đã cam kết.

Runner chạy cùng tải với 1 và 2 replica Product/Catalog, chờ Nginx cập nhật DNS, rồi đọc counter từ từng replica để chứng minh cả hai nhận request. Không chỉ đếm container. `docker stats` được lấy **sau lượt tải**, không phải peak CPU/RAM trong toàn bộ bài thử.

Kết quả nằm trong thư mục bị Git bỏ qua `results/commerce-lab-<id>/`:

| File | Nội dung |
|---|---|
| `report.json` | Passed/failure từng nhóm, thời gian khôi phục, summary tải và số request mỗi replica |
| `request-correlation.json` | Một request ID checkout đi qua Auth, Cart, Order và Product |
| `postgres-evidence.json` | Trạng thái nghiệp vụ cuối trong các PostgreSQL lab |
| `load-1-replicas.json`, `load-2-replicas.json` | Summary k6: request count/rate, latency, errors, checks/thresholds |
| `load-1.log`, `load-2.log` | Báo cáo k6 và nguyên nhân nếu threshold không đạt |
| `resources-1.jsonl`, `resources-2.jsonl` | Docker stats sau mỗi lượt |

Hai replica trên cùng VM vẫn chia sẻ CPU, database và volume ảnh. Thêm replica có thể không giảm p95; hãy báo cáo số đo thật. Muốn kết luận năng lực phục vụ cần tải lâu hơn, dữ liệu lớn hơn, máy phát tải riêng, nhiều lần lặp và cấu hình VM cố định. Scale này chứng minh khả năng chạy nhiều instance; chưa có autoscaling hay chịu lỗi mất cả VM.

Để lấy bằng chứng trên VM, chạy lại lab với cùng phiên bản code/image và ghi thông số VM. Không đưa địa chỉ web công khai vào bài thử tải khi chưa xác định phạm vi; runner mặc định chỉ phát tải vào gateway lab nội bộ.
