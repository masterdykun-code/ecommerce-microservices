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

Nếu chưa có VM/tên miền và ưu tiên miễn phí, có thể bắt đầu bằng **AWS Free plan dùng credit + một subdomain DuckDNS miễn phí**. VM là máy Ubuntu trên cloud chạy Docker; DNS gắn tên web với IP máy đó; Security Group quy định cổng nào Internet được truy cập.

Các thao tác tạo tài khoản, xác minh danh tính và tạo tài nguyên dưới đây do bạn thực hiện trong tài khoản riêng. Project trên máy chưa có kết nối tới tài khoản cloud của bạn. Chỉ cài phần mềm ở các bước Linux sau khi đã kết nối vào VM.

### 2.1. Tạo tài khoản AWS và kiểm tra credit

1. Mở [AWS Free Tier](https://aws.amazon.com/free/), bắt đầu tạo tài khoản và chọn **Free plan** nếu tài khoản được cung cấp lựa chọn này.
2. Hoàn tất xác minh theo giao diện AWS. Không gửi thông tin thanh toán, mã xác minh hoặc khóa AWS vào chat/Git.
3. Kiểm tra trang credit/chi phí của tài khoản trước khi tạo máy. Ưu đãi cho khách hàng mới hiện có 100 USD credit khởi tạo và có thể kiếm thêm tối đa 100 USD; Free plan có thời hạn tối đa 6 tháng hoặc đến khi hết credit. Ngày hết hạn của từng khoản credit cần đọc trực tiếp trong Console; ngày đó có thể khác thời hạn của account plan. Điều kiện thực tế nằm trong tài khoản của bạn, theo [AWS Free Tier FAQs](https://aws.amazon.com/free/free-tier-faqs/).
4. Giữ Free plan cho bài demo. Nếu màn hình yêu cầu chuyển Paid plan để dùng cấu hình dự kiến, chưa chuyển gói khi chưa xem lại chi phí.

**Free tier eligible không có nghĩa là VM chạy mãi miễn phí.** Máy và các tài nguyên liên quan vẫn tiêu hao credit. Xem mức giá dự kiến trong Console, chỉ bật máy trong thời gian cần làm bài và theo dõi credit. Stop máy không xóa ổ đĩa EBS; ổ đĩa vẫn có thể tiêu hao credit. Khi kết thúc môn học, sao lưu dữ liệu cần giữ trước khi dọn các tài nguyên không còn dùng.

### 2.2. Tạo một VM Ubuntu trên EC2

Mở AWS Console, tìm **EC2**, chọn Region định dùng; có thể bắt đầu ở Singapore nếu loại máy/credit của tài khoản hỗ trợ tại đó. Giữ cùng Region trong các bước sau. Vào **Instances → Launch instances** và điền:

| Mục trên AWS | Giá trị cho project |
|---|---|
| Name | `ecommerce-demo` |
| Application and OS Images | Ubuntu Server **24.04 LTS**, image chính thức của Canonical, không chọn Marketplace có phí phần mềm |
| Architecture | **64-bit x86 / x86_64**, khớp image GHCR đang build trên runner x86 |
| Instance type | **m7i-flex.large**, 2 vCPU / 8 GiB RAM, nếu Console cho dùng bằng credit trong Free plan |
| Key pair | Create new key pair → tên `ecommerce-demo-key` → RSA → `.pem`; tải file và giữ riêng trên máy |
| Network | Default VPC, subnet có Internet; **Auto-assign public IP: Enable** |
| Firewall / Security group | Create security group, ví dụ `ecommerce-demo-sg`; các rule ở bước 2.3 |
| Storage | Bắt đầu **40 GiB gp3** để chứa image Docker, 6 database và monitoring; xem chi phí ổ đĩa trong phần ước tính |
| Number of instances | **1** |

`m7i-flex.large` có 2 vCPU/8 GiB theo [thông số AWS](https://aws.amazon.com/ec2/instance-types/m7i/) và nằm trong danh sách instance eligible của ưu đãi mới ở [EC2 Free Tier](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-free-tier-usage.html). Nếu không thấy loại này ở Region/tài khoản, cần chọn lại cấu hình sau khi kiểm tra quyền và chi phí; không mặc định đổi sang gói trả tiền.

Đây là mức bắt đầu cho demo ít người dùng, chưa phải kết quả sizing trên VM thật. Chọn RAM 8 GiB vì stack có 6 PostgreSQL, 6 API, worker và monitoring; máy 1 GiB khó phù hợp với toàn bộ stack. Các container vẫn chia sẻ 2 vCPU; thử tải có thể cần thêm CPU/tối ưu. Chưa cần Load Balancer, RDS, Kubernetes hoặc NAT Gateway cho mô hình single VM này.

Xem lại cấu hình/ước tính, chọn **Launch instance**. Chờ máy Running và các status check qua. Mở phần Details, ghi lại **Instance ID**, **Region** và **Public IPv4 address**. Không dùng Private IPv4 để trỏ DNS công khai.

### 2.3. Mở đúng cổng ở Security Group

EC2 → chọn instance → tab **Security** → bấm Security Group → **Edit inbound rules**. Đặt ba rule IPv4:

| Type | Protocol / port | Source | Mục đích |
|---|---|---|---|
| SSH | TCP 22 | **My IP**, kết quả dạng `<IP-công-khai-máy-bạn>/32` | Chỉ bạn đăng nhập quản trị |
| HTTP | TCP 80 | **Anywhere-IPv4**, `0.0.0.0/0` | Chuyển HTTP sang HTTPS và xác minh chứng chỉ |
| HTTPS | TCP 443 | **Anywhere-IPv4**, `0.0.0.0/0` | Người dùng mở website HTTPS |

Với lệnh SSH tới Public IPv4 của VM, Source SSH phải cho phép **IPv4** của mạng bạn. Nếu My IP tự điền một IPv6 như `2405:.../32`, thêm một rule SSH mới với Source Custom là IPv4 của bạn `/32`; rule IPv6 không cho phép kết nối IPv4. Có thể xem IPv4 hiện tại từ PowerShell bằng:

```powershell
(Invoke-RestMethod 'https://checkip.amazonaws.com').Trim()
```

Sau khi lưu, thử `Test-NetConnection <public-ip-vm> -Port 22`; chỉ khi `TcpTestSucceeded` là True mới chuyển sang kiểm tra xác thực key. `My IP` là IP công khai của mạng bạn đang dùng, không phải IP VM hoặc địa chỉ Wi-Fi nội bộ. Khi đổi mạng/đổi IP, sửa lại rule SSH. Giữ outbound mặc định để VM tải package/image và gọi Google/SMTP/SMS. Đây là cấu hình theo [AWS Security Group rules](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/security-group-rules-reference.html).

Không thêm inbound cho PostgreSQL `5432`, API `8000–8006`, gateway debug `8080`, Grafana `3000`, Prometheus `9090`, Alertmanager `9093` hoặc Mailpit `8025`. Project để chúng ở Docker network/localhost. Trước mắt chưa cấu hình IPv6 hoặc thêm rule `::/0`.

Security Group là tường lửa tại cloud. Ubuntu còn có thể có UFW, nhưng [Docker lưu ý cổng container publish có thể đi vòng qua rule UFW](https://docs.docker.com/engine/install/ubuntu/). Giữ đúng port binding của Compose và Security Group, không chỉ dựa vào UFW.

Rule SSH `My IP` dùng để bạn thao tác từ máy cá nhân. GitHub-hosted runner có IP khác nên workflow deploy từ GitHub chưa thể SSH với rule này. Ở bước cấu hình CI/CD cần bố trí runner/đường kết nối quản trị phù hợp; không mở SSH cho toàn Internet để giải quyết tạm.

### 2.4. Kết nối vào VM từ PowerShell trên máy bạn

Giữ file `.pem` bên ngoài project, ví dụ trong Downloads hoặc thư mục SSH riêng. Thay đường dẫn bằng vị trí file thực tế và `PUBLIC_IP_VM` bằng Public IPv4 của EC2:

```powershell
$vmAddress = (Read-Host "Dan Public IPv4 address cua EC2").Trim()
if ([string]::IsNullOrWhiteSpace($vmAddress)) { throw "Chua nhap IP VM." }
$sshKeyPath = Join-Path $env:USERPROFILE 'Downloads\ecommerce-demo-key.pem'
if (-not (Test-Path -LiteralPath $sshKeyPath)) { throw "Khong tim thay file key tai $sshKeyPath" }
ssh -i "$sshKeyPath" "ubuntu@$vmAddress"
```

Dán cả khối lệnh; khi dòng đầu hỏi, nhập IP thật rồi nhấn Enter. Biến PowerShell chỉ tồn tại trong phiên terminal đang dùng; mở terminal mới cần nhập lại. Không dùng nguyên chữ `PUBLIC_IP_VM` làm địa chỉ kết nối.

Lần đầu SSH hiển thị fingerprint. Đối chiếu host key qua thông tin/console AWS trước khi chấp nhận; không tắt kiểm tra host key. Nếu SSH báo timeout, kiểm tra IP public, instance đã chạy, và rule 22 có đúng My IP hiện tại. Nếu báo `Permission denied (publickey)`, kiểm tra username `ubuntu` và đúng key pair đã chọn lúc tạo máy.

Nếu OpenSSH báo **UNPROTECTED PRIVATE KEY FILE / bad permissions**, sửa quyền của đúng file `.pem`: File Explorer → Properties → Security → Advanced → Disable inheritance, chỉ giữ quyền đọc cho tài khoản sở hữu key. Những nhóm khác, kể cả `CodexSandboxUsers`, không được có quyền đọc private key. Chỉ chỉnh file key, không thay quyền cả Downloads hoặc project. Hướng dẫn gốc: [AWS private-key permissions](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/connection-prereqs-general.html).

Khi kết nối thành công, terminal hiện prompt Ubuntu. Các lệnh bên dưới chạy **trong terminal VM**, không chạy ở PowerShell local:

```sh
cat /etc/os-release
uname -m
free -h
df -h
```

Kỳ vọng Ubuntu 24.04, `x86_64`, RAM khoảng 8 GiB và ổ đủ dung lượng. Ở đây vẫn chưa có website; mở IP bằng trình duyệt trước khi triển khai có thể chưa kết nối được.

### 2.5. Cài Docker và chuẩn bị thư mục trên VM mới

Các lệnh này dành cho **VM Ubuntu 24.04 mới**, theo [Docker Ubuntu install](https://docs.docker.com/engine/install/ubuntu/). Nếu VM đã có Docker/container đang chạy, kiểm tra trước khi thay nguồn package.

```sh
sudo apt-get update
sudo apt-get install -y ca-certificates curl git python3 nano
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
sudo tee /etc/apt/sources.list.d/docker.sources > /dev/null <<'EOF'
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: noble
Components: stable
Signed-By: /etc/apt/keyrings/docker.asc
EOF
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo systemctl enable --now docker
sudo docker version
sudo docker compose version
```

Compose phải từ **2.24.4 trở lên** để đọc release override của project. Không cài PostgreSQL, Python packages hoặc Node trực tiếp lên VM cho các service; chúng đã được đóng gói trong Docker image.

Tạo user triển khai và thư mục riêng một lần trên VM mới:

```sh
sudo adduser --disabled-password --gecos "" ecommerce
sudo usermod -aG docker ecommerce
sudo install -d -m 0755 -o ecommerce -g ecommerce /opt/ecommerce-microservices
sudo -iu ecommerce
```

Terminal sau `sudo -iu ecommerce` dùng user `ecommerce`. User này có quyền Docker, tương đương quyền quản trị host qua Docker; chỉ cấp cho tài khoản triển khai tin cậy. Chưa cấp SSH key cho user này ở bước 2; key riêng cho GitHub deploy cấu hình ở mục 4.

```sh
docker ps
git clone --branch develop https://github.com/masterdykun-code/ecommerce-microservices.git /opt/ecommerce-microservices
cd /opt/ecommerce-microservices
python3 scripts/configure-secrets.py --init
chmod 600 .env
```

`docker ps` có thể chưa có container, nhưng không được báo permission denied. `--init` chỉ dùng cho bản cài mới chưa có `.env`; với database hiện có, giữ đúng `.env` cũ. Clone lấy mã nguồn, không lấy database/ảnh upload/secrets đang có ở máy Windows. Chưa chạy `release.py` hoặc `docker compose up` cho cloud ở bước này vì còn cấu hình SMTP/SMS và domain.

### 2.6. Tạo tên web miễn phí và trỏ tới VM

Dùng [DuckDNS](https://www.duckdns.org/) để có subdomain miễn phí, ví dụ `moc-duy-demo.duckdns.org`; tên ví dụ có thể đã có người dùng, chọn một tên còn trống. Đây là subdomain của nhà cung cấp, không phải tên miền riêng bạn mua.

1. Đăng nhập DuckDNS bằng một phương thức trang đang hỗ trợ.
2. Tạo subdomain còn trống.
3. Điền **Public IPv4** của EC2 vào IP của subdomain, rồi lưu/cập nhật. Không để DuckDNS tự lấy IP mạng nhà của bạn làm IP đích.
4. Giữ token DuckDNS riêng tư. Cấu hình hiện tại dùng chứng chỉ HTTP/TLS challenge của Caddy, không cần đưa token DuckDNS vào source hoặc `.env`.
5. Trên **PowerShell local**, kiểm tra:

```powershell
nslookup moc-duy-demo.duckdns.org
Test-NetConnection PUBLIC_IP_VM -Port 22
```

Thay hostname/IP bằng giá trị thật. DNS cần trả về IP VM. Có thể phải đợi cache DNS cập nhật. Cổng 80/443 chỉ kiểm tra kết nối TCP có ý nghĩa sau khi Caddy đã chạy; mở Security Group không tự tạo web server.

EC2 public IP tự cấp có thể đổi sau Stop/Start. Với demo, cập nhật DuckDNS và `VM_HOST` sau mỗi lần IP đổi. Nếu cần IP cố định, có thể cấp Elastic IP sau khi xem chi phí; chưa cần cho bước đầu. Không thêm bản ghi IPv6/AAAA khi chưa thiết lập và kiểm tra IPv6.

Trên **VM**, mở file cấu hình bằng `nano /opt/ecommerce-microservices/.env` (cài nano nếu image chưa có) và điền vào các dòng sẵn có, không tạo khóa trùng:

```dotenv
DOMAIN=moc-duy-demo.duckdns.org
ACME_EMAIL=your-real-email@example.com
```

Thay cả hostname lẫn email bằng giá trị thật. `DOMAIN` chỉ có hostname, không có `https://` hoặc dấu `/`. Sau khi hoàn tất cấu hình còn lại và triển khai, Caddy cần DNS đúng cùng port 80/443 tới VM để cấp HTTPS; xem [Caddy HTTPS quick-start](https://caddyserver.com/docs/quick-starts/https).

### 2.7. Điều kiện hoàn thành bước 2

- Có một EC2 Running, ghi được Region/Instance ID/Public IPv4 và biết số credit còn lại.
- SSH từ máy cá nhân vào đúng VM được; Ubuntu/x86_64/RAM/disk khớp cấu hình.
- Security Group chỉ mở 22 từ My IP, 80/443 từ Internet cho phần inbound đang dùng.
- Docker/Compose chạy được, user `ecommerce` đọc repo tại `/opt/ecommerce-microservices` và đã có `.env` riêng trên VM.
- Subdomain DuckDNS trả về đúng Public IPv4; `DOMAIN`/`ACME_EMAIL` trong `.env` VM là giá trị thật.

Có thể cung cấp **Region, Public IPv4, loại máy và hostname** để kiểm tra bước tiếp theo. Không gửi file `.pem`, mã xác minh, token cloud/DuckDNS hoặc nội dung `.env`. Việc đăng nhập Google, email/SMS thật, HTTPS hoạt động và GitHub deploy sẽ được xác minh ở các mục sau.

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

### 3.1. Gmail SMTP khi chưa có dịch vụ email

Đăng nhập tài khoản Gmail sẽ gửi thư, bật 2-Step Verification tại [Google Account Security](https://myaccount.google.com/security), sau đó mở [App passwords](https://myaccount.google.com/apppasswords). Tạo mật khẩu ứng dụng riêng cho `Moc Ecommerce`. Google chỉ cung cấp tính năng này cho tài khoản đủ điều kiện có 2-Step Verification; xem [hướng dẫn Google](https://support.google.com/accounts/answer/185833). Nếu không thấy mục đó, kiểm tra điều kiện tài khoản trong hướng dẫn thay vì dùng mật khẩu đăng nhập chính.

Trên **VM**, chuyển sang user triển khai rồi mở file:

```sh
sudo -iu ecommerce
cd /opt/ecommerce-microservices
nano .env
```

Nếu terminal đã là `ecommerce`, chỉ cần hai lệnh `cd` và `nano`. File `.env` đang mở trong VS Code trên Windows không tự đồng bộ sang file trên VM.

Điền/sửa các dòng có sẵn, thay email và mật khẩu mẫu bằng giá trị thật:

```dotenv
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_FROM=your-email@gmail.com
SMTP_USERNAME=your-email@gmail.com
SMTP_PASSWORD=PASTE_GOOGLE_APP_PASSWORD_WITHOUT_SPACES
SMTP_STARTTLS=true
SMTP_SSL=false
```

App password là chuỗi 16 ký tự Google sinh; bỏ các dấu cách ngăn nhóm khi điền. Trong nano: Ctrl+O → Enter để lưu, Ctrl+X để thoát. Không đưa mật khẩu vào lệnh shell, Git hoặc chat. Gmail dùng port 587 với STARTTLS theo [tài liệu SMTP Google](https://developers.google.com/workspace/gmail/imap/imap-smtp). Giới hạn gửi thư của tài khoản vẫn áp dụng; không dùng tài khoản này để gửi hàng loạt ngoài phạm vi đồ án.

### 3.2. Twilio Verify khi muốn SMS thật

Tạo tài khoản tại [Twilio](https://www.twilio.com/try-twilio), hoàn tất xác minh theo Console, rồi mở sản phẩm **Verify**. Theo [Verify quickstarts](https://www.twilio.com/docs/verify/quickstarts), tạo Verify Service, ví dụ tên `Moc Ecommerce`, chọn SMS và lấy **Service SID bắt đầu VA**. Ở phần account credentials lấy **Account SID bắt đầu AC** và **Auth Token**.

Với trial, cần xác minh số nhận thuộc quyền kiểm soát của bạn trong Console trước khi gửi OTP; xem [Try out Verify](https://www.twilio.com/docs/usage/trials/try-out-verify). Với số Việt Nam, kiểm tra **Verify → Settings → Geo permissions → Vietnam** và điều kiện áp dụng cho trial/tài khoản của bạn. Số đích dùng dạng E.164, ví dụ `+84901234567`. Không đảm bảo mọi số/quốc gia đều gửi được chỉ vì đã tạo tài khoản.

Trong `.env` **trên VM**, điền:

```dotenv
APP_ENV=production
SMS_BACKEND=twilio
TWILIO_ACCOUNT_SID=AC_REPLACE_WITH_YOUR_REAL_ACCOUNT_SID
TWILIO_AUTH_TOKEN=REPLACE_WITH_YOUR_REAL_AUTH_TOKEN
TWILIO_VERIFY_SERVICE_SID=VA_REPLACE_WITH_YOUR_REAL_VERIFY_SERVICE_SID
AUTH_COOKIE_SECURE=true
```

Các chuỗi `REPLACE...` là chỗ cần thay, không phải credentials hợp lệ. Token phải nhập riêng trong editor trên VM. Twilio có số dư/giới hạn trial riêng; kiểm tra [Verify pricing](https://www.twilio.com/en-us/verify/pricing) và phí quốc gia đích trước khi nâng cấp hoặc gửi nhiều mã. Credit AWS không dùng để thanh toán trực tiếp tài khoản Twilio.

### 3.3. Kiểm tra trước khi phát hành

Sau khi cấu hình SMTP/Twilio, chạy trên VM dưới user `ecommerce` tại thư mục project:

```sh
python3 scripts/preflight.py --cloud --monitoring
```

Lệnh kiểm tra cấu hình, không gửi email/SMS và không chứng minh thư/tin đã tới người nhận. Trước báo cáo phải kiểm tra tiếp luồng đăng ký/reset và xác minh số bằng tài khoản/số điện thoại thử của chính bạn. Các kiểm thử giả lập nhà cung cấp không thay cho bước giao nhận thật.

Đăng nhập Google còn cần thêm `https://<hostname-thật-của-bạn>` vào **Authorized JavaScript origins** của OAuth Web client hiện có. Cấu hình Client ID trong `.env` không tự thay đổi origins bên Google Cloud Console.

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
