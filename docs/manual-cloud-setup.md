# Các cấu hình cần bổ sung thủ công

Dùng tài liệu này để đưa bản đã kiểm thử local lên Linux Cloud VM. Các giá trị `<...>` phải được thay bằng thông tin của bạn. Không gửi mật khẩu, private key, SMTP password hoặc Twilio token vào chat/Git.

## 1. Đưa mã nguồn đã kiểm tra lên develop

Bước này lưu các thay đổi thành một commit rồi đưa commit đó lên nhánh `develop` của GitHub. Workflow kiểm thử sẽ tự chạy sau khi push; chưa triển khai ứng dụng lên VM ở bước này.

Mở Terminal trong VS Code, chọn PowerShell. Chạy từng lệnh dưới đây tại thư mục project:

```powershell
Set-Location D:\ecommerce-microservices
git branch --show-current
git status --short
```

Lệnh kiểm tra nhánh phải hiện `develop`. Nếu đang ở nhánh khác, chuyển bằng `git switch develop` trước khi tiếp tục. `git status` liệt kê file đã sửa (`M`) và file mới (`??`); đây là các thay đổi đang có trên máy, chưa được lưu thành commit.

Chọn mã nguồn, test, cấu hình mẫu và tài liệu của project bằng lệnh sau:

```powershell
git add -- .dockerignore .env.example .gitignore README.md backend frontend gateway scripts docs deploy .github compose.yml compose.cloud.yml compose.mail.yml compose.monitoring.yml compose.release.yml compose.resources.yml tests
git diff --cached --stat
git diff --cached --name-only
```

Hai lệnh `git diff --cached` chỉ xem những file sẽ có trong commit. File `.env.example` là mẫu cấu hình được đưa lên Git; `.env` thật, `.env.release`, `.deploy/`, `.tools/`, `backups/`, `results/` và thiết lập IDE cá nhân không nằm trong lựa chọn này. Các thư mục dữ liệu/secrets cũng được `.gitignore` loại trừ.

Sau khi kiểm tra danh sách, lưu và gửi lên GitHub:

```powershell
git commit -m "feat: complete identity, checkout recovery and cloud operations"
git push origin develop
git status --short
```

`git commit` lưu một mốc mã nguồn trên máy; `git push origin develop` đưa mốc đó lên GitHub đúng nhánh develop. Lệnh này không cập nhật nhánh main hoặc duy. Nếu không có thay đổi mới, Git có thể báo `nothing to commit` hoặc `Everything up-to-date`; không cần tạo lại commit. File IDE như `.vscode/` có thể vẫn xuất hiện trong status vì được để lại trên máy.

Kiểm tra trên trình duyệt:

1. Mở [mã nguồn nhánh develop](https://github.com/masterdykun-code/ecommerce-microservices/tree/develop), xem commit mới nhất và các file `.github/workflows/ci.yml`, `publish.yml`, `deploy.yml`.
2. Mở [GitHub Actions](https://github.com/masterdykun-code/ecommerce-microservices/actions), chọn workflow **Validate ecommerce** của commit vừa push. Chờ hoàn tất; dấu tích xanh mới là kiểm thử thành công. Push thành công chưa có nghĩa là CI đã qua.
3. Khi CI qua, mới thực hiện phần publish/deploy ở mục 5 sau khi đã điền VM và các thông tin bắt buộc.

Nếu push yêu cầu đăng nhập, hoàn tất đăng nhập GitHub qua cửa sổ trình duyệt/Git Credential Manager. Không nhập token vào mã nguồn hoặc gửi token trong chat.

## 2. VM, DNS và tường lửa

| Vị trí | Nội dung cần bổ sung | Cách kiểm tra |
|---|---|---|
| Nhà cung cấp cloud | Một Linux VM, ghi lại region, số vCPU, RAM, dung lượng và chi phí thực tế | `docker info`, `free -h`, `df -h` trên VM |
| DNS của tên miền | Bản ghi A cho `<shop-domain>` trỏ tới public IPv4 của VM; chỉ thêm AAAA nếu IPv6 hoạt động | `nslookup <shop-domain>` |
| Security group/firewall | Mở 80/443; giới hạn SSH tới địa chỉ quản trị hoặc runner phù hợp. Giữ 5432, 8000–8006, 3000, 9090, 9093 kín | Kiểm tra từ máy bên ngoài VM |
| VM | Docker Engine và Compose plugin **>= 2.24.4**, Python 3, Git; tài khoản triển khai ví dụ `ecommerce` | `docker version`, `docker compose version`, `python3 --version` |
| VM | Clone nhánh develop vào `/opt/ecommerce-microservices`; user triển khai có quyền thư mục và Docker | `git branch --show-current`, `docker ps` dưới đúng user |

Quyền Docker cho phép quản lý toàn bộ host; dùng tài khoản triển khai riêng. Khởi đầu có thể chọn 4 vCPU/8 GiB để có chỗ cho 6 PostgreSQL và monitoring; đây là cấu hình để thử nghiệm, phải điều chỉnh theo số đo VM của bạn. `compose.resources.yml` đặt giới hạn từng container, không đặt trước tổng tài nguyên host.

```sh
git clone --branch develop https://github.com/masterdykun-code/ecommerce-microservices.git /opt/ecommerce-microservices
cd /opt/ecommerce-microservices
python3 scripts/configure-secrets.py --init
chmod 600 .env
```

Chỉ dùng `--init` cho bản cài mới. Với database hiện có, giữ đúng `.env` cũ; thay riêng mật khẩu trong file không tự đổi mật khẩu role PostgreSQL.

## 3. Nội dung điền trong .env trên VM

Mở `/opt/ecommerce-microservices/.env` bằng editor trên VM, điền các khóa sau. Script tạo secrets đã sinh JWT, token nội bộ, 6 mật khẩu DB và mật khẩu Grafana; giữ các giá trị ngẫu nhiên này.

| Khóa | Nội dung/ ví dụ cần điền |
|---|---|
| `DOMAIN` | `shop.example.com`, chỉ hostname, không có `https://` hoặc đường dẫn |
| `ACME_EMAIL` | Email thật nhận thông báo chứng chỉ |
| `GOOGLE_CLIENT_ID` | Client ID OAuth Web hiện có dạng `...apps.googleusercontent.com` |
| `APP_ENV` | `production` trên VM; cloud overlay cũng bắt buộc giá trị này |
| `AUTH_COOKIE_SECURE` | `true`; cloud overlay cũng bật cookie Secure |
| `SMTP_HOST`, `SMTP_PORT` | Host nhà cung cấp và port TLS, ví dụ `smtp.example.com`, `587` |
| `SMTP_FROM` | Địa chỉ gửi đã được nhà cung cấp cho phép |
| `SMTP_USERNAME`, `SMTP_PASSWORD` | Tài khoản và app password/API SMTP credential, điền trực tiếp vào file |
| `SMTP_STARTTLS`, `SMTP_SSL` | Port 587 thường là `true`/`false`; port 465 thường là `false`/`true`; theo hướng dẫn nhà cung cấp |
| `SMS_BACKEND` | `twilio` khi công khai ứng dụng |
| `TWILIO_ACCOUNT_SID` | SID tài khoản, bắt đầu `AC...` |
| `TWILIO_AUTH_TOKEN` | Token bí mật của tài khoản Twilio |
| `TWILIO_VERIFY_SERVICE_SID` | Verify Service SID, bắt đầu `VA...`; tạo trong Twilio Verify |
| `EMAIL_VERIFICATION_REQUIRED`, `REQUIRE_VERIFIED_PHONE` | Giữ `true` |
| `GRAFANA_ADMIN_PASSWORD` | Giá trị ngẫu nhiên tối thiểu 24 ký tự do script sinh; đăng nhập Grafana bằng user `admin` |
| `BACKEND_SUBNET` | Mặc định `172.30.10.0/24`; đổi nếu trùng VPC/VPN/network Docker khác |
| `GATEWAY_BIND_ADDRESS` | Giữ `127.0.0.1`; Caddy dùng mạng container để truy cập gateway |
| `BACKUP_S3_URI` | Điền sau khi có bucket, ví dụ `s3://my-course-private-backups/ecommerce` |

Local hiện dùng Mailpit và SMS local. Không dùng `compose.mail.yml` trên VM công khai. `preflight --cloud` sẽ chặn cấu hình email/SMS local; cần đăng ký SMTP và Twilio thật trước khi bật checkout công khai. Tài khoản Twilio trial có thể chỉ gửi tới số đã xác minh, tùy chính sách tài khoản.

Trong Google Cloud Console → APIs & Services → Credentials → OAuth 2.0 Client IDs → Web client:

- Authorized JavaScript origins: thêm `https://<shop-domain>`. Local dùng `http://localhost:8080`; thêm `http://localhost:5173` nếu chạy Vite trực tiếp.
- Luồng hiện tại dùng Google Identity Services ID token, không dùng authorization-code redirect. Không thêm một callback URL giả vào Authorized redirect URIs.
- Cấu hình consent screen/test users nếu ứng dụng còn ở chế độ thử nghiệm. Kiểm tra đăng nhập bằng một tài khoản Google thật trên domain sau triển khai.

## 4. GitHub Actions và SSH

Tại GitHub repo → Settings → Environments, tạo environment **production**. Nếu gói GitHub hỗ trợ, đặt required reviewer và giới hạn deployment branch `develop`. Các workflow publish/deploy đã kiểm tra CI thành công đúng commit trên `develop`.

Trong environment production → Variables và Secrets:

| Loại | Tên | Nội dung |
|---|---|---|
| Variable | `VM_HOST` | Public IP hoặc SSH hostname của VM |
| Variable | `VM_USER` | Ví dụ `ecommerce` |
| Variable | `VM_PORT` | `22` hoặc port SSH thực tế |
| Variable | `DEPLOY_PATH` | `/opt/ecommerce-microservices` |
| Secret | `VM_SSH_KEY` | Toàn bộ private key của một key triển khai riêng; public key tương ứng thêm vào `~ecommerce/.ssh/authorized_keys` trên VM |
| Secret | `VM_KNOWN_HOSTS` | Dòng known_hosts của đúng VM và port; xác minh fingerprint qua console của nhà cung cấp/trên VM trước khi lưu |

Không dùng `StrictHostKeyChecking=no`. Có thể lấy dòng bằng `ssh-keyscan`, nhưng phải đối chiếu fingerprint độc lập trước khi tin kết quả. Với SSH port khác 22, known_hosts cần dạng `[host]:port`.

VM cần quyền đọc repo và image GHCR. Nếu repo/image private, cài deploy key chỉ đọc cho Git và đăng nhập GHCR bằng credential có `read:packages` (nhập bằng `docker login ghcr.io --username <user> --password-stdin`). Không dùng token cá nhân trong file workflow hoặc `.env.example`. Hoặc đổi visibility các package GHCR thành public nếu project cho phép; repository public không tự làm mọi package public.

## 5. Phát hành và rollback

Sau khi commit đã lên develop:

1. Chờ workflow **Validate ecommerce** thành công trên commit đó.
2. Actions → **Publish reviewed container images** → Run workflow → chọn develop. Workflow tạo 7 image gắn full commit SHA và yêu cầu CI của chính SHA đó đã qua.
3. Actions → **Deploy reviewed release to Linux VM** → chọn develop → điền full SHA 40 ký tự vừa publish. Hoàn tất bước review environment nếu đã cấu hình.

Trên VM có thể chạy trực tiếp cùng quy trình:

```sh
cd /opt/ecommerce-microservices
python3 scripts/release.py deploy --tag <full-commit-sha> --prefix ghcr.io/masterdykun-code/ecommerce-microservices
```

Release pull image trước khi dừng ứng dụng, chốt digest vào `.deploy/images.json`, sao lưu đồng bộ 6 DB + ảnh, restore thử, chạy Alembic một lần mỗi service, rồi bật ứng dụng và kiểm tra HTTPS/metrics. `.env.release` giữ SHA/prefix; `.deploy/release-state.json` giữ bản hiện tại, bản trước và vị trí backup. Giữ các file này trên VM, không commit.

Nếu thất bại sau khi bắt đầu bảo trì, script giữ các API/gateway/worker dừng để người quản trị kiểm tra migration và snapshot. Không tự downgrade schema. Khi lỗi xảy ra trước bảo trì, cấu hình release trước được giữ lại. Lock `.deploy/operations.lock` ngăn deploy và backup tự động chạy chồng; nếu máy mất điện làm lock còn sót, chỉ xóa lock sau khi đã xác nhận không còn tiến trình đang chạy.

Rollback image chỉ khi đã đọc migration và xác nhận bản trước chạy được trên schema hiện tại:

```sh
python3 scripts/release.py rollback --schema-compatible
```

Nếu schema không tương thích, dùng quy trình khôi phục cả snapshot trong [cloud-deployment.md](cloud-deployment.md). Các thay đổi dữ liệu sau thời điểm snapshot có thể mất khi phục hồi; phải chọn thời điểm và thông báo bảo trì phù hợp. Single VM này có khoảng dừng triển khai, chưa có rolling deployment qua nhiều host.

## 6. Monitoring và cảnh báo ngoài hệ thống

Grafana/Prometheus/Alertmanager chỉ bind localhost. Từ máy cá nhân:

```sh
ssh -L 3000:127.0.0.1:3000 -L 9090:127.0.0.1:9090 -L 9093:127.0.0.1:9093 <user>@<vm>
```

Mở `http://localhost:3000`, user `admin`, mật khẩu tại `.env` của VM. Dashboard **Commerce Cloud Operations** được provision sẵn. Mật khẩu env chỉ khởi tạo user ở lần đầu; nếu volume Grafana đã tồn tại, đổi password qua UI/CLI Grafana theo tài liệu chính thức.

Alertmanager hiện lưu/hiển thị alert tại UI, receiver mặc định không gửi ra ngoài. Muốn gửi đến dịch vụ webhook, tạo file riêng `/opt/ecommerce-microservices/.deploy/alertmanager.yml`:

```yaml
global:
  resolve_timeout: 5m
route:
  receiver: operations
  group_by: [alertname, job]
  group_wait: 30s
  group_interval: 5m
  repeat_interval: 4h
receivers:
  - name: operations
    webhook_configs:
      - url: https://<your-compatible-alert-webhook>
        send_resolved: true
```

Điền URL nhận Alertmanager JSON thật (không dùng trực tiếp một Slack incoming webhook không tương thích schema), thêm `.env` dòng `ALERTMANAGER_CONFIG=./.deploy/alertmanager.yml`, sau đó recreate Alertmanager với đúng tập compose của release. Không commit file có credential trong URL.

Chỉ trên Linux VM, thêm `COMPOSE_PROFILES=host-metrics` vào `.env` để bật node-exporter. Nó đọc root filesystem host ở chế độ read-only để đo CPU/RAM/disk; Docker Desktop local không dùng profile này. Node-exporter là target tùy chọn, DOWN ở local không làm smoke check thất bại.

## 7. S3 và lịch sao lưu

| Vị trí | Nội dung cần bổ sung |
|---|---|
| Cloud storage | Tạo bucket riêng tư, bật encryption và versioning; đặt lifecycle giữ nhiều thế hệ, ví dụ 30 ngày theo nhu cầu môn học |
| IAM/VM | Gắn instance role hoặc AWS profile chỉ có quyền cần thiết cho bucket/prefix; cài AWS CLI. Không lưu AWS keys trong repo |
| `.env` | `BACKUP_S3_URI=s3://<private-bucket>/<project-prefix>` |
| `/etc/systemd/system/commerce-backup.service` sau khi copy template | Sửa `User`, `WorkingDirectory`, `EnvironmentFile`, đường dẫn Python nếu khác `/opt/ecommerce-microservices` và `/usr/bin/python3`; giữ file trong repo nguyên trạng |
| `deploy/systemd/commerce-backup.timer` | Mặc định 03:00 giờ Việt Nam mỗi ngày, trễ ngẫu nhiên tối đa 5 phút; đổi theo khung bảo trì của bạn |

Service timer dùng đủ compose cloud/resources/monitoring/release và digest đã lưu. Chỉ bật sau release đầu tiên thành công. File `.env` cũng được systemd đọc; dùng cú pháp `KEY=value`, không thêm `export`, không đặt secrets chứa xuống dòng.

```sh
cd /opt/ecommerce-microservices
aws sts get-caller-identity
# Dùng cấu hình release đang chạy, gồm .env.release và .deploy/images.json.
export COMPOSE_FILE=compose.yml:compose.cloud.yml:compose.resources.yml:compose.monitoring.yml:compose.release.yml:.deploy/images.json
export COMPOSE_ENV_FILES=.env,.env.release
python3 scripts/backup-offsite.py --upload --destination s3://<private-bucket>/<prefix>
sudo cp deploy/systemd/commerce-backup.service deploy/systemd/commerce-backup.timer /etc/systemd/system/
sudo systemctl edit --full commerce-backup.service
# Sửa user/path nếu cần rồi lưu.
sudo systemctl daemon-reload
sudo systemctl enable --now commerce-backup.timer
systemctl list-timers commerce-backup.timer
```

`--upload` kiểm tra đích và AWS identity trước bảo trì, chụp/verify snapshot rồi chỉ upload 6 dump, ảnh và manifest với SSE AES256. Không upload `.env`. Script không xóa backup cũ hay tự kiểm chứng bản remote; tải một snapshot từ S3 về nơi riêng và chạy `scripts/backups.py verify <directory>` định kỳ. IAM cần quyền list/put/get phù hợp để upload và restore, cùng quyền KMS nếu bạn chọn SSE-KMS thay cho cấu hình mặc định. Giữ bản `.env` được mã hóa ở nơi quản trị riêng.

## 8. Bằng chứng cần chụp khi báo cáo

- Domain HTTPS hợp lệ, Google login thật, email và SMS đến thiết bị thử.
- GitHub CI/publish/deploy thành công cùng một SHA; `.deploy/release-state.json` khớp SHA đó.
- Sơ đồ mạng, `docker compose ps`, dashboard RPS/p95/5xx/RAM/CPU và trạng thái worker.
- Chạy lab theo [cloud-experiments.md](cloud-experiments.md), trình bày cả trạng thái đơn, payment, tồn kho và giỏ trong PostgreSQL.
- Snapshot được tải lại từ S3 và restore thử; ghi thời gian sao lưu/khôi phục thực tế, không dùng thời gian từ máy khác để kết luận SLA của VM.
