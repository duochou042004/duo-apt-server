# duo-apt-server

APT repository cá nhân, tự động cập nhật `glab`, `gitleaks`, `osv-scanner`, `rclone`, `pipx` — giữ **3 bản stable mới nhất** mỗi gói, `amd64` + `arm64`, ký GPG, lưu trên Cloudflare R2, chi phí $0. Pipeline GitLab CI chạy theo lịch 3 ngày/lần (`17 3 */3 * *` UTC) và chạy tay khi cần.

- URL repo: `https://pub-5a5f631b04af4b0686866d0ba0481674.r2.dev` (suite `stable`, component `main`)
- Thiết kế: [`PROJECT_BRIEF.md`](PROJECT_BRIEF.md), [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) · Vận hành: [`docs/RUNBOOK.md`](docs/RUNBOOK.md)

## Khóa ký repository

- File: [`keys/duo-apt.asc`](keys/duo-apt.asc) (cũng có ở `<URL repo>/duo-apt.asc`)
- UID: `Duo APT Signing <apt@duo-apt.invalid>`
- **Fingerprint primary (certify, giữ offline):** `51EE BF67 8BE0 22FD 727A  D9DC 5A4A 644D 537F C837`
- Subkey ký (CI, hết hạn 2028-12-04): `52AE 1D05 FF7E 5DCD 8B12  34C1 6DB7 1CE4 FDAA 3802`

Chỉ tin khóa khi fingerprint primary khớp **đúng** dòng trên (đối chiếu với bản README này trên GitLab, không phải với file vừa tải).

## Cài đặt trên client (Debian 13, Ubuntu bản mới nhất; amd64/arm64)

Không dùng `curl | sudo bash`. Chỉ tải **khóa công khai**, kiểm fingerprint, rồi khai báo nguồn deb822 với `Signed-By`.

```bash
sudo apt update && sudo apt install -y ca-certificates curl gnupg
```

```bash
sudo install -d -m 0755 /etc/apt/keyrings
```

```bash
curl -fsSL https://pub-5a5f631b04af4b0686866d0ba0481674.r2.dev/duo-apt.asc | sudo tee /etc/apt/keyrings/duo-apt.asc >/dev/null
```

Kiểm fingerprint — file phải chứa **đúng một** khóa primary và đó là khóa đã công bố (apt tin mọi khóa trong file `Signed-By`, nên khóa lạ nối thêm cũng phải bị từ chối). Lệnh in `OK` hoặc `MISMATCH`:

```bash
pubs=$(gpg --show-keys --with-colons /etc/apt/keyrings/duo-apt.asc | awk -F: '$1=="pub"{n++} $1=="fpr"&&!f{f=$10} END{print n" "f}'); [ "$pubs" = "1 51EEBF678BE022FD727AD9DC5A4A644D537FC837" ] && echo OK || { echo "MISMATCH: $pubs"; sudo rm -f /etc/apt/keyrings/duo-apt.asc; }
```

Nếu `MISMATCH`: **dừng**, không làm tiếp (khóa đã bị xóa khỏi `/etc/apt/keyrings`).

Khai báo nguồn:

```bash
sudo tee /etc/apt/sources.list.d/duo-apt.sources >/dev/null <<'EOF'
Types: deb
URIs: https://pub-5a5f631b04af4b0686866d0ba0481674.r2.dev
Suites: stable
Components: main
Architectures: amd64 arm64
Signed-By: /etc/apt/keyrings/duo-apt.asc
EOF
```

Cài:

```bash
sudo apt update && sudo apt install glab gitleaks osv-scanner rclone pipx
```

(Cài gói nào tùy nhu cầu.) `pipx` chạy bằng `python3` của Debian (cần Python ≥ 3.11 — Debian 13 có 3.13), gói `all` dùng chung cho amd64/arm64; `rclone` là `.deb` chính thức của upstream.

Từ đó `sudo apt update && sudo apt upgrade` sẽ lấy bản mới (repo cập nhật tối đa ~3 ngày sau upstream).

## Dọn bản cài cũ

### Binary cài tay trong `/usr/local/bin`

`/usr/local/bin` đứng trước `/usr/bin` trong `PATH`, nên binary cũ sẽ **che** bản từ gói. Kiểm tra:

```bash
type -a glab gitleaks osv-scanner
```

Nếu thấy `/usr/local/bin/gitleaks` hoặc `/usr/local/bin/osv-scanner` (hoặc bản trong `~/.local/bin`, `~/go/bin`), xóa đi:

```bash
sudo rm -f /usr/local/bin/gitleaks /usr/local/bin/osv-scanner
```

```bash
hash -r && type -a gitleaks osv-scanner
```

Kết quả mong đợi: chỉ còn `/usr/bin/gitleaks`, `/usr/bin/osv-scanner`.

### Gỡ nguồn WakeMeOps

WakeMeOps cung cấp `glab`, `pipx`, `rclone` bản `…-1~ops2deb` (trễ nhiều bản; `pipx` của họ kéo theo Python riêng `python3.11-build-standalone`). **Nếu đang dùng pipx từ WakeMeOps, làm mục "Chuyển pipx từ WakeMeOps" bên dưới trước.** Nếu giữ cả hai nguồn, apt sẽ chọn bản có version cao hơn — dễ lẫn. Gỡ nguồn và keyring của WakeMeOps (đường dẫn theo cách cài mặc định của họ; kiểm bằng `grep -ril wakemeops /etc/apt/`):

```bash
grep -ril wakemeops /etc/apt/
```

```bash
sudo rm -f /etc/apt/sources.list.d/wakemeops.sources /etc/apt/sources.list.d/wakemeops.list /usr/share/keyrings/wakemeops-keyring.asc /usr/share/keyrings/wakemeops-keyring.gpg
```

```bash
sudo apt update && apt-cache policy glab rclone pipx
```

Mỗi gói phải chỉ còn nguồn `pub-5a5f…r2.dev` (và `/var/lib/dpkg/status` cho bản đang cài). Bản `~ops2deb` đang cài **cao hơn** bản duo-apt cùng upstream (vd `rclone 1.76.1-2~ops2deb` > `1.76.1`) nên apt không tự thay — hạ một lần sang bản duo-apt (thay số bằng bản `apt-cache policy` vừa in):

```bash
sudo apt install --allow-downgrades glab=1.140.0 rclone=1.76.1
```

`trivy` (nếu có): dùng repo chính thức của Aqua (`trivy.list`) thay WakeMeOps — cùng cách hạ: `sudo apt install --allow-downgrades trivy=<bản Aqua>`.

Nếu bạn còn dùng gói khác từ WakeMeOps và muốn giữ nguồn đó: **phải pin**. Khi cùng bản upstream, apt coi `1.134.0-1~ops2deb` (WakeMeOps) mới hơn `1.134.0` (duo-apt), nên không thể dựa vào số version. Pin ưu tiên duo-apt cho các gói này (900 > 500 mặc định, không tự hạ cấp):

```bash
sudo tee /etc/apt/preferences.d/duo-apt.pref >/dev/null <<'EOF'
Package: glab gitleaks osv-scanner rclone pipx
Pin: origin pub-5a5f631b04af4b0686866d0ba0481674.r2.dev
Pin-Priority: 900
EOF
```

```bash
sudo apt update && apt-cache policy glab
```

Dòng `Candidate:` phải là bản từ `pub-5a5f…r2.dev`. Nếu đang cài bản `~ops2deb` cao hơn, hạ một lần: `sudo apt install --allow-downgrades glab=<bản duo-apt>`.

### Chuyển pipx từ WakeMeOps

Gói pipx của duo-apt (`<bản>-1`, luôn cao hơn `…~ops2deb` cùng bản) thay thẳng gói WakeMeOps qua `apt upgrade`. Nhưng các app đã cài bằng pipx cũ có venv trỏ vào Python riêng của WakeMeOps (`/usr/lib/python-build-standalone/3.11`) — phải tạo lại venv bằng Python của Debian **trước** khi gỡ Python đó. Kiểm:

```bash
for v in ~/.local/share/pipx/venvs/*/; do echo "$v -> $(readlink -f "$v/bin/python")"; done
```

Sau khi đã khai báo nguồn duo-apt:

```bash
sudo apt update && sudo apt install pipx && pipx --version && dpkg-query -W pipx
```

Bản phải là `…-1` (không còn `~ops2deb`). Tạo lại mọi venv bằng `/usr/bin/python3` (giữ nguyên danh sách app):

```bash
pipx reinstall-all
```

Kiểm lại vòng lặp `readlink` ở trên: mọi venv phải trỏ vào `/usr/bin/python3.x`. Rồi mới gỡ Python riêng của WakeMeOps:

```bash
sudo apt autoremove --purge
```

(Đã diễn tập trong container trixie: `tests/smoke/smoke.sh` với `SMOKE_WAKEMEOPS_DIR`.)

## Rollback về bản trước

Repo chỉ giữ **3 bản stable mới nhất** mỗi gói; bản cũ hơn bị gỡ khỏi index ngay và file bị xóa sau ≥ 24 giờ. Luôn chạy `apt update` trước để index khớp với file đang có.

```bash
sudo apt update && apt-cache madison glab
```

```bash
sudo apt install --allow-downgrades glab=1.134.0
```

(thay `glab=1.134.0` bằng gói/bản bạn cần, ví dụ `gitleaks=8.30.0-1`, `osv-scanner=2.7.0-1`). Giữ cố định để `apt upgrade` không nâng lại:

```bash
sudo apt-mark hold glab
```

Bỏ giữ khi muốn nâng tiếp: `sudo apt-mark unhold glab`. Lưu ý: bản đang hold sẽ rời khỏi repo khi upstream ra thêm 3 bản mới — gói đã cài vẫn chạy, chỉ không cài lại được từ repo.

## Khi khóa ký được gia hạn/thay

Subkey ký hết hạn **2028-12-04** và sẽ được gia hạn trước đó (xem runbook). Khi đó, trên mỗi client chạy lại bước tải khóa + kiểm fingerprint ở trên (fingerprint primary **không đổi**), rồi `sudo apt update`. Nếu `apt update` báo `EXPKEYSIG` / `The following signatures were invalid` → khóa trên client đã cũ, làm lại bước này.

## Gỡ hoàn toàn

```bash
sudo apt remove glab gitleaks osv-scanner rclone pipx && sudo rm -f /etc/apt/sources.list.d/duo-apt.sources /etc/apt/keyrings/duo-apt.asc && sudo apt update
```
