# RUNBOOK — duo-apt-server

Vận hành repo APT sau khi đã publish. Thiết kế: `docs/ARCHITECTURE.md`; khóa: ADR-004; hướng dẫn client: `README.md`.
Nguyên tắc chung: **$0** (không mua minutes/Premium/domain), **fail closed** (không bao giờ bỏ qua checksum/SLSA/chữ ký để "cho chạy"), không in secret, không xóa bucket/project/khóa.

## 0. Thông tin nhanh

| Mục | Giá trị |
|---|---|
| GitLab project | `duochou042004/duo-apt-server` (id 89913922, private, `main` protected) |
| Namespace (quota minutes) | id 138227299 — **400 phút/tháng dùng chung mọi project của namespace** |
| Schedule | id 4605723, `17 3 */3 * *` UTC (GitLab.com làm tròn → ~04:00–04:10 UTC) |
| URL repo | `https://pub-5a5f631b04af4b0686866d0ba0481674.r2.dev` |
| R2 | bucket `duo-apt` (Standard); endpoint S3 xem ARCHITECTURE §16 |
| Khóa | primary `51EEBF678BE022FD727AD9DC5A4A644D537FC837` (offline, USB, có passphrase); subkey ký `52AE1D05FF7E5DCD8B1234C16DB71CE4FDAA3802`, **hết hạn 2028-12-04** |
| Biến CI | `APT_SIGNING_KEY_B64` (File, Protected+Masked+Hidden), `RCLONE_CONFIG_R2_ACCESS_KEY_ID`, `RCLONE_CONFIG_R2_SECRET_ACCESS_KEY` (Protected+Masked+Hidden), `RCLONE_CONFIG_R2_ENDPOINT` (Protected), `R2_PUBLIC_URL`; tùy chọn `GITHUB_TOKEN` |
| Mã thoát job `update` | `0` OK hoặc no-op · `3` ≥ 1 tool lỗi (các tool khác đã publish, hoặc không có gì để publish) · mã khác (thường `1`, hoặc mã của lệnh hỏng như rclone/sqv) = lỗi toàn cục |

Push lên `main` **không** chạy pipeline (workflow chỉ nhận `schedule`, `web`, `api`, MR) → không tốn minutes.

## 1. Việc định kỳ

| Khi nào | Việc |
|---|---|
| Sau email "pipeline failed" | §3 |
| Đầu mỗi tháng | Skill `.claude/skills/free-tier-check` → `docs/evidence/free-tier-check-YYYYMMDD.md`. Chú ý quota namespace (§3.4) |
| **Tháng 9/2028** (≥ 2 tháng trước 2028-12-04) | Gia hạn subkey (§5) |
| Khi muốn thêm tool | §4 |
| Khi token R2 lộ / định kỳ nếu muốn | Xoay token (§7) |

Kiểm nhanh trạng thái:

```bash
glab api projects/89913922/pipelines | jq -c '.[0:5][]|{id,status,source,created_at}'
```

```bash
glab api projects/89913922/pipeline_schedules | jq -c '.[]|{id,cron,active,next_run_at}'
```

```bash
curl -fsS https://pub-5a5f631b04af4b0686866d0ba0481674.r2.dev/dists/stable/InRelease | grep -E '^(Date|Acquire)'
```

## 2. Chạy tay

- Chỉ xem kế hoạch (không ghi R2, không cài toolchain): `glab ci run -b main --variables DRY_RUN:1`
- Chạy thật (publish nếu có thay đổi): `glab ci run -b main` (hoặc GitLab → Build → Pipelines → Run pipeline, ref `main`).
- Xem log: `glab ci list -R duochou042004/duo-apt-server` rồi `glab ci trace <job-id> -R duochou042004/duo-apt-server`.
- Xem kế hoạch **local** (miễn phí, chỉ đọc R2 công khai; cần `python3-yaml` + `sqv`): `python3 scripts/updater.py plan --state-url https://pub-5a5f631b04af4b0686866d0ba0481674.r2.dev --dry-run`
- **Không bao giờ** chạy `BOOTSTRAP=1` trên repo đang sống (script sẽ từ chối; xem §8.3 cho trường hợp mất bucket).

## 3. Pipeline fail

GitLab gửi email mặc định khi pipeline fail. Đọc log (§2), tìm dòng `FATAL:` hoặc `[<tool>] ...` và tra bảng.

### 3.1 Exit 3 — một số tool lỗi (các tool khác đã publish, hoặc plan no-op cho các tool còn lại)

Tool lỗi **giữ nguyên các bản đang publish**; client không bị ảnh hưởng.

| Thông điệp (rút gọn) | Nguyên nhân | Xử lý |
|---|---|---|
| `release asset '…' missing (arch …)`, `provenance '…' missing`, `download …: HTTP …` | Upstream đổi tên asset hoặc chưa upload đủ | Chờ 1 lần chạy (upstream hay upload chậm). Vẫn lỗi → sửa mẫu `asset`/`checksums`/`arch_map` trong `tools.yaml` (§4 bước 3–4), push, `glab ci run -b main` |
| `SHA-256 mismatch (checksums file …)`, `SHA-256 mismatch with API digest`, `not listed in … — fail closed`, `checksums file lists … twice` | Asset không khớp checksum công bố | **Không bỏ qua.** Kiểm issue upstream; chờ upstream sửa. Tool đứng ở bản cũ là đúng thiết kế |
| lỗi từ `slsa-verifier verify-artifact` (osv-scanner) | Provenance không khớp | Như trên — không bỏ qua |
| `control fields … != expected …` (glab) | `.deb` upstream có Package/Version/Architecture lạ | Kiểm `.deb` upstream; không sửa nội dung (pass-through). Hỏi người dùng |
| `… already exists remotely with different content (I1/I6) — not overwriting` | Upstream thay file của bản đã publish (hoặc build không tái lập) | Không ghi đè (bất biến I1). Ghi lại, hỏi người dùng; nếu thật sự cần, quyết định bằng ADR (vd tăng `revision` cho tool repackage) |
| `release is not immutable (digest_only)`, `no sha256 API digest (digest_only)` (pipx) | Upstream bỏ immutable release / API không trả digest | **Không bỏ qua.** Kiểm release upstream; nếu upstream đổi hẳn cách phát hành → ADR mới (ADR-007) |
| HTTP 403/429 từ `api.github.com` | Rate limit 60 req/h/IP của shared runner | Tự hồi phục lần sau. Lặp ≥ 2 lần liên tiếp → §3.3 |

### 3.2 Exit khác 0/3 — FATAL hoặc lệnh hỏng (không publish gì, hoặc dừng giữa chừng)

| Thông điệp | Xử lý |
|---|---|
| `cannot read InRelease` / HTTP 5xx/429 từ r2.dev | Tạm thời (r2.dev có rate limit; đã retry). Chờ lần sau hoặc chạy lại |
| `InRelease signature verification failed` | Keyring `keys/duo-apt.asc` không khớp chữ ký đang publish — thường sau khi thay subkey (§6). Không sửa bằng cách bỏ kiểm |
| `live InRelease in the bucket differs from the one the plan read` | r2.dev trả bản cũ hơn bucket (đang publish song song/cache). Chạy lại sau vài phút |
| `hash/size mismatch with InRelease` | Index trên R2 lệch (cache/đang publish dở). Chạy lại sau vài phút; vẫn lỗi → kiểm `curl` từng file `Packages*` so với `InRelease` |
| rclone `AccessDenied` / `SignatureDoesNotMatch` / `InvalidAccessKeyId` | Token R2 hết hiệu lực/bị thu hồi → §7 |
| `signing key contains the PRIMARY secret key` | Biến CI chứa nhầm khóa đầy đủ → nạp lại bản chỉ có subkey (§5 bước 6–8) |
| sqv/gpgv tự kiểm chữ ký thất bại trước upload | Khóa CI ≠ khóa công bố, hoặc subkey hết hạn → §5 |
| Job chết giữa các bước `== D1`…`== D8` | Thứ tự publish bảo đảm client luôn thấy index nhất quán (ARCHITECTURE §8). Chỉ cần chạy lại `glab ci run -b main` |

### 3.3 (P4-d) GitHub rate limit lặp lại → `GITHUB_TOKEN`

Chỉ làm khi §3.1 lặp lại. Người dùng tạo **fine-grained token**: Public repositories (read-only), không quyền nào khác, hạn ngắn (vd 1 năm). Nạp (không in giá trị):

```bash
read -rs -p "GITHUB_TOKEN: " V; echo; printf %s "$V" | glab variable set GITHUB_TOKEN --protected --masked --hidden -R duochou042004/duo-apt-server; unset V
```

Updater tự gửi `Authorization: Bearer` khi biến tồn tại; bước build chạy dưới `env -u GITHUB_TOKEN`.

### 3.4 Hết quota compute minutes

Job không chạy/không bắt đầu với thông báo hết compute minutes. **Không mua thêm minutes.** Repo vẫn phục vụ client; chỉ chậm cập nhật tới ngày 1 tháng sau (quota reset). Quota 400 phút dùng chung cả namespace — tháng 8 và 10/2026 các project khác đã dùng > 400 (`docs/evidence/free-tier-check-20261207.md`). duo-apt chỉ cần ~5–10 phút/tháng; nếu muốn chắc chắn, giảm dùng CI ở project khác. Tạm dừng schedule không cần thiết.

## 4. Thêm tool mới

1. Kiểm upstream (GitHub/GitLab Releases): có bản Linux `amd64` + `arm64`, có file checksums SHA-256 trong cùng release; tag dạng `vX.Y.Z`. Có `.deb` chính thức với `Package/Version/Architecture` đúng → `strategy: passthrough`; nếu chỉ có binary/tarball → `repackage` (nFPM).
2. Không có checksum → **không thêm** (fail closed là yêu cầu cứng). Ngoại lệ duy nhất (ADR-007): release GitHub **immutable** có API digest SHA-256 → `digest_only: true` (như pipx).
3. Thêm mục vào `tools.yaml` theo mẫu các tool hiện có (brief §6): `name`, `source` (`{type: github, repo: o/r}` hoặc `{type: gitlab, project: g/p}`), `strategy`, `asset` (có `{version}`, `{arch}`), `arch_map`, `checksums`, `homepage`; với repackage thêm `binary_in_archive` (nếu là tarball), `install_as: /usr/bin/<tên>`, `revision: 1`, `summary`, `license`; có SLSA thì thêm `provenance`. Gói độc lập kiến trúc (script/zipapp): `architecture: all` (không `arch_map`/`{arch}`); thêm file phụ (launcher) bằng `extra_files` (file trong `packaging/`), `depends`, `install_mode` — mẫu: mục `pipx`. Đổi file trong `packaging/` của tool đã publish → tăng `revision`.
4. Kiểm offline + plan local (không ghi gì):
   ```bash
   python3 scripts/updater.py validate tools.yaml && python3 -m unittest discover -s tests
   ```
   ```bash
   python3 scripts/updater.py plan --state-url https://pub-5a5f631b04af4b0686866d0ba0481674.r2.dev --dry-run
   ```
   Kỳ vọng: tool mới có 3 bản desired cần build (× 2 arch), các tool cũ không đổi.
5. (Khuyến nghị) build thử local — tải + verify + đóng gói, không publish (cần `nfpm`, `slsa-verifier` đúng bản pin trong `ci/toolchain.lock`; thiếu thì `scripts/install-toolchain.sh <thư mục>`):
   ```bash
   rm -rf out && python3 scripts/updater.py plan --state-url https://pub-5a5f631b04af4b0686866d0ba0481674.r2.dev --json out/plan.json && python3 scripts/updater.py build --plan out/plan.json --out out && find out -name '*.deb' -exec dpkg-deb -f {} Package Version Architecture \;
   ```
6. Commit + push `main`, rồi `glab ci run -b main`. Pipeline build 6 gói mới (~1–3 phút).
7. Trên client: `sudo apt update && apt-cache policy <tool> && sudo apt install <tool>`. Cập nhật danh sách tool trong `README.md`, `docs/STATUS.md`.

Gỡ tool: xóa mục khỏi `tools.yaml` → lần chạy sau gỡ khỏi index, xóa file sau grace ≥ 24 h (cơ chế retirement). Cân nhắc trước — không hoàn tác được trên R2.

## 5. Gia hạn subkey ký (trước 2028-12-04)

Gia hạn **cùng subkey** (fingerprint primary và subkey không đổi). Đã diễn tập toàn bộ bằng khóa test dùng một lần (2026-12-07, `docs/evidence/phase4-runbook-rehearsal-20261207.md`). Người dùng tự làm trên máy của mình (Claude không đọc khóa bí mật). Mọi file tạm nằm trong RAM (`/dev/shm`).

1. Cắm USB offline. Mở thư mục tạm trong RAM:
   ```bash
   export GNUPGHOME=$(mktemp -d -p /dev/shm) && chmod 700 "$GNUPGHOME" && echo "$GNUPGHOME"
   ```
2. Import bản có passphrase (đường dẫn USB của bạn):
   ```bash
   gpg --import /media/$USER/<USB>/duo-apt-full.secret.asc
   ```
3. Gia hạn subkey thêm 2 năm (hỏi passphrase):
   ```bash
   gpg --quick-set-expire 51EEBF678BE022FD727AD9DC5A4A644D537FC837 2y 52AE1D05FF7E5DCD8B1234C16DB71CE4FDAA3802
   ```
   ```bash
   gpg --list-keys --with-subkey-fingerprints 51EEBF678BE022FD727AD9DC5A4A644D537FC837
   ```
4. Xuất khóa công khai mới vào repo và bản sao lưu đầy đủ mới (vẫn có passphrase) ra USB:
   ```bash
   gpg --armor --export 51EEBF678BE022FD727AD9DC5A4A644D537FC837 > keys/duo-apt.asc
   ```
   ```bash
   gpg --armor --export-secret-keys 51EEBF678BE022FD727AD9DC5A4A644D537FC837 > /media/$USER/<USB>/duo-apt-full-$(date +%Y%m%d).secret.asc
   ```
   **Không ghi đè** bản cũ. Kiểm bản mới đọc được (`gpg --show-keys /media/$USER/<USB>/duo-apt-full-*.secret.asc` hiển thị hạn mới), chép sang USB thứ hai, chỉ xóa bản cũ sau khi đã có ≥ 2 bản mới kiểm được.
5. **Gỡ passphrase chỉ trong thư mục tạm** (CI ký ở chế độ batch, không có passphrase — ADR-004). Lệnh hỏi passphrase cũ, sau đó để **trống** passphrase mới và chọn xác nhận "không bảo vệ" (hỏi 2 lần: primary + subkey):
   ```bash
   gpg --change-passphrase 51EEBF678BE022FD727AD9DC5A4A644D537FC837
   ```
6. Xuất **chỉ subkey** cho CI (một dòng base64, ~760–780 ký tự):
   ```bash
   gpg --export-secret-subkeys 51EEBF678BE022FD727AD9DC5A4A644D537FC837 | base64 -w0 > "$GNUPGHOME/ci.b64" && wc -c < "$GNUPGHOME/ci.b64"
   ```
7. Tự kiểm trước khi nạp (bản CI không có primary — `sec` phải có cờ `#` — ký được không passphrase và `sqv` chấp nhận với `keys/duo-apt.asc` mới):
   ```bash
   T=$(mktemp -d -p /dev/shm) && base64 -d < "$GNUPGHOME/ci.b64" > "$T/k" && gpg --homedir "$T" --batch --quiet --import "$T/k" && gpg --homedir "$T" --batch --with-colons --list-secret-keys | awk -F: '$1=="sec"||$1=="ssb"{print $1, $15} $1=="sec"&&$15!="#"{bad=1} END{exit bad}' && echo test > "$T/m" && gpg --homedir "$T" --batch --pinentry-mode loopback --clearsign -o "$T/m.asc" "$T/m" && sqv --keyring keys/duo-apt.asc --cleartext --output "$T/m.out" "$T/m.asc" && echo SELF-CHECK OK; gpgconf --homedir "$T" --kill all; rm -rf "$T"
   ```
   Kỳ vọng: `sec #`, `ssb +`, một dòng fingerprint (của `sqv`), `SELF-CHECK OK`. Dòng `To migrate 'secring.gpg'…` là thông báo vô hại của thư mục tạm. Nếu `sec` không có `#` (bản xuất chứa primary) lệnh dừng, không in `SELF-CHECK OK` — **không nạp**.
8. Nạp vào biến CI (kiểu File, Protected/Masked/Hidden giữ nguyên):
   ```bash
   glab variable update APT_SIGNING_KEY_B64 -R duochou042004/duo-apt-server < "$GNUPGHOME/ci.b64"
   ```
9. Dọn RAM:
   ```bash
   gpgconf --kill all; rm -rf "$GNUPGHOME"; unset GNUPGHOME
   ```
10. Cập nhật `README.md` + `docs/RUNBOOK.md` §0 (ngày hết hạn mới), commit `keys/duo-apt.asc`, push.
11. Đưa khóa công khai mới lên R2: `duo-apt.asc` chỉ được upload ở lần publish có thay đổi (glab ra bản gần như hằng tuần nên thường trong vài ngày). Muốn ngay: Cloudflare Dashboard → R2 → `duo-apt` → Upload file `keys/duo-apt.asc` với tên object `duo-apt.asc` (Dashboard không đặt `Cache-Control: no-cache` như ARCHITECTURE §3.2 — ít ảnh hưởng với r2.dev; lần publish kế tiếp ghi lại đúng header). Kiểm:
    ```bash
    curl -fsS https://pub-5a5f631b04af4b0686866d0ba0481674.r2.dev/duo-apt.asc | gpg --show-keys --with-subkey-fingerprints
    ```
12. Mọi client tải lại khóa (README mục "Khi khóa ký được gia hạn/thay") **trước 2028-12-04**. Client không cập nhật sẽ lỗi `EXPKEYSIG` khi `apt update` sau ngày đó.

Ghi chú: InRelease cũ (ký trước khi gia hạn) vẫn hợp lệ với khóa mới — không cần ký lại. Pipeline lần tới tự kiểm chữ ký bằng `sqv` + `gpgv` với `keys/duo-apt.asc` trước khi upload; nếu khóa CI và khóa công bố lệch, job dừng (exit 1) trước khi ghi R2.

## 6. Subkey hoặc biến CI bị lộ → thay subkey

**Chưa diễn tập** (các lệnh gpg là chuẩn; luồng ký lại thủ công chưa chạy thử). Primary offline không bị ảnh hưởng nên fingerprint công bố không đổi.

0. Tắt schedule trong suốt quá trình (bật lại ở bước 6):
   ```bash
   glab schedule update 4605723 --active=false -R duochou042004/duo-apt-server
   ```
1. **Luôn** xoay token R2 (§7): biến CI lộ thường có nghĩa mọi biến của job đều lộ.
2. Trong `GNUPGHOME` tạm (§5 bước 1–2): `gpg --edit-key 51EEBF678BE022FD727AD9DC5A4A644D537FC837` → `key 1` → `revkey` → lý do "Key has been compromised" → `save`. Tạo subkey mới: `gpg --quick-add-key 51EEBF678BE022FD727AD9DC5A4A644D537FC837 ed25519 sign 2y`; ghi lại fingerprint subkey mới.
3. Xuất `keys/duo-apt.asc` mới (chứa chứng nhận thu hồi + subkey mới) và bản sao lưu đầy đủ ra USB (§5 bước 4).
4. Ký lại index hiện tại bằng subkey mới (pipeline kiểm `InRelease` đang publish với keyring mới — chữ ký bằng subkey đã thu hồi sẽ bị từ chối, xem §3.2).
   a. Tải nguyên bản (ký trên **chính file `Release` trên R2**; không dùng output của `sqv --output`, vốn bỏ ký tự xuống dòng cuối — chữ ký detached sẽ không khớp):
   ```bash
   B=https://pub-5a5f631b04af4b0686866d0ba0481674.r2.dev/dists/stable; cd "$GNUPGHOME" && curl -fsS -o Release "$B/Release" -o Release.gpg.old "$B/Release.gpg" -o InRelease.old "$B/InRelease" && git -C /home/deb/Projects/duo-apt-server show HEAD:keys/duo-apt.asc > old.asc
   ```
   b. Kiểm chữ ký bằng keyring cũ — điều này **không** chứng minh index sạch (kẻ có subkey lộ ký được), chỉ loại lỗi truyền tải:
   ```bash
   sqv --keyring old.asc --signature-file Release.gpg.old Release && sqv --keyring old.asc --cleartext --output Release.inrel InRelease.old && grep -E '^(Date|SHA256)' Release
   ```
   c. **Đối chiếu nội dung** với lần publish hợp lệ cuối cùng trước thời điểm lộ: `Date:` trong `Release` phải trùng thời điểm bước `sign` của pipeline đó (`glab ci trace <job-id>`); `apt-get` một client sạch (README) rồi so SHA-256 từng `.deb` đang publish với checksums upstream của đúng bản. Có bất kỳ điểm lệch nào → **dừng, không ký lại**; xem §8.3 (dựng lại repo trên bucket trống — quyết định của người dùng).
   d. Ký và tự kiểm bằng keyring **mới** (`keys/duo-apt.asc` đã xuất ở bước 3):
   ```bash
   gpg -u <SUBKEY_MỚI>! --digest-algo SHA512 --clearsign -o InRelease Release && gpg -u <SUBKEY_MỚI>! --digest-algo SHA512 --armor --detach-sign -o Release.gpg Release && sqv --keyring /home/deb/Projects/duo-apt-server/keys/duo-apt.asc --signature-file Release.gpg Release && sqv --keyring /home/deb/Projects/duo-apt-server/keys/duo-apt.asc --cleartext --output Release.check InRelease && echo RESIGN OK
   ```
   e. Upload qua Dashboard theo thứ tự: `duo-apt.asc`, `dists/stable/Release.gpg`, `dists/stable/InRelease` (cuối cùng). Không đụng `Release` và `Packages*`.
5. §5 bước 5–9 (gỡ passphrase trong thư mục tạm, xuất subkey, tự kiểm, nạp CI, dọn). Với `--export-secret-subkeys <SUBKEY_MỚI>!` để chỉ xuất subkey mới.
6. Commit `keys/duo-apt.asc`, cập nhật fingerprint subkey trong README/RUNBOOK/ARCHITECTURE §16, push; `glab ci run -b main --variables DRY_RUN:1` phải qua bước plan (kiểm chữ ký). Bật lại schedule: `glab schedule update 4605723 --active=true -R duochou042004/duo-apt-server`.
7. Mọi client tải lại khóa (README).

## 7. Xoay token R2

1. Cloudflare Dashboard → R2 → Manage R2 API Tokens → Create: quyền **Object Read & Write**, áp dụng **chỉ bucket `duo-apt`**, không IP filter (shared runner đổi IP). Giữ trang hiển thị Access Key ID (32 ký tự) + Secret (64 ký tự).
2. Thử token local trước khi nạp (không in giá trị; dùng endpoint ở ARCHITECTURE §16):
   ```bash
   read -rs -p "Access Key ID: " RCLONE_CONFIG_R2_ACCESS_KEY_ID; echo; read -rs -p "Secret: " RCLONE_CONFIG_R2_SECRET_ACCESS_KEY; echo; export RCLONE_CONFIG_R2_ACCESS_KEY_ID RCLONE_CONFIG_R2_SECRET_ACCESS_KEY RCLONE_CONFIG_R2_TYPE=s3 RCLONE_CONFIG_R2_PROVIDER=Cloudflare RCLONE_CONFIG_R2_REGION=auto RCLONE_CONFIG_R2_ENDPOINT=https://01bc4f0382cca16ed69efe921e8762ef.r2.cloudflarestorage.com; rclone lsf r2:duo-apt/dists/stable/ --s3-no-check-bucket; unset RCLONE_CONFIG_R2_ACCESS_KEY_ID RCLONE_CONFIG_R2_SECRET_ACCESS_KEY
   ```
   Kỳ vọng: liệt kê `InRelease`, `Release`, `Release.gpg`, `main/`.
3. Nạp vào GitLab (script kiểm độ dài 32/64, không in giá trị):
   ```bash
   scripts/set-r2-vars.sh
   ```
4. Thu hồi token cũ trên Dashboard (người dùng làm; token cũ không còn dùng ở đâu khác).
5. Token chỉ thật sự được CI dùng ở lần publish kế tiếp; xem log lần đó (`Copied (new)`). Lỗi `AccessDenied` → lặp lại bước 1–3.

## 8. Khôi phục

### 8.1 Pipeline chết giữa publish
Chạy lại `glab ci run -b main`. Thứ tự D1–D8 + retirements trước index bảo đảm không mất gói và không xóa nhầm (ARCHITECTURE §8).

### 8.2 Bootstrap kẹt (lịch sử, chỉ áp dụng cho lần publish đầu)
**KHÔNG làm khi bucket đã có `dists/stable/InRelease`** (repo đang sống — như hiện nay). Chỉ khi job `BOOTSTRAP=1` đầu tiên chết sau `== D2` trước `== D6` (chưa có InRelease): xóa riêng `state/retirements.json` rồi chạy lại `BOOTSTRAP=1` (ARCHITECTURE §16). Repo hiện đã bootstrap xong — không còn áp dụng.

### 8.3 Mất dữ liệu bucket / cần dựng lại từ đầu
**Quyết định của người dùng** (không hoàn tác). Nếu bucket `duo-apt` trống hoàn toàn (không có `dists/stable/InRelease`): chạy `glab ci run -b main --variables BOOTSTRAP:1` — script chỉ chấp nhận khi bucket không có repo. Kết quả: 3 bản mới nhất mỗi tool (bản cũ hơn không khôi phục được — chấp nhận). Client không cần đổi gì nếu URL và khóa giữ nguyên.

### 8.4 Mất project GitLab / biến CI
Repo git local + `origin` có toàn bộ mã. Tạo lại theo `docs/evidence/phase3-provision-20261205.md`. Project mới có **id khác** 89913922 → sửa `PID`/`REPO` trong `scripts/set-r2-vars.sh` và các lệnh của runbook này. Khóa CI lấy lại từ bản offline (§5 bước 1–2, 5–7, 9; bỏ bước 3–4) nhưng bước 8 dùng **`set`** (biến chưa tồn tại, `update` không tạo được): `glab variable set APT_SIGNING_KEY_B64 --type file --protected --masked --hidden -R <project mới> < "$GNUPGHOME/ci.b64"`; token R2 theo §7; schedule `glab schedule create --cron "17 3 */3 * *" --cron-timezone UTC --ref main --description "duo-apt update"`.

### 8.5 Mất USB khóa offline
CI vẫn ký được tới 2028-12-04. Trước hạn đó phải tạo **khóa mới** (fingerprint mới → mọi client cài lại keyring, cập nhật README) theo `docs/evidence/phase3-gpg-key-20261205.md`, rồi ký lại index như §6 bước 4. Nên giữ 2 bản USB ở 2 nơi.

## 9. GitHub mirror public (ADR-006, Bước A)

- Repo: `https://github.com/duochou042004/duo-apt-server` (public, chỉ snapshot). Đồng bộ sau khi push GitLab: `scripts/sync-github.sh` (một commit snapshot mới, tác giả noreply). **Không** `git push github main` — hook `pre-push` sẽ chặn, nhưng đừng thử vượt.
- Test client trên CI GitHub (không đụng máy local): `gh workflow run client-test.yml -R duochou042004/duo-apt-server` → `gh run watch -R duochou042004/duo-apt-server`. Chạy sau mỗi lần publish có thay đổi.
- `validate.yml` chạy khi sync (push `main`) — 49 test với toolchain pin.
- Schedule hằng tuần của `client-test` tự tắt sau 60 ngày không có hoạt động repo: `gh workflow enable client-test.yml -R duochou042004/duo-apt-server`.
- Không có secret nào trên GitHub. Publish dự phòng (Bước B) chưa làm — xem ADR-006.

## 10. Chuyển dự án sang máy mới (hoặc dùng thêm máy)

Không có gì phải copy từ máy cũ. Toàn bộ trạng thái nằm trong repo GitLab: brief, handoff, STATUS/BACKLOG, evidence và skill trong `.claude/skills/`. Pipeline chạy trên GitLab, repo apt nằm trên R2. Khóa ký chỉ ở biến CI và USB offline; token R2 chỉ ở biến CI. Máy local **không** giữ secret nào. Schedule vẫn chạy khi mọi máy đều tắt.

1. **Trên máy cũ** (nếu còn dùng được): `git status --short` phải sạch, và `git log origin/main..main` phải rỗng (mọi thứ đã push).
2. **Cài công cụ** (brief §11; người dùng tự chạy, Claude không `sudo`):
   ```bash
   sudo apt install git python3-venv python3-yaml curl jq apt-utils dpkg-dev gnupg gpgv sqv xz-utils shellcheck yamllint qemu-user-static
   ```
   Thêm Docker (hoặc Podman) và `gh` theo cách cài chính thức. `glab` có thể cài từ chính duo-apt (README).
3. **Đăng nhập + git:** `glab auth login`, `gh auth login`; đặt `git config --global user.name` / `user.email` giống máy cũ (email chỉ xuất hiện trong lịch sử GitLab private).
4. **Clone từ GitLab** (nguồn sự thật). **Không** clone từ GitHub: GitHub chỉ có commit snapshot, không có lịch sử.
   ```bash
   git clone https://gitlab.com/duochou042004/duo-apt-server.git ~/Projects/duo-apt-server
   ```
   Không cần thêm remote `github` bằng tay: `scripts/sync-github.sh` tự thêm remote và cài hook `pre-push` chặn đẩy lịch sử.
5. **Claude Code:** kết nối Cloudflare MCP (skill `free-tier-check` dùng nó, chỉ đọc). Bộ nhớ hội thoại của Claude **không** cần mang theo (harness chỉ dựa vào file).
6. **Toolchain test local** (gitignored, không cần sudo):
   ```bash
   SKIP_APT=1 scripts/install-toolchain.sh work/toolchain/bin && python3 -m unittest discover -s tests
   ```
   Kỳ vọng: toàn bộ test OK, không skip.
7. **Goal prompt:** dùng prompt in ở cuối handoff mới nhất (`docs/handoff/`). Nếu máy mới khác đường dẫn hoặc khác hệ điều hành, chỉ sửa dòng đầu (`You are Claude Code working in <đường dẫn> on <OS>.`).

**Dùng song song nhiều máy:** mỗi lần chỉ chạy một session trên một máy. Chạy `git pull` trước khi bắt đầu, và commit + push + `scripts/sync-github.sh` trước khi rời máy. Nếu hai máy cùng sync GitHub, snapshot sau sẽ chứa đúng cây `main` lúc đó (không mất gì), nhưng commit chồng nhau trên GitLab phải gộp bằng tay; không bao giờ force-push `main`.
