# ARCHITECTURE — duo-apt-server

> Bản kiến trúc chi tiết (Phase 1). **Thay thế** toàn bộ phần "Details", "Recommendations" và các mục monitoring/hosting/retention của hai báo cáo nghiên cứu. Hai báo cáo chỉ còn giá trị bằng chứng nền.
> Thứ bậc: `PROJECT_BRIEF.md` > `docs/decisions/ADR-*.md` > file này.
> Ngày: 2026-12-05 · Trạng thái: **đã duyệt Phase 1**; §15 ghi các sai khác/bổ sung khi thực thi Phase 2.

## 1. Tóm tắt điều hành

duo-apt-server là một APT repository cá nhân phục vụ `glab`, `gitleaks`, `osv-scanner` (mở rộng được), cài bằng `apt install`, nâng cấp bằng `apt upgrade`, chi phí $0.

- **Kích hoạt:** GitLab **Pipeline Schedule** `17 3 */3 * *` (UTC) + chạy tay ("Run pipeline"). Không Worker, không Trigger API, không polling dày.
- **Xử lý:** một job CI duy nhất `update` (`resource_group: apt-publish`) chạy `scripts/updater.py`: so sánh *desired* (3 bản stable mới nhất theo semver) với *published* (index đang có trên R2) → thoát sớm nếu không đổi; nếu đổi thì chỉ tải/đóng gói phần thiếu, sinh index, ký, upload theo thứ tự an toàn, ghi retirement.
- **Lưu trữ:** Cloudflare R2 Standard, layout Debian `pool/` + `dists/`. R2 là nơi duy nhất giữ trạng thái (index + `state/retirements.json`).
- **Retention:** đúng 3 bản stable mới nhất/package, cả `amd64` + `arm64`. Bản cũ rời index ngay, file bị xóa sau grace ≥ 24 h.
- **Bảo mật:** fail closed với SHA-256 (+ GitHub `digest`, + SLSA cho osv-scanner); repo ký GPG (`InRelease`, `Release.gpg`); client dùng `/etc/apt/keyrings` + deb822 `Signed-By`.

Khác biệt chính so với báo cáo gốc: lịch 3 ngày thay cho 15–30 phút; không Worker/Trigger; giữ 3 bản thay vì 20/toàn bộ; **không đồng bộ pool** (index hiện tại là danh mục); không `state.json` "latest" mà dùng tập desired/published; thêm retirement có grace.

## 2. Sơ đồ

```
GitLab Pipeline Schedule "17 3 */3 * *" UTC      Run pipeline (web, manual)
                 └──────────────┬──────────────────────┘
                                ▼
 job update  (image pin digest, resource_group: apt-publish, chỉ ref main/protected)
 ┌────────────────────────────────────────────────────────────────────────────┐
 │ A. PLAN (chỉ python3 + PyYAML + sqv, chưa cài toolchain nặng)               │
 │   A1 GET dists/stable/InRelease, Packages.xz (2 arch), state/retirements.json│
 │      qua URL công khai (query chống cache) → sqv bằng keys/duo-apt.asc,      │
 │      Packages.xz qua by-hash; ≠200 → dừng (trừ BOOTSTRAP=1 + 404)           │
 │   A2 Gọi API releases (GitLab/GitHub, per_page=30) → D = top-3 semver stable │
 │   A3 P = (pkg, upstream_version, arch) từ Packages                           │
 │   A4 build = D \ P ; retire = P \ D ; due = retirements quá grace            │
 │   A5 build ∪ retire ∪ due rỗng  → in "no changes", EXIT 0 (không ghi R2)     │
 ├────────────────────────────────────────────────────────────────────────────┤
 │ B. BUILD  (cài toolchain pin + verify SHA-256 của toolchain)                │
 │   B1 Mỗi tool (cô lập lỗi): tải asset thiếu → verify checksums file          │
 │      + GitHub digest + (osv-scanner) slsa-verifier                           │
 │   B2 glab: giữ nguyên .deb, kiểm control fields │ khác: nfpm (tái lập được)  │
 ├────────────────────────────────────────────────────────────────────────────┤
 │ C. INDEX + SIGN                                                             │
 │   C1 Packages mới = stanza cũ (trừ retire) + apt-ftparchive cho .deb mới     │
 │   C2 Packages.gz/.xz, Release (Acquire-By-Hash: yes), by-hash copies         │
 │   C3 Ký InRelease + Release.gpg (GNUPGHOME tạm, xóa ở trap EXIT)             │
 ├────────────────────────────────────────────────────────────────────────────┤
 │ D. PUBLISH (rclone, thứ tự cố định)                                         │
 │   D1 pool/ mới (kiểm tồn tại + SHA-256)   D2 state/retirements.json (thêm)   │
 │   D3 by-hash/*  D4 Packages*  D5 Release, Release.gpg  D6 InRelease (cuối)   │
 │   D7 Xóa đối tượng "due" (DeleteObject từng cái, kiểm không còn tham chiếu)  │
 │   D8 Ghi lại retirements.json (bỏ mục đã xóa)                                │
 └────────────────────────────────────────────────────────────────────────────┘
                                ▼
             R2 bucket (Standard) ── URL công khai (ADR-003) ── client apt
```

## 3. Hosting — Cloudflare R2

- Bucket riêng, đề xuất tên `duo-apt`. Truy cập công khai chỉ để đọc; ghi qua S3 API bằng token **Object Read & Write chỉ trên bucket này**.
- **URL công khai:** account hiện **không có zone** nào (evidence `readonly-checks-20261205.md`), R2 **chưa bật**. Xem **ADR-003**: đề xuất dùng `r2.dev` (rate-limited, Cloudflare ghi "development purposes") cho dùng cá nhân, có lộ trình chuyển sang custom domain nếu sau này có zone. ⛔ Người dùng quyết định.
- Free tier (evidence `free-tier-20261205.md`): 10 GB-month, 1M Class A, 10M Class B; egress $0; DeleteObject miễn phí; PUT bị 412 vẫn tính Class A.
- **Lifecycle:** chỉ giữ rule mặc định (multipart dở dang hết hạn sau 7 ngày). **Không** dùng lifecycle để xóa gói.

### 3.1 Layout object

```
duo-apt.asc                                   # khóa công khai (bản sao của keys/duo-apt.asc)
pool/main/<c>/<pkg>/<pkg>_<debversion>_<arch>.deb
dists/stable/InRelease
dists/stable/Release
dists/stable/Release.gpg
dists/stable/main/binary-<arch>/Packages{,.gz,.xz}
dists/stable/main/binary-<arch>/by-hash/SHA256/<hex>
state/retirements.json
```

- **Sai khác có chủ đích với brief §14** (brief giả định tên file glab theo upstream): tên file trong pool là **tên chuẩn Debian** `<Package>_<Version>_<Architecture>.deb` cho mọi gói, kể cả glab (đổi tên file không đổi nội dung; `.deb` glab vẫn byte-for-byte như upstream). Lý do: một quy ước cho mọi tool, đường dẫn suy ra được từ stanza.
- `<c>` = chữ cái đầu của tên package (`g/glab`, `g/gitleaks`, `o/osv-scanner`).

### 3.2 Cache-Control (đặt lúc upload)

| Đường dẫn | Cache-Control |
|---|---|
| `pool/**`, `**/by-hash/**` | `public, max-age=31536000, immutable` |
| `dists/**` khác | `public, max-age=60` |
| `state/**`, `duo-apt.asc` | `no-cache` |

Với r2.dev không có Cloudflare cache; header chỉ ảnh hưởng proxy/client. Khi có custom domain: thêm Cache Rule "cache everything" cho `pool/`, kiểm tra ở Phase 3.

## 4. Phát hiện release & lịch chạy

- Schedule: `17 3 */3 * *`, timezone `UTC`, ref `main`. **Không phải timer 72 h tuyệt đối**: `*/3` chạy ngày 1, 4, …, 28, 31 → cuối tháng khoảng cách 1–3 ngày (chấp nhận).
- Manual: "Run pipeline" trên `main` (`$CI_PIPELINE_SOURCE == "web"`). Biến tùy chọn `DRY_RUN=1` để chỉ in kế hoạch.
- Schedule chạy với quyền người sở hữu schedule (GitLab docs) → chủ project tạo schedule.
- GitLab Free: ≤ 10 schedule/project, ≤ 24 pipeline/schedule/ngày; ta dùng 1 schedule ≈ 10 lần/tháng.
- API:
  - GitLab: `GET /api/v4/projects/gitlab-org%2Fcli/releases?per_page=30` — bỏ `upcoming_release == true`. Asset lấy từ `assets.links[].direct_asset_url` theo tên; không đoán URL.
  - GitHub: `GET /repos/{repo}/releases?per_page=30` — bỏ `draft`, `prerelease`. Gửi `Authorization: Bearer $GITHUB_TOKEN` nếu biến tồn tại (fine-grained, read-only public repos) để tránh giới hạn 60 req/h/IP của shared runner.
  - Cả hai: tag phải khớp `^v?(\d+)\.(\d+)\.(\d+)$`; có hậu tố prerelease hoặc không parse được → bỏ qua + cảnh báo.
- Sắp xếp **semver giảm dần** (không theo ngày — evidence: glab 1.129.0 và 1.130.0 cùng ngày). Lấy 3 bản đầu = D. Nếu < 3 bản hợp lệ trong 30 → dùng số có được nếu ≥ 1, cảnh báo; 0 → lỗi tool đó.

## 5. Retention 3 bản (thuật toán)

Ký hiệu: phần tử = `(package, upstream_version, arch)`. Gói repackage có Debian version `<upstream>-<revision>`; glab dùng `Version` gốc trong `.deb`.

1. D = top-3 semver × {amd64, arm64}.
2. P = phần tử có trong `Packages` hiện tại (2 arch). Một upstream_version chỉ được coi là "published" khi có **cả hai arch**; thiếu một arch → coi như cần build arch thiếu.
3. `build = D \ P`. Thiếu asset của một arch → **fail closed cho cả tool** (không publish nửa vời).
4. `retire = P \ D` → gỡ khỏi `Packages` ngay trong lần publish này; thêm vào `state/retirements.json`: `{key, retired_at (UTC ISO8601), reason}` cho `.deb` và các object `by-hash` không còn được `Release` mới tham chiếu.
5. `due` = mục trong retirements có `now - retired_at ≥ grace_hours` (24). Xóa ở bước D7, **chỉ khi** key không xuất hiện trong index vừa publish (bảo vệ khỏi bản ghi sai). Lịch 3 ngày → grace thực tế ≈ 3 ngày.
6. Nếu tool lỗi ở bước A2/B: tool đó **giữ nguyên** stanza đang publish và không sinh retire (ADR-002).
7. Thay đổi `revision` trong `tools.yaml` (vd 8.30.1-1 → 8.30.1-2): version Debian mới ≠ đang publish → build bản mới, retire bản cũ cùng upstream version. Chỉ áp dụng cho bản trong D.
8. **Quy tắc retirements (review M3):** key được tham chiếu lại bởi index mới (vd upstream gỡ bản mới nhất, bản cũ quay lại D) → **xóa mục khỏi retirements** ngay. Khi retire: upsert với `retired_at = now`. Kiểm tra "còn tham chiếu" (I5) bao gồm cả `Filename:` trong `Packages` **và** mọi đường dẫn by-hash mà `Release` mới liệt kê.
9. **Dọn object mồ côi (review M2):** chỉ ở lần chạy *có publish*, liệt kê 2 prefix `pool/` và `dists/stable/main/` (~2 Class A). Key không được index mới tham chiếu và không có trong retirements → thêm vào retirements với `retired_at = now` (xóa sau grace). Xử lý trường hợp job chết sau D1 rồi version đó rời D. Đây là ngoại lệ có chủ đích với "không list bucket mỗi lần chạy" (brief §7): lần chạy no-op vẫn không list.
10. **Tool bị xóa khỏi `tools.yaml`:** mọi gói của nó bị retire (gỡ khỏi index, xóa sau grace).
11. **Lần chạy chỉ có xóa đến hạn** (build = retire = ∅): bỏ qua C và D1–D6, không ký lại, không giải mã khóa; chỉ chạy D7–D8.

**Bất biến (phải có test Phase 2):**
- I1 Không ghi đè object `pool/` đã tồn tại. Trước khi upload, tự kiểm tồn tại (`rclone lsjson` đúng key); nếu tồn tại thì tải về so SHA-256: trùng → bỏ qua upload (lần chạy trước bị ngắt sau D1), khác → **fail**. Không dựa vào `--immutable` của rclone (so size/modtime, không phải hash — review m5). `resource_group` tuần tự hóa job nên không có race check-then-write.
- I2 Index không tham chiếu file chưa upload xong (thứ tự D1→D6).
- I3 Gói ngoài retention không xuất hiện trong bất kỳ `Packages` nào.
- I4 Không prerelease/draft/upcoming nào vào repo.
- I5 Không xóa object còn được index hiện tại tham chiếu.
- I6 Upstream đổi nội dung cùng version → chỉ phát hiện được khi version đó đang được build (vd lần chạy bị ngắt rồi build lại, hoặc tăng revision): hash khác object đã có → fail tool đó, không ghi đè. Bản đã publish không được tải lại để so (chấp nhận).

Để I1 hoạt động với gói repackage, build nFPM phải **tái lập được** (cùng input → cùng byte): cố định `mtime` theo thời điểm publish của release upstream và `SOURCE_DATE_EPOCH`. Phase 2 kiểm chứng; nếu nFPM không tái lập được thì khi gặp object mồ côi khác hash → fail rõ ràng, người vận hành tăng `revision`.

## 6. `tools.yaml`

Giữ nguyên bản chốt ở `PROJECT_BRIEF.md` §6 (keep 3, grace 24h; không `keep_versions`, không `min_age_hours`). Bổ sung quy ước:
- `asset`, `checksums` là template `{version}` (không có `v`), `{arch}` (giá trị sau `arch_map`).
- glab: tên asset tra trong `assets.links[].name`; tải bằng `direct_asset_url`.
- `revision` mặc định 1 cho gói repackage; glab không có revision.
- Validate schema khi load (thiếu trường → lỗi rõ ràng); MR job chạy validate.

## 7. Updater (`scripts/updater.py`)

Python 3.13 stdlib + PyYAML. Một file chính + module nhỏ nếu cần (`resolve`, `plan`, `verify`, `build`, `index`). Lệnh:

```
updater.py plan     [--state-url URL] [--json out/plan.json]   # A1–A5, exit 0 + "no changes" hoặc ghi plan
updater.py build    --plan out/plan.json                       # B
updater.py index    --plan out/plan.json                       # C1–C2 (ký do publish.sh)
updater.py --dry-run ...                                       # không ghi gì ra R2
```

Chi tiết:
- **Đọc state:** HTTP GET công khai `InRelease` với query `?cb=<CI_JOB_ID>-<epoch>` (tránh cache, kể cả khi retry job). Xác minh bằng `sqv --keyring keys/duo-apt.asc --cleartext --output Release InRelease` (`sqv` đọc thẳng `.asc`; `gpgv` không đọc được khóa armored — review M4; Phase 2 xác nhận `sqv` có trong image, nếu không thì cài cùng bước). Sau đó tải `Packages.xz` **qua URL by-hash** (bất biến, luôn khớp InRelease vừa xác minh) và kiểm SHA-256.
- **Bootstrap an toàn (review B1):** mọi phản hồi ≠ 200 khi đọc `InRelease`/`Packages.xz`/`state/retirements.json` → **lỗi tầng chung, dừng**. Chỉ khi biến `BOOTSTRAP=1` (đặt tay cho lần chạy đầu) **và** `InRelease` trả 404 mới coi P = ∅, retirements = []. `BOOTSTRAP=1` mà `InRelease` tồn tại → lỗi (tránh ghi đè repo thật).
- **Verify (fail closed):** tên asset phải có trong file checksums (khớp đúng cột tên, không `--ignore-missing`); SHA-256 khớp; nếu API có `digest` → phải khớp; osv-scanner: `slsa-verifier verify-artifact <bin> --provenance-path multiple.intoto.jsonl --source-uri github.com/google/osv-scanner --source-tag v<ver>`.
- **glab pass-through:** `dpkg-deb -f` kiểm `Package == glab`, `Architecture == <arch>`, `Version == <upstream_version>` (cho phép tiền tố/epoch? → không; khác là lỗi). Không sửa nội dung.
- **Repackage:** giải nén tar bằng `tarfile` với `filter="data"`, chỉ lấy đúng `binary_in_archive`; nFPM với template `packaging/nfpm.yaml`.
- Mạng: timeout 60 s, retry 3 lần có backoff cho lỗi 5xx/mạng; 4xx → lỗi.
- Log rõ: kế hoạch (build/retire/due) in ra trước khi làm.

## 8. Index, ký, publish (`scripts/publish.sh`)

- **Sinh Packages:** ADR-001 — phương án (b) merge stanza: giữ stanza cũ (trừ retire) + `apt-ftparchive packages` chỉ cho `.deb` mới (chạy trong cây thư mục mô phỏng đường dẫn pool để `Filename:` đúng), sắp xếp theo (Package, Version). Phase 2 có test so sánh tập stanza với `apt-ftparchive` chạy trên toàn pool; nếu khác → chuyển sang (a).
- **Release:** `apt-ftparchive -c scripts/apt-ftparchive.conf release dists/stable` với `Origin duo-apt`, `Label Duo APT`, `Suite stable`, `Codename stable`, `Architectures amd64 arm64`, `Components main`, `Acquire-By-Hash: yes`. **Chỉ liệt kê SHA256** (`APT::FTPArchive::Release::MD5 "false"; ::SHA1 "false"; ::SHA512 "false";`) vì apt tra by-hash theo hash mạnh nhất được liệt kê; mặc định apt-ftparchive có SHA512 nên bản sao `by-hash/SHA256` sẽ không bao giờ được dùng (review M1, đã kiểm local). Smoke test Phase 2 xác nhận apt gọi `by-hash/SHA256/…`. Không đặt `Valid-Until` (pipeline lỗi vài ngày không được làm hỏng client; chấp nhận rủi ro freeze-attack cho repo cá nhân).
- **Ký:** `GNUPGHOME=$(mktemp -d)`; `trap 'gpgconf --kill all; rm -rf "$GNUPGHOME"' EXIT`; import khóa từ biến CI (ADR-004); `gpg --batch --pinentry-mode loopback`; `--clearsign` → InRelease, `-abs` → Release.gpg; tự verify bằng **cả `sqv`** (Debian 13/apt 3) **và `gpgv`** (Ubuntu 24.04; dùng keyring đã dearmor) với khóa công khai trong repo trước khi upload (khóa CI khớp khóa công bố). Khóa chỉ được giải mã bên trong `publish.sh`, `unset APT_SIGNING_KEY_B64` ngay sau import.
- **Upload (rclone, remote cấu hình qua env `RCLONE_CONFIG_R2_*`):** `rclone copyto` từng file theo thứ tự D1–D6 trong §2, `--s3-no-check-bucket`, header Cache-Control theo §3.2. Pool: kiểm tồn tại + SHA-256 trước (I1). Không `sync`; chỉ list 2 prefix ở lần chạy có publish (§5.9).
- **Xóa:** `rclone deletefile` từng key due (DeleteObject, miễn phí). Không dùng DeleteObjects (chưa rõ phí).
- **Retirements trước index (D2):** nếu job chết sau D2 trước D6, mục mới trong retirements vẫn còn trong index cũ → bước D7 lần sau thấy còn tham chiếu (I5) nên không xóa; lần chạy sau tính lại retire như bình thường. Nếu job chết sau D6 trước D8: lần sau xóa lại → rclone bỏ qua key không tồn tại.

## 9. CI (`.gitlab-ci.yml`) — khung

```yaml
workflow:
  rules:
    - if: $CI_PIPELINE_SOURCE == "schedule"
    - if: $CI_PIPELINE_SOURCE == "web"
    - if: $CI_PIPELINE_SOURCE == "merge_request_event"

default:
  image: python:3.13-slim-trixie@sha256:<pin ở Phase 2>
  interruptible: false

validate:            # MR: nhẹ, offline
  rules:
    - if: $CI_PIPELINE_SOURCE == "merge_request_event"
      changes: [tools.yaml, scripts/**/*, packaging/**/*, tests/**/*, .gitlab-ci.yml]
  script:
    - pip install --require-hashes -r ci/requirements.txt   # PyYAML, yamllint
    - yamllint tools.yaml .gitlab-ci.yml
    - python3 -m unittest discover -s tests
    - python3 scripts/updater.py validate tools.yaml
    - python3 scripts/updater.py plan --dry-run --offline-fixtures tests/fixtures

update:
  rules:
    - if: ($CI_PIPELINE_SOURCE == "schedule" || $CI_PIPELINE_SOURCE == "web") && $CI_COMMIT_REF_PROTECTED == "true" && $CI_COMMIT_BRANCH == "main"
  resource_group: apt-publish
  timeout: 30m
  script:
    - pip install --require-hashes -r ci/requirements.txt
    - python3 scripts/updater.py plan --json out/plan.json   # tự tạo out/; lỗi → exit ≠ 0; không đổi → exit 0, không tạo file
    - '[ -s out/plan.json ] || { echo "no changes"; exit 0; }'
    - scripts/install-toolchain.sh     # apt: apt-utils gnupg xz-utils sqv; tải nfpm/slsa-verifier/rclone pin + sha256sum -c ci/toolchain.lock
    - env -u APT_SIGNING_KEY_B64 -u RCLONE_CONFIG_R2_SECRET_ACCESS_KEY python3 scripts/updater.py build --plan out/plan.json
    - scripts/publish.sh out/plan.json
  variables:
    RCLONE_CONFIG_R2_TYPE: s3
    RCLONE_CONFIG_R2_PROVIDER: Cloudflare
    RCLONE_CONFIG_R2_REGION: auto
```

- Không `artifacts:` (trừ debug tạm, `expire_in: 1 day`). Không cache CI.
- Lỗi tool → `updater.py build` publish phần còn lại rồi thoát mã 3; job fail → email mặc định của GitLab.
- Secrets không có mặt trong môi trường khi xử lý archive upstream (`env -u` ở bước build — review m3).
- Biến CI (ADR-004, §11): `APT_SIGNING_KEY_B64` (kiểu **File** theo brief, nội dung base64 một dòng, Protected, Masked & Hidden — nếu GitLab không cho mask biến File thì dùng kiểu Variable, ghi lại trong ADR-004), `RCLONE_CONFIG_R2_ACCESS_KEY_ID`, `RCLONE_CONFIG_R2_SECRET_ACCESS_KEY` (Protected, Masked & Hidden), `RCLONE_CONFIG_R2_ENDPOINT` (Protected), `R2_PUBLIC_URL` (thường), `GITHUB_TOKEN` (tùy chọn, Protected, Masked & Hidden).
- `main` protected; không ai ngoài chủ project push. Pipeline MR không có biến Protected.
- Test nặng (Podman smoke test) chạy **local**, không tốn compute minutes.

## 10. Chi phí

| Hạng mục | Ước lượng/tháng | Hạn mức free |
|---|---|---|
| CI minutes | ~10 lần × ~1 phút (no-op) + vài lần × 3–5 phút ≈ 15–30 phút | 400 |
| R2 storage | < 0.3 GB | 10 GB-month |
| R2 Class A | < 500 | 1 000 000 |
| R2 Class B | CI ~40 + client `apt update` (vài máy) | 10 000 000 |
| Egress | $0 | — |

Rủi ro chi phí duy nhất cần người dùng xử lý: kích hoạt R2 (checkout subscription) và xác minh thẻ cho shared runners GitLab — cả hai **không thu phí** theo tài liệu, nhưng cần người dùng tự làm/quyết định.

## 11. Bảo mật

- Fail closed: asset thiếu, tên không có trong checksums, SHA-256 sai, digest API sai, SLSA fail, upstream đổi nội dung cùng version, control fields glab sai.
- Toolchain pin version + SHA-256 (`ci/toolchain.lock`), image pin digest, Python deps `--require-hashes`.
- Khóa ký: ADR-004. Không in secret (`set +x` quanh đoạn dùng secret; không `env`/`printenv`).
- R2 token chỉ Object Read & Write trên bucket `duo-apt`. GitHub token fine-grained, chỉ đọc public repo.
- Client: không `curl | sudo bash`; tải **khóa công khai**, so fingerprint với README, deb822 `Signed-By`.
- Rủi ro chấp nhận: gitleaks chỉ có checksum cùng release (tin tài khoản maintainer); không `Valid-Until`.

## 12. Client

```bash
sudo install -d -m 0755 /etc/apt/keyrings
curl -fsSL <R2_PUBLIC_URL>/duo-apt.asc | sudo tee /etc/apt/keyrings/duo-apt.asc >/dev/null
gpg --show-keys --with-fingerprint /etc/apt/keyrings/duo-apt.asc   # so với README: đúng 1 khóa primary, fingerprint khớp (lệnh kiểm tự động trong README)
sudo tee /etc/apt/sources.list.d/duo-apt.sources >/dev/null <<'EOF'
Types: deb
URIs: <R2_PUBLIC_URL>
Suites: stable
Components: main
Architectures: amd64 arm64
Signed-By: /etc/apt/keyrings/duo-apt.asc
EOF
sudo apt update && sudo apt install glab gitleaks osv-scanner
```

Dọn: xóa `/usr/local/bin/{gitleaks,osv-scanner}` (che `/usr/bin`), gỡ nguồn WakeMeOps. Rollback: `apt install <pkg>=<version>` — chỉ 3 bản gần nhất. Luôn `apt update` trước `apt install` (review m9): index cũ hơn grace có thể trỏ tới file đã xóa → 404.

## 13. Cấu trúc repo (đích Phase 2)

```
tools.yaml
scripts/updater.py  scripts/publish.sh  scripts/install-toolchain.sh  scripts/apt-ftparchive.conf
packaging/nfpm.yaml
ci/toolchain.lock   ci/requirements.txt
keys/duo-apt.asc    # chỉ khóa công khai (Phase 3)
tests/              # unittest + fixtures (JSON release API, Packages mẫu)
.gitlab-ci.yml
docs/ ...
```

## 14. Kế hoạch triển khai

- **Phase 2 (local):** code §7–9, test bất biến I1–I6 + fixtures (nhiều bản giữa 2 lần chạy, prerelease, draft, upcoming, tag lạ, bản vá nhánh cũ, thiếu arch, checksum sai, đổi nội dung cùng version, job bị ngắt giữa chừng), publish tới rclone local remote, smoke test Podman `debian:trixie` + `ubuntu:rolling` (trước 2026-12-07: `ubuntu:24.04`).
- **Phase 3 ⛔:** khóa GPG → bật R2 + bucket + token → URL công khai (ADR-003) → project GitLab private + biến + protected `main` → manual pipeline → cài thử → tạo schedule.
- **Phase 4:** README, runbook (thêm tool, gia hạn khóa, xử lý fail, kiểm tra free tier hằng tháng).

## 15. Ghi chú thực thi Phase 2 (2026-12-05)

Bổ sung/làm rõ so với §5–§9 (code là `scripts/updater.py`, `scripts/publish.sh`, `.gitlab-ci.yml`):
- **Lệnh updater:** `validate | plan | build | index | reconcile`. `reconcile` tính `retirements` (pre cho D2, post cho D8) và danh sách `due` — toàn bộ logic retention nằm trong Python (test được); `publish.sh` chỉ làm I/O theo thứ tự.
- **Cấu hình apt-ftparchive** sinh động từ `tools.yaml` (không có file `scripts/apt-ftparchive.conf`). `Packages` cũng chỉ có SHA256.
- **nFPM:** không mở rộng biến môi trường trong `mtime`/`contents.src` → updater nạp `packaging/nfpm.yaml` làm khung và ghi config cụ thể; `mtime` = thời điểm publish upstream → tái lập byte-for-byte.
- **Thứ tự trong `publish.sh`:** kiểm InRelease trên bucket khớp InRelease plan đã đọc (bootstrap: bucket phải chưa có `InRelease`/`retirements.json`) → import khóa (+ kiểm mô hình A) → list 2 prefix → tải về object pool trùng key để so SHA-256 (I1/I6; khác → tool đó lỗi, giữ nguyên) → index → ký + tự kiểm sqv/gpgv → reconcile → D1 (kèm `duo-apt.asc`) … D8. Index không đổi (mọi thay đổi đều lỗi) → không ký lại, chỉ xóa đến hạn.
- **Cleartext signature** bỏ newline cuối: so `InRelease` với `Release` phải bỏ qua newline cuối.
- **Kiến trúc mới** trong `tools.yaml` (chưa có trong `Architectures:` của Release) được coi là rỗng; kiến trúc bị bỏ → file thành mồ côi, được retire ở lần publish sau.
- **Hook test** (`DUO_NOW`, `DUO_ALLOW_HTTP`, `DUO_TEST_STOP_AFTER`) bị từ chối khi `GITLAB_CI=true`; `KEYRING` chốt trong script CI.
- **Biến File** `APT_SIGNING_KEY_B64`: publish.sh đọc nội dung hoặc đường dẫn, xóa file sau import.
- **CI:** `RCLONE_REMOTE=r2:duo-apt`, `RCLONE_CONFIG_R2_NO_CHECK_BUCKET=true`; build chạy dưới `env -u` cả `GITHUB_TOKEN`. Toolchain cài vào `/usr/local/bin` (~15 s).
- **Test:** `tests/test_unit.py` (offline, chạy ở MR), `tests/test_e2e.py` (local/rclone), `tests/smoke/smoke.sh` (Podman, dữ liệu thật, chỉ local). Xem `docs/evidence/phase2-tests-20261205.md`.

## 16. Ghi chú thực thi Phase 3 (2026-12-05/06)

- **URL công khai:** `https://pub-5a5f631b04af4b0686866d0ba0481674.r2.dev` (biến `R2_PUBLIC_URL`); bucket `duo-apt` (Standard, ENAM); endpoint S3 `https://01bc4f0382cca16ed69efe921e8762ef.r2.cloudflarestorage.com`.
- **Khóa:** primary `51EEBF678BE022FD727AD9DC5A4A644D537FC837` (offline), subkey ký `52AE1D05FF7E5DCD8B1234C16DB71CE4FDAA3802` hết hạn **2028-12-04**.
- **Biến CI:** `APT_SIGNING_KEY_B64` kiểu File + Protected + Masked + Hidden (GitLab.com cho phép); token R2 do người dùng nạp bằng `scripts/set-r2-vars.sh` (kiểm độ dài 32/64, không in giá trị).
- **Pipeline nguồn `api`** được phép (ADR-005) → chạy tay bằng `glab ci run -b main [--variables DRY_RUN:1|BOOTSTRAP:1]`. `ci_pipeline_variables_minimum_override_role = maintainer`.
- **YAML:** lệnh có `": "` (vd `--only-binary=:all: -r`) phải đặt trong nháy; test `CiConfigTests` chặn.
- **Fetch:** HTTP 429 (rate limit r2.dev) được retry như 5xx. Upload rclone chạy `-v` (log "Copied (new)" từng object, không lộ credential).
- **Schedule:** id 4605723; GitLab.com làm tròn giờ chạy theo chu kỳ worker (lần đầu `next_run_at` 04:00 UTC thay vì 03:17).
- **Client test thật:** `tests/smoke/client-remote.sh` (Podman; `SMOKE_ARM64=1` thêm arm64/qemu).
- **Khôi phục bootstrap kẹt** (review Phase 3 F1): job chết sau `== D2` trước `== D6` → xóa riêng `state/retirements.json` rồi chạy lại `BOOTSTRAP=1`.

## 17. Ghi chú Phase 4 (2026-12-07)

- Vận hành: `docs/RUNBOOK.md`; client: `README.md`. Kiểm khóa client: file phải có **đúng 1** khóa primary với fingerprint công bố (review Phase 4 #3).
- Chi phí đo thật (`free-tier-check-20261207.md`): no-op ~15 s, publish 18 gói 137 s → ~5–10 phút/tháng (thấp hơn ước lượng §10). Quota 400 phút là của **namespace** (dùng chung project khác).
- WakeMeOps song song: phải pin (`Pin-Priority: 900`) vì `X-1~ops2deb` > `X` (review #9).
- Thay subkey khi lộ cần ký lại `InRelease`/`Release.gpg` thủ công (RUNBOOK §6) vì `plan` kiểm chữ ký index đang publish và `duo-apt.asc` chỉ upload khi index đổi.

## 18. Ghi chú ADR-007 — pipx + rclone (2026-12-19)

- Repo có 5 gói: glab, rclone (passthrough `.deb` chính thức), gitleaks, osv-scanner, pipx (repackage). Chi tiết + lý do: `docs/decisions/ADR-007-pipx-rclone.md`.
- **`architecture: all`** (`tools.yaml`): build 1 object `pool/main/<p>/<pkg>/<pkg>_<ver>-<rev>_all.deb`, stanza có mặt trong **mọi** `binary-<arch>/Packages` (gom lại từ mọi index cũ ở bước index). Retention/retire/xóa theo `Filename` → 1 object, không đổi I1–I6.
- **`digest_only: true`** (chỉ GitHub): không có file checksum upstream → SHA-256 phải khớp API digest (bắt buộc) và release phải `immutable`; thiếu → fail closed (ADR-002). Kiểm ở cả plan (`build_item`) lẫn build (`verify_asset`).
- Trường repackage tùy chọn: `install_mode`, `depends`, `extra_files` (`src` trong `packaging/`). pipx: `/usr/lib/pipx/pipx.pyz` + launcher `/usr/bin/pipx` → `/usr/bin/python3`; `Depends: python3 (>= 3.11), python3-venv`.
- Test cũ chạy trên bộ 3 tool gốc (`helpers.load_cfg()` mặc định `CORE`); test ADR-007 dùng `tools.yaml` đầy đủ. Smoke test chọn Podman hoặc Docker (`CONTAINER`), có kịch bản nâng cấp từ pipx WakeMeOps (`SMOKE_WAKEMEOPS_DIR`).
