# Triển khai Linux VM và khôi phục dữ liệu

## Chuẩn bị máy và thông tin bên ngoài

Làm lần lượt theo [các cấu hình thủ công](manual-cloud-setup.md): VM/DNS, `.env`, Google origins, SMTP, GitHub Environment/SSH và registry. Dùng Compose plugin từ 2.24.4 để hỗ trợ `!reset` trong release override. Không công khai cổng PostgreSQL/backend hoặc dùng `compose.debug.yml` trên Internet.

Cloud dùng Caddy ở 80/443 → Nginx → các service. Caddy cấp/gia hạn chứng chỉ, chuyển HTTP sang HTTPS và lưu chứng chỉ trong volume `caddy_data`. Cloud override bật cookie Secure và APP_ENV production; Nginx chỉ tin header IP/giao thức của peer trong subnet backend đã cấu hình. Không tin trực tiếp header proxy từ Internet. Nếu thêm CDN/load balancer bên ngoài Caddy, cần cấu hình chuỗi trusted proxy theo hạ tầng mới.

## Phát hành theo phiên bản

GitHub CI chạy backend, shared security, frontend unit/build, Nginx/HTTP, Playwright, stack PostgreSQL/monitoring và backup/restore thử. Publish thủ công trên develop chỉ được phép khi CI đúng SHA đã qua. Deploy thủ công kiểm tra cả CI và publish của SHA đó, dùng SSH kiểm tra host key và environment production.

```sh
cd /opt/ecommerce-microservices
python3 scripts/release.py deploy --tag <full-commit-sha> --prefix ghcr.io/masterdykun-code/ecommerce-microservices
```

Script dùng `compose.yml`, `compose.cloud.yml`, `compose.resources.yml`, `compose.monitoring.yml`, `compose.release.yml` và digest trong `.deploy/images.json`. Trình tự:

1. Preflight cấu hình công khai và pull image trước downtime.
2. Chốt digest 7 image ứng dụng; worker dùng cùng image với Order.
3. Dừng writers, chụp đồng bộ 6 PostgreSQL và ảnh; khôi phục thử vào database tạm.
4. Alembic `upgrade head` một lần cho mỗi service bằng image sắp chạy. API release không tự chạy migration khi replica khởi động.
5. Bật stack, chờ health, kiểm tra HTTPS public, dữ liệu sản phẩm, route nội bộ bị chặn và 7 metric jobs.
6. Lưu SHA, digest, bản trước và vị trí snapshot vào `.deploy/release-state.json`.

Không tự rollback schema khi lỗi; nếu lỗi sau bước bảo trì, API/gateway/worker được giữ dừng để xem xét. Rollback image chỉ dùng `python3 scripts/release.py rollback --schema-compatible` khi đã xác nhận schema tương thích. Không dùng `down -v` trên dữ liệu cần giữ.

Mỗi API có mạng database riêng `internal: true` và mạng backend để HTTP. Database không ở chung backend network. CPU/RAM/pids trong `compose.resources.yml` giới hạn từng container. Python API chạy nonroot, bỏ capability, bật no-new-privileges; PostgreSQL giữ các quyền cần để khởi tạo volume. Log container rotate 10 MiB × 3; cấu hình monitoring nằm trong [monitoring.md](monitoring.md).

## Sao lưu và phục hồi thử

Trên local, các lệnh dưới dùng Compose mặc định. Trên VM release phải giữ đúng compose files và env release, như ví dụ export trong [hướng dẫn thủ công](manual-cloud-setup.md#7-s3-và-lịch-sao-lưu).

```sh
python3 scripts/backups.py backup backups/before-upgrade --maintenance
python3 scripts/backups.py verify backups/before-upgrade
```

Snapshot gồm sáu dump PostgreSQL custom, archive ảnh và manifest SHA-256/số dòng. Backup dừng writers để các database cùng một thời điểm nghiệp vụ; đây là khoảng bảo trì, không phải backup online liên tục. Khi hoàn tất, script dùng `start` để giữ đúng cấu hình container đang có. Release thêm `--leave-stopped` để tiếp tục migration trong cùng bảo trì.

`verify` tạo database `restore_verify_<uuid>`, restore, đối chiếu số dòng rồi xóa đúng database tạm; không ghi vào database ứng dụng. Ảnh được kiểm checksum và đọc archive, không bung đè volume đang chạy. Snapshot chưa có manifest hoàn chỉnh không dùng để phục hồi. Với dữ liệu lớn, cần bổ sung kiểm tra nội dung nghiệp vụ sâu hơn và kế hoạch PITR/managed PostgreSQL.

`scripts/backup-offsite.py` tạo và verify snapshot, thêm `--upload` để copy S3 có encryption. `deploy/systemd/` cung cấp timer mỗi ngày, cần điền bucket/IAM và user/path trên VM. Chỉ snapshot đã verify với đúng 8 file được upload; `.env` không được upload. Script không tự xóa backup cũ. Thử tải lại bản remote và verify định kỳ; một bản sao còn trên cùng VM không bảo vệ khi mất VM.

## Khôi phục dữ liệu thật

Thao tác phục hồi ghi đè dữ liệu, cần chọn đúng snapshot và thời điểm bảo trì. Dừng gateway, edge, worker và API trước; sao lưu trạng thái hiện tại nếu còn đọc được. Chọn **cùng một snapshot** cho cả sáu service, `verify` thành công và dùng code/image tương thích với schema snapshot.

Với từng database, dùng `pg_restore --clean --if-exists --no-owner --exit-on-error -d <database>` từ dump đúng service, đúng role. Dùng stdin nhị phân qua Python/subprocess hoặc shell Linux, tránh pipe dump nhị phân qua PowerShell cũ. Khôi phục archive ảnh vào volume product_media bằng container công cụ phù hợp. Không ghép dump từ các thời điểm khác nhau.

Giữ ứng dụng dừng tới khi cả sáu database và ảnh đã được phục hồi, migration phù hợp hoàn tất. Sau đó bật API/worker/gateway/edge và xác minh đăng nhập, order/payment, tổng tiền/doanh thu, tồn kho/reservations, coupon usages, giỏ và ảnh. Phục hồi snapshot có thể mất thay đổi phát sinh sau snapshot; không tự sửa trạng thái để che dữ liệu lệch giữa service.

## Giới hạn khi báo cáo

Mô hình hiện tại phù hợp trình diễn microservices trên một VM: service/database tách quyền sở hữu, HTTP nội bộ, phục hồi intent, giới hạn tài nguyên, telemetry, CI và release. Scale hai replica Catalog trên một host chia sẻ PostgreSQL và volume ảnh; mất VM vẫn làm toàn bộ hệ thống ngừng. Chưa có autoscaling nhiều host, PostgreSQL HA/PITR, distributed tracing hoàn chỉnh hoặc broker/DLQ.

Thanh toán public dùng VNPAY Sandbox và IPN có chữ ký; hoàn tiền được ghi nhận thủ công, chưa thu/chuyển tiền Live. Ngày 29/11/2026 đã triển khai bản `2736fec` qua SSH, xác minh HTTPS, health, metrics, SMTP TLS/auth và phục hồi bản backup tải về máy cá nhân. CI/publish trên GitHub đã qua; chưa dùng workflow deploy hoặc S3. Luồng Google, nhận thư thật và giao dịch Sandbox trên domain cần thử bằng tài khoản của bạn. Xem [kết quả thực tế](implementation-verification.md) và [cấu hình còn cần kiểm tra](manual-cloud-setup.md#trạng-thái-vm-ngày-29112026).

Tài liệu kỹ thuật: [Docker Compose production](https://docs.docker.com/compose/how-tos/production/), [Caddy Automatic HTTPS](https://caddyserver.com/docs/automatic-https), [GitHub container publishing](https://docs.github.com/en/actions/tutorials/publish-packages/publish-docker-images).
