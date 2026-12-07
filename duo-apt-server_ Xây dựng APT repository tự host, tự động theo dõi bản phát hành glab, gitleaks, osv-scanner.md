# duo-apt-server: Xây dựng APT repository tự host, tự động theo dõi bản phát hành upstream (glab, gitleaks, osv-scanner)

Nên tự viết một pipeline nhỏ thay vì fork WakeMeOps: GitLab CI chạy theo lịch (hoặc một Cloudflare Worker cron gọi pipeline), đọc một file manifest YAML, lấy bản phát hành mới nhất qua GitLab/GitHub API, kiểm tra checksum/provenance, đóng gói bằng nFPM (hoặc publish lại nguyên file .deb chính thức của glab), sinh index bằng `apt-ftparchive`, ký InRelease bằng GPG rồi đẩy lên Cloudflare R2 qua custom domain. Cách này cho độ trễ dưới 1 giờ so với upstream và gần như không tốn tiền.

## TL;DR

- **WakeMeOps chậm vì cơ chế của nó, không phải do bạn cấu hình sai.** Nó là repo GitOps dựng trên ops2deb + wakemebot + aptly. Mỗi phiên bản mới phải được commit vào blueprint YAML và chỉ tự cập nhật khi upstream theo semver. Ngày 5/12/2026, WakeMeOps vẫn ở glab 1.130.0 trong khi upstream đã ra 1.135.0, và WakeMeOps không có gói gitleaks lẫn osv-scanner.
- **Upstream đã cung cấp gần đủ nguyên liệu.** glab phát hành sẵn `.deb` (amd64, arm64…) kèm `checksums.txt` nhưng GitLab không có APT repo chính thức. gitleaks chỉ có tarball + checksums (không có chữ ký, không có .deb). osv-scanner có binary trần + `osv-scanner_SHA256SUMS` + SLSA provenance. Vậy glab chỉ cần "pass-through", hai tool còn lại cần repackage bằng nFPM.
- **Kiến trúc khuyến nghị:** GitLab repo `duo-apt-server` + `tools.yaml` + script updater (Python) + nFPM + `apt-ftparchive` + GPG, publish lên Cloudflare R2 với custom domain. R2 miễn phí egress và có free tier 10 GB-tháng.\[1\] Không nên dùng GitHub/GitLab Pages: giới hạn 1 GB/site sẽ bị vượt trong khoảng một năm nếu giữ lịch sử glab. Client dùng keyring riêng trong `/etc/apt/keyrings` + file `.sources` (deb822), không dùng `curl | sudo bash`.

## Key Findings

### 1. WakeMeOps hoạt động thế nào và vì sao chậm

**Thành phần:**
- WakeMeOps tự mô tả là "a Debian repository for portable applications", "based on ops2deb, wakemebot and aptly". Trạng thái repo được khai báo và quản lý bằng Git và CI/CD (GitOps). Bản cũ được giữ 3 năm. Trang chủ ghi "Updated every 2 hours" và "New releases of supported applications are automatically added within three hours as long as they use semantic versioning". Hiện có 197 gói.\[2\]
- **ops2deb** (Python) nhận một file cấu hình và xuất ra file `.deb`. Lệnh `ops2deb update` tìm bản phát hành mới và tự tăng version trong file cấu hình. `ops2deb lock` lưu hash các file tải về vào lockfile.\[3\]
- **wakemebot** là phần keo nối aptly (quản lý APT repo), ops2deb (sinh gói) và mkdocs (tài liệu). Lệnh `wakemebot sync` đồng bộ trạng thái repo Debian với các blueprint. Repo wakemebot trên GitHub cập nhật lần cuối tháng 12/2023.\[4\]\[5\]\[6\]
- Pipeline CI thật chạy trong project GitLab `upciti/wakemeops-ci` ("Debian package hosting for common binaries", tạo ngày 28/12/2021). Repo được phục vụ tại `deb.wakemeops.com`.\[7\]\[8\]

**Định dạng manifest (blueprint)** — ví dụ glab, mỗi version là một phần tử trong `matrix.versions`:

```yaml
- name: glab
  matrix:
    architectures: [amd64, arm64]
    versions: [1.51.0, 1.52.0, 1.53.0]   # danh sách dài dần theo thời gian
  homepage: https://gitlab.com/gitlab-org/cli
  summary: Gitlab on the command line
  fetch:
    url: https://gitlab.com/gitlab-org/cli/-/releases/v{{version}}/downloads/glab_{{version}}_Linux_{{target}}.deb
    targets:
      amd64: x86_64
  install:
    - data/usr/bin/glab:/usr/bin/
```

Lưu ý: WakeMeOps **giải nén .deb của glab rồi đóng gói lại**, chứ không publish thẳng file gốc.\[9\]

**Vì sao chậm (bằng chứng + suy luận):**
- Bằng chứng: trang gói glab của WakeMeOps liệt kê 1.130.0 là bản mới nhất. Upstream đã ra 1.131.0 → 1.135.0, trong đó 1.135.0 phát hành khoảng 2–3/12/2026. Danh sách version của WakeMeOps có nhiều lỗ hổng: không có 1.129.0, 1.104.0, 1.98.0…, và có một khoảng trống lớn từ 1.46.1 nhảy thẳng lên 1.78.2.\[10\]\[11\]\[12\]
- Suy luận (chưa được upstream xác nhận): khoảng trống 1.46.1 → 1.78.2 trùng với lúc glab đổi tên asset từ `glab_{v}_Linux_x86_64.deb` sang `glab_{v}_linux_amd64.deb`.\[12\] Có vẻ updater bị gãy âm thầm khi URL template không còn khớp, và phải có người sửa blueprint bằng tay. Mô hình "mỗi version là một commit + pipeline 2 giờ + phụ thuộc semver + một nhóm nhỏ bảo trì" rất dễ trễ hoặc gãy khi upstream ra 1–2 bản mỗi tuần như glab.
- Ngoài ra WakeMeOps không có gitleaks và osv-scanner. Mục Secops có 18 gói (trivy, cosign, sops…) nhưng không có hai tool này.\[13\] Dù có dùng WakeMeOps, bạn vẫn phải tự lo hai tool đó.

**Có nên fork/dùng lại ops2deb?** Không khuyến nghị làm nền chính:
- ops2deb tốt cho việc *đóng gói*. Nhưng mô hình "liệt kê mọi version trong YAML + lockfile + PR" là thiết kế cho một repo cộng đồng nhiều người review, không phải cho mục tiêu "ra bản là có ngay".
- Mã wakemebot/aptly-glue gần như không được bảo trì (commit cuối 12/2023).\[5\]
- Với 3–10 tool, một updater ~200 dòng cộng nFPM sẽ đơn giản hơn, dễ debug hơn và bạn kiểm soát hoàn toàn việc xác minh checksum/provenance.
- Có thể *tham khảo* cấu trúc blueprint (fetch template, `targets` map arch, `install` mapping) để thiết kế `tools.yaml`.

### 2. Nguồn phát hành upstream (tình trạng cuối 2026)

| Tool | Nguồn | Bản mới nhất (tính đến 5/12/2026) | Asset Linux | Có .deb sẵn? | Xác minh |
|---|---|---|---|---|---|
| glab | GitLab `gitlab-org/cli` releases | v1.135.0 (~2–3/12/2026), tốc độ ~1–2 bản/tuần | `glab_{v}_linux_{amd64,arm64,386,armv6,ppc64le,s390x}.{deb,rpm,apk,tar.gz}` | **Có** (amd64, arm64…) | `checksums.txt` |
| gitleaks | GitHub `gitleaks/gitleaks` | v8.30.1 (21/3/2026) | `gitleaks_{v}_linux_{x64,arm64,armv6,armv7,x32}.tar.gz` | Không | `gitleaks_{v}_checksums.txt`, không có chữ ký\[14\] |
| osv-scanner | GitHub `google/osv-scanner` | v2.7.1 (9/11/2026) | binary trần `osv-scanner_linux_{amd64,arm64}` | Không | `osv-scanner_SHA256SUMS` + SLSA provenance `multiple.intoto.jsonl`\[15\] |

**glab:**
- URL asset ổn định có dạng `https://gitlab.com/gitlab-org/cli/-/releases/v{v}/downloads/glab_{v}_linux_{arch}.deb`. \[12\]
- Mỗi release còn có trong Package Registry của project (generic package).\[16\]
- **GitLab không có APT repo chính thức cho glab:**
  - Trang `docs/installation_options.md` của gitlab-org/cli nói Homebrew là cách cài "officially supported". Với Debian/Ubuntu, trang này chỉ trỏ tới WakeMeOps và MPR/Prebuilt-MPR (bên thứ ba), kèm ghi chú "These installation instructions are either not officially supported by GitLab, or are maintained by the community".\[17\]\[18\]\[19\]
  - Có tài liệu trên mạng nhắc tới `packages.gitlab.com/install/repositories/gitlab/gitlab-cli/script.deb.sh`, nhưng nguồn đó là một file "AI skills" không có tài liệu GitLab nào xác nhận. Một URL tương tự (`packages.gitlab.com/glab/glab`) được người dùng báo lỗi "Incorrect username or API token".\[20\]\[21\] **Đừng dùng.**
  - Bản trong distro rất cũ: Debian stable có 1.53.0, Ubuntu 24.04 có 1.36.0.\[22\]
- **Kết luận cho glab:** tải `.deb` chính thức, đối chiếu `checksums.txt`, rồi đưa thẳng vào pool. Không cần repackage.

**gitleaks:**
- Release chỉ có tarball và file checksums. PR #11894 của kortix-ai/CompanyOS (cài gitleaks v8.30.1) đã kiểm tra và ghi nhận: "gitleaks publishes no .bundle or .sig next to checksums.txt (checked: 404), so the checksum is the strongest artifact available there". Vì vậy mức xác minh cao nhất có thể là SHA-256 từ checksums.txt, cộng thêm đối chiếu trường `digest` của asset trong GitHub API.
- Quan trọng: tháng 5/2026 tác giả thêm vào README rằng gitleaks đã "feature complete" và "Future releases will be security patches only". Bản cuối vẫn là 8.30.1 (21/3/2026).\[14\] Gói gitleaks trong Debian thì cũ hơn 8.19 (thiếu lệnh `git`/`dir`/`stdin`).\[23\]\[24\]
- Hệ quả: với gitleaks, vấn đề thực tế của bạn là "không có cơ chế upgrade", chứ không phải độ trễ. APT repo giải quyết đúng chỗ đó: khi có bản vá bảo mật, `apt upgrade` sẽ tự kéo về.

**osv-scanner:**
- Asset là binary trần (không phải archive), có `osv-scanner_SHA256SUMS`.\[25\]
- Mỗi release có SLSA provenance, xác minh bằng: `slsa-verifier verify-artifact ./osv-scanner_linux_amd64 --provenance-path multiple.intoto.jsonl --source-uri github.com/google/osv-scanner --source-tag v2.7.1`.\[26\]
- Đây là tool duy nhất trong ba tool có thể xác minh nguồn gốc build bằng mật mã. Nên bật bước này trong pipeline.

### 3. Công cụ đóng gói và dựng APT repo

| Công cụ | Vai trò | Ưu | Nhược | Dùng cho duo-apt-server |
|---|---|---|---|---|
| **nFPM** (GoReleaser) | Đóng gói binary → .deb/.rpm/.apk từ YAML | Một binary Go, không phụ thuộc; `arch` theo kiểu GOARCH tự map sang tên Debian; hỗ trợ env var trong YAML | Chỉ đóng gói, không quản lý repo | **Có** — repackage gitleaks, osv-scanner |
| fpm | Đóng gói đa định dạng | Rất linh hoạt | Cần Ruby, nặng hơn | Không cần |
| ops2deb | Fetch + đóng gói + `update` | Có sẵn logic theo dõi version | Mô hình liệt kê version trong YAML, Python, ít bảo trì | Chỉ tham khảo |
| **apt-ftparchive** (gói `apt-utils`) | Sinh `Packages`, `Release` từ thư mục pool | Stateless, đơn giản, có sẵn trong Debian/Ubuntu | Tự ký và tự sắp xếp layout | **Có** — sinh index |
| dpkg-scanpackages | Sinh `Packages` | Đơn giản | Không sinh `Release`, kiểu "flat repo" | Không cần |
| reprepro | Quản lý repo có DB | Chuẩn, ký tự động | Cần DB lưu giữa các lần chạy; mặc định khó giữ nhiều version của cùng gói | Không lý tưởng |
| **aptly** | Quản lý repo + snapshot + publish thẳng S3 | Snapshot, publish trực tiếp lên S3-compatible (có `endpoint` cho R2), có REST API | Cần DB lưu giữa các lần chạy; với CI stateless phải đồng bộ DB | Phương án B nếu muốn snapshot/rollback |
| deb-s3 | Upload .deb + cập nhật index trực tiếp trên S3 | Không cần pool cục bộ | Ruby, ít bảo trì hơn | Có thể, nhưng không cần |

Lựa chọn: **nFPM + apt-ftparchive + gpg**. Pool trên R2 là nguồn sự thật. Mỗi lần chạy, CI đồng bộ pool về (vài trăm MB), thêm gói mới, sinh lại index, ký, rồi upload. Không cần giữ DB. aptly vẫn là lựa chọn tốt nếu bạn cần snapshot hoặc rollback cả repo. aptly hỗ trợ `S3PublishEndpoints` với trường `endpoint` cho storage S3-compatible và lệnh `aptly publish snapshot <name> s3:<endpoint>:`.\[27\]\[28\] Tuy nhiên bạn phải lưu và khôi phục `rootDir` giữa các job.

### 4. Hosting

| Lựa chọn | Giới hạn | Chi phí | Giữ lịch sử | Đánh giá |
|---|---|---|---|---|
| **Cloudflare R2 + custom domain** | Theo trang R2 Pricing của Cloudflare (cập nhật 30/10/2026): free tier 10 GB-tháng, 1 triệu Class A, 10 triệu Class B/tháng, chỉ áp dụng cho Standard storage; "no charges for egress bandwidth for any storage class" | Sau free tier: $0.015/GB-tháng, $4.50/triệu Class A, $0.36/triệu Class B | Thoải mái | **Khuyến nghị** |
| GitHub Pages | Theo tài liệu giới hạn của GitHub Pages: "Published GitHub Pages sites may be no larger than 1 GB", băng thông "soft" 100 GB/tháng, 10 build/giờ (soft) | Miễn phí | Hạn chế bởi 1 GB | Chỉ hợp khi giữ ít version |
| GitLab Pages (gitlab.com) | Site tối đa 1 GB; artifact tối đa 1 GB nén; repo 10 GB | Miễn phí | Hạn chế bởi 1 GB | Như trên\[29\]\[30\]\[31\]\[32\] |
| Cloudflare Pages | Theo tài liệu Cloudflare Pages Limits: tối đa 20.000 file ở gói Free (gói trả phí tới 100.000 file), mỗi asset tối đa 25 MiB | Miễn phí | File glab ~13 MB vẫn vừa nhưng phải redeploy toàn bộ | Kém hơn R2 |
| AWS S3 | Không giới hạn thực tế | Tính phí egress | Thoải mái | Đắt hơn R2 cho tải xuống |
| VPS + nginx | Theo VPS | Tiền VPS | Thoải mái | Thêm việc vận hành và bảo mật máy chủ |

**Ước lượng dung lượng (giải thích vì sao Pages không hợp):**
- Một gói glab khoảng 13,4 MB (WakeMeOps ghi 13448 KB cho 1.120.0).\[12\]
- Với 2 kiến trúc và ~1–2 bản/tuần, glab thêm khoảng 1,4–2,8 GB mỗi năm nếu giữ hết.
- Như vậy giới hạn 1 GB của GitHub/GitLab Pages sẽ bị vượt sau vài tháng đến một năm. R2 thì chỉ vượt free tier 10 GB sau vài năm, và kể cả khi vượt thì 20 GB cũng chỉ tốn khoảng $0,15/tháng.\[1\]

**Lưu ý với R2:**
- Endpoint `*.r2.cloudflarestorage.com` chỉ dùng cho API (cần ký request).\[33\]
- Subdomain `r2.dev` bị rate-limit và chỉ dành cho phát triển. Hãy gắn **custom domain** (ví dụ `apt.duo.example`) để phục vụ qua edge của Cloudflare, có cache.\[33\]
- Đặt `Cache-Control` ngắn (≤60s) cho `dists/` và dài/immutable cho `pool/`. Nếu không, client có thể nhận `InRelease` mới nhưng `Packages` cũ từ cache, dẫn tới lỗi "Hash Sum mismatch".

### 5. Phát hiện bản phát hành mới

- **Polling API theo lịch** là cách đơn giản và chắc chắn nhất:
  - GitHub REST API: 60 request/giờ/IP khi không xác thực, 5.000/giờ với PAT, 1.000/giờ/repo với `GITHUB_TOKEN` trong Actions.\[34\]\[35\]
  - Với 3–10 tool, mỗi lần poll chỉ tốn 3–10 request, nên poll mỗi 15–30 phút vẫn còn rất xa giới hạn khi dùng token.
  - Trên runner dùng chung IP (GitLab shared runner), **luôn gửi token**, vì 60 request/giờ/IP bị chia cho mọi người dùng cùng IP.\[36\]\[37\]
- **GitLab API cho glab:** `GET https://gitlab.com/api/v4/projects/gitlab-org%2Fcli/releases/permalink/latest` (hoặc `/releases?per_page=5`) trả về tag và danh sách `assets.links`.
- **Atom feed:** `https://github.com/{owner}/{repo}/releases.atom` không tính vào rate limit của REST API, hợp cho một Worker poll thường xuyên. GitLab cũng có feed tag/release cho project.
- **Webhook:** bạn không sở hữu repo upstream nên không đặt webhook được. Polling là bắt buộc.
- **Renovate/Dependabot:** hữu ích nếu bạn muốn mô hình "PR rồi mới publish" (Renovate có datasource `github-releases`/`gitlab-releases`). Nhưng mô hình này đưa con người vào vòng lặp, tức là đúng nguyên nhân khiến WakeMeOps chậm. Chỉ nên dùng cho tool cần review.
- **Tần suất khuyến nghị:** 30 phút. glab ra 1–2 bản/tuần, nên độ trễ trung bình khoảng 15 phút là quá đủ.
  - Lưu ý chi phí CI: GitLab CI schedule mỗi 30 phút là ~1.440 pipeline/tháng. Trên gitlab.com gói Free, compute minutes có hạn mức, nên hãy để job "check" rất nhẹ và chỉ chạy job build khi có version mới.
  - Phương án tốt hơn: **Cloudflare Worker Cron Trigger** poll API/Atom mỗi 15–30 phút, so với `state.json` lưu trên R2, và chỉ gọi GitLab Pipeline Trigger API khi có bản mới.

### 6. Bảo mật

- **Ký repo:**
  - Ký `Release` thành `InRelease` (clearsign) và `Release.gpg` (detached) bằng một khóa GPG chỉ dùng cho repo. Nên dùng subkey ký riêng; khóa chính để offline.
  - Trong CI, lưu khóa bí mật dạng biến **File**, đặt *Protected* + *Masked*, và chỉ chạy trên branch protected. Import vào `GNUPGHOME` tạm rồi xóa sau job.
- **Client:**
  - Debian khuyến nghị đặt khóa do quản trị viên quản lý trong `/etc/apt/keyrings`, và `Signed-By` "MUST point to a file, and not a fingerprint". Khóa không được đặt vào `trusted.gpg.d` hay nạp bằng `apt-key add`.\[38\]\[39\]
  - `apt-key` đã deprecated. Trên Debian 13 (APT 3.0), `/etc/apt/trusted.gpg` không còn được tin cậy.\[38\]
  - Ubuntu 24.04 và Debian 13 đã chuyển sang file `.sources` (deb822).\[40\]
  - `Signed-By` gắn khóa của bạn chỉ với repo của bạn. Nếu khóa repo bị lộ, kẻ tấn công không thể giả mạo gói của Debian/Ubuntu chính thức. Tuy vậy, một gói độc hại từ chính repo của bạn vẫn chạy được với quyền root khi cài, nên bước xác minh upstream là bắt buộc.\[41\]\[42\]
- **Xác minh upstream trước khi repackage (fail-closed):**
  - glab: SHA-256 so với `checksums.txt`.
  - gitleaks: SHA-256 so với `gitleaks_{v}_checksums.txt`, kèm kiểm tra asset có tên trong file. Cũng PR #11894 của kortix-ai/CompanyOS cho thấy khi archive không có trong danh sách, `sha256sum -c --ignore-missing` chỉ báo "sha256sum: checksums.txt: no file was verified", nên PR đó thêm bước `grep -q " ${archive}$" checksums.txt` trước khi kiểm tra.
  - osv-scanner: SHA-256 + `slsa-verifier`.
  - Đối chiếu thêm với trường `digest` của asset trong GitHub Releases API. Đây là kênh độc lập với file checksums tải từ cùng release.\[43\]\[44\]
  - Lưu ý: checksums tải từ cùng release chỉ chứng minh "hai file khớp nhau", không chứng minh tác giả.\[45\]\[46\] Vì vậy với gitleaks, bạn đang tin vào tài khoản GitHub của maintainer.
- **Độ trễ có chủ đích (tùy chọn):** Renovate có tùy chọn `minimumReleaseAge` (trước đây là `stabilityDays`) cho việc này. Ví dụ PR #183 của harbor-scanner-trivy đặt `minimumReleaseAge: "3 days"` thay cho quy tắc 7 ngày trước đó, với lý do "A compromised upstream release has 3 days to be caught and pulled". Dependabot mặc định áp cooldown 3 ngày. Bạn có thể đặt `min_age` cho từng tool, ví dụ 0 cho glab và 24h cho tool khác. Đây là đánh đổi giữa tốc độ và an toàn chuỗi cung ứng.
- **Bỏ `curl | sudo bash`:** script cài của WakeMeOps chạy code từ xa với quyền root.\[20\] Hướng dẫn client bên dưới chỉ tải *khóa công khai* rồi kiểm tra fingerprint.

### 7. Đa kiến trúc, đa distro

- Cả ba tool đều là binary Go build tĩnh, nên chỉ cần **một suite `stable`, component `main`, `Architectures: amd64 arm64`**. Không cần tách theo codename (bookworm/trixie/jammy/noble).
- Package `Architecture` đặt đúng `amd64`/`arm64`. nFPM tự map từ GOARCH; với glab, file .deb upstream đã có sẵn trường này.\[47\]
- Không dùng `Architecture: all` cho binary.
- Debian version: `{upstream}-1` (ví dụ `8.30.1-1`). Khi chỉ sửa cách đóng gói thì tăng revision (`-2`). Không bao giờ ghi đè một file .deb đã publish cùng version, vì client sẽ gặp hash mismatch.
- Xung đột tên với gói distro (glab 1.53.0 trong Debian): version của bạn cao hơn nên APT tự chọn.\[22\] Nếu muốn chắc chắn, thêm `/etc/apt/preferences.d/duo-apt` với `Pin: origin apt.duo.example`, `Pin-Priority: 600`.

### 8. Có nên dùng giải pháp có sẵn thay vì tự build?

| Giải pháp | Có glab/gitleaks/osv-scanner? | Nhận xét |
|---|---|---|
| WakeMeOps | glab (trễ), **không** có gitleaks/osv-scanner | Như phân tích ở trên |
| Homebrew on Linux | Có cả ba (osv-scanner 2.7.0 trên Homebrew theo Repology) | Là cách cài glab "officially supported" theo GitLab; cập nhật nhanh; nhưng không phải apt, cần cài brew\[48\] |
| mise / aqua / ubi / eget | Cài từ GitHub/GitLab releases | aqua xác minh checksum/cosign/SLSA (registry của aqua chặn cả bản osv-scanner không qua kiểm tra integrity); tốt cho máy dev; không tích hợp `apt upgrade`/unattended-upgrades |
| Prebuilt-MPR | glab | Bên thứ ba, phạm vi hẹp |
| Gói distro | glab 1.53.0 (Debian), 1.36.0 (Ubuntu 24.04) | Quá cũ |
| Cloudsmith / packagecloud / Gemfury | Bạn tự upload | Hosted APT có sẵn signing; vẫn phải tự viết updater; có phí hoặc giới hạn gói free |

**Kết luận:**
- Nếu chỉ cần tool mới trên *máy cá nhân*, `mise`/`aqua` hoặc Homebrew là nhanh nhất và không cần hạ tầng.
- Nếu muốn `apt install`/`apt upgrade` trên nhiều máy, Dockerfile, CI runner, hoặc tận dụng unattended-upgrades, thì duo-apt-server là hợp lý. Chi phí xây dựng khoảng 1–2 ngày công.

## Details: Kiến trúc và kế hoạch triển khai duo-apt-server

### Sơ đồ

```
[Cloudflare Worker cron 15-30']  --(có version mới)-->  [GitLab Pipeline Trigger API]
        |  đọc state.json trên R2                            |
        v                                                     v
  GitHub/GitLab API / Atom                      GitLab CI job "build-publish":
                                                 1. updater.py: resolve latest, download
                                                 2. verify sha256 (+ slsa-verifier)
                                                 3. nfpm pkg | pass-through .deb
                                                 4. rclone sync pool từ R2 (cache)
                                                 5. apt-ftparchive -> Packages, Release
                                                 6. gpg -> InRelease, Release.gpg
                                                 7. upload pool/ trước, dists/ sau
                                                 8. cập nhật state.json
                                                        |
                                                        v
                                   Cloudflare R2 bucket "duo-apt" + custom domain apt.duo.example
                                                        |
                                                        v
                                   Client: /etc/apt/keyrings/duo-apt.asc + duo-apt.sources
```

Phương án đơn giản hơn (giai đoạn 1): bỏ Worker, dùng GitLab **Pipeline Schedule** mỗi 30–60 phút chạy thẳng `updater.py`. Nếu không có gì mới thì job thoát sớm.

### Cấu trúc thư mục

```
duo-apt-server/
├── tools.yaml                 # manifest các tool
├── scripts/
│   ├── updater.py             # resolve + download + verify + build
│   ├── publish.sh             # sync R2, apt-ftparchive, ký, upload
│   └── apt-ftparchive.conf
├── packaging/
│   └── nfpm.tmpl.yaml         # template nFPM dùng chung
├── keys/
│   └── duo-apt.asc            # KHÓA CÔNG KHAI (commit được)
├── worker/                    # (tùy chọn) Cloudflare Worker cron
│   ├── src/index.ts
│   └── wrangler.toml
├── install/
│   └── duo-apt.sources        # mẫu file cho client
└── .gitlab-ci.yml
```

### Manifest `tools.yaml`

```yaml
repo:
  origin: duo-apt
  label: Duo APT
  suite: stable
  component: main
  architectures: [amd64, arm64]
  maintainer: "Duo APT <apt@duo.example>"
  keep_versions: 20            # số version giữ lại mỗi tool

tools:
  - name: glab
    source: { type: gitlab, project: gitlab-org/cli }
    strategy: passthrough      # dùng nguyên .deb upstream
    asset: "glab_{version}_linux_{arch}.deb"
    arch_map: { amd64: amd64, arm64: arm64 }
    checksums: "checksums.txt"
    homepage: https://gitlab.com/gitlab-org/cli
    min_age_hours: 0

  - name: gitleaks
    source: { type: github, repo: gitleaks/gitleaks }
    strategy: repackage
    asset: "gitleaks_{version}_linux_{arch}.tar.gz"
    arch_map: { amd64: x64, arm64: arm64 }
    checksums: "gitleaks_{version}_checksums.txt"
    binary_in_archive: gitleaks
    install_as: /usr/bin/gitleaks
    summary: Detect secrets in git repos, files and stdin
    homepage: https://github.com/gitleaks/gitleaks
    license: MIT

  - name: osv-scanner
    source: { type: github, repo: google/osv-scanner }
    strategy: repackage
    asset: "osv-scanner_linux_{arch}"      # binary trần
    arch_map: { amd64: amd64, arm64: arm64 }
    checksums: "osv-scanner_SHA256SUMS"
    provenance: { type: slsa, file: multiple.intoto.jsonl, source_uri: github.com/google/osv-scanner }
    install_as: /usr/bin/osv-scanner
    summary: Vulnerability scanner using the OSV database
    homepage: https://github.com/google/osv-scanner
    license: Apache-2.0
```

Thêm tool mới = thêm một khối YAML. Phần lớn tool Go/Rust trên GitHub chỉ cần `asset`, `arch_map`, `checksums`.

### Template nFPM `packaging/nfpm.tmpl.yaml`

```yaml
name: "${PKG_NAME}"
arch: "${PKG_ARCH}"            # GOARCH: amd64 | arm64 -> nfpm tự map sang Debian
platform: linux
version: "${PKG_VERSION}"      # không có tiền tố 'v'
version_schema: semver
release: "${PKG_RELEASE}"      # 1, 2...
section: utils
priority: optional
maintainer: "${PKG_MAINTAINER}"
description: "${PKG_SUMMARY}"
homepage: "${PKG_HOMEPAGE}"
license: "${PKG_LICENSE}"
contents:
  - src: "${PKG_BINARY}"
    dst: "${PKG_INSTALL_AS}"
    file_info:
      mode: 0755
```

Lệnh build: `nfpm pkg --packager deb --config packaging/nfpm.tmpl.yaml --target out/`

### Updater `scripts/updater.py` (rút gọn)

```python
#!/usr/bin/env python3
import hashlib, json, os, pathlib, subprocess, tarfile, urllib.request, yaml

GH = "https://api.github.com"
GL = "https://gitlab.com/api/v4"
OUT = pathlib.Path("out"); OUT.mkdir(exist_ok=True)
STATE = pathlib.Path("state/state.json")
state = json.loads(STATE.read_text()) if STATE.exists() else {}

def get(url, headers=None):
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()

def gh_headers():
    h = {"Accept": "application/vnd.github+json", "User-Agent": "duo-apt"}
    if os.getenv("GITHUB_TOKEN"):
        h["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    return h

def latest(tool):
    s = tool["source"]
    if s["type"] == "github":
        rel = json.loads(get(f"{GH}/repos/{s['repo']}/releases/latest", gh_headers()))
        base = f"https∶//github.com/{s['repo']}/releases/download/{rel['tag_name']}"
        digests = {a["name"]: (a.get("digest") or "").removeprefix("sha256:") for a in rel["assets"]}
        return rel["tag_name"].lstrip("v"), base, digests
    proj = s["project"].replace("/", "%2F")
    rel = json.loads(get(f"{GL}/projects/{proj}/releases/permalink/latest"))
    tag = rel["tag_name"]
    return tag.lstrip("v"), f"https∶//gitlab.com/{s['project']}/-/releases/{tag}/downloads", {}

def sha256(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def verify(tool, version, base, digests, fname, path, workdir):
    sums_name = tool["checksums"].format(version=version)
    sums = (workdir / sums_name)
    sums.write_bytes(get(f"{base}/{sums_name}"))
    expected = None
    for line in sums.read_text().splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == fname:
            expected = parts[0]
    if not expected:
        raise SystemExit(f"{fname} không có trong {sums_name} -> dừng")
    actual = sha256(path)
    if actual != expected:
        raise SystemExit(f"SHA256 mismatch {fname}")
    if digests.get(fname) and digests[fname] != actual:
        raise SystemExit(f"GitHub API digest mismatch {fname}")
    prov = tool.get("provenance")
    if prov and prov["type"] == "slsa":
        pf = workdir / prov["file"]
        pf.write_bytes(get(f"{base}/{prov['file']}"))
        subprocess.run(["slsa-verifier", "verify-artifact", str(path),
                        "--provenance-path", str(pf),
                        "--source-uri", prov["source_uri"],
                        "--source-tag", f"v{version}"], check=True)

def build(tool, repo, version, base, digests):
    for deb_arch in repo["architectures"]:
        up_arch = tool["arch_map"][deb_arch]
        fname = tool["asset"].format(version=version, arch=up_arch)
        work = pathlib.Path("work") / tool["name"] / deb_arch; work.mkdir(parents=True, exist_ok=True)
        path = work / fname
        path.write_bytes(get(f"{base}/{fname}"))
        verify(tool, version, base, digests, fname, path, work)
        if tool["strategy"] == "passthrough":
            (OUT / f"{tool['name']}_{version}_{deb_arch}.deb").write_bytes(path.read_bytes())
            continue
        binary = path
        if fname.endswith(".tar.gz"):
            with tarfile.open(path) as t:
                t.extract(tool["binary_in_archive"], work, filter="data")
            binary = work / tool["binary_in_archive"]
        env = dict(os.environ, PKG_NAME=tool["name"], PKG_ARCH=deb_arch, PKG_VERSION=version,
                   PKG_RELEASE=str(tool.get("revision", 1)), PKG_MAINTAINER=repo["maintainer"],
                   PKG_SUMMARY=tool["summary"], PKG_HOMEPAGE=tool["homepage"],
                   PKG_LICENSE=tool.get("license", ""), PKG_BINARY=str(binary),
                   PKG_INSTALL_AS=tool["install_as"])
        subprocess.run(["nfpm", "pkg", "--packager", "deb",
                        "--config", "packaging/nfpm.tmpl.yaml", "--target", str(OUT)],
                       env=env, check=True)

cfg = yaml.safe_load(open("tools.yaml"))
changed = False
for tool in cfg["tools"]:
    version, base, digests = latest(tool)
    if state.get(tool["name"]) == version:
        continue
    print(f"[new] {tool['name']} {state.get(tool['name'])} -> {version}")
    build(tool, cfg["repo"], version, base, digests)
    state[tool["name"]] = version
    changed = True

STATE.parent.mkdir(exist_ok=True)
STATE.write_text(json.dumps(state, indent=2))
pathlib.Path("changed").write_text("1" if changed else "0")
```

Ghi chú:
- Trường `digest` của asset GitHub đã được các dự án khác dùng để đối chiếu với `osv-scanner_SHA256SUMS`.\[43\]\[44\]
- Có thể mở rộng `latest()` để lấy *nhiều* release gần nhất, phòng trường hợp upstream ra 2 bản giữa hai lần poll. Nên thêm `min_age_hours` và bỏ qua prerelease.

### Sinh index + ký `scripts/publish.sh`

```bash
#!/usr/bin/env bash
set -euo pipefail
REPO=public
R2="r2:duo-apt"          # rclone remote (provider = Cloudflare)

# 1. Lấy pool hiện có (nguồn sự thật = R2)
rclone copy "$R2/pool" "$REPO/pool" --fast-list
# 2. Đưa gói mới vào pool/main/<chữ cái đầu>/<tên>/
for deb in out/*.deb; do
  name=$(dpkg-deb -f "$deb" Package)
  dest="$REPO/pool/main/${name:0:1}/$name"
  mkdir -p "$dest"
  [ -e "$dest/$(basename "$deb")" ] && { echo "đã tồn tại, bỏ qua (không ghi đè)"; continue; }
  cp "$deb" "$dest/"
done
# 3. Sinh Packages cho từng arch
for arch in amd64 arm64; do
  d="$REPO/dists/stable/main/binary-$arch"; mkdir -p "$d"
  (cd "$REPO" && apt-ftparchive --arch "$arch" packages pool/main) > "$d/Packages"
  gzip -9kf "$d/Packages"; xz -kf "$d/Packages"
done
# 4. Release + ký
apt-ftparchive -c scripts/apt-ftparchive.conf release "$REPO/dists/stable" > "$REPO/dists/stable/Release"
export GNUPGHOME=$(mktemp -d)
gpg --batch --import "$APT_SIGNING_KEY"           # biến CI kiểu File
KEYID=$(gpg --list-secret-keys --with-colons | awk -F: '/^fpr/{print $10; exit}')
gpg --batch --yes -u "$KEYID" --clearsign -o "$REPO/dists/stable/InRelease" "$REPO/dists/stable/Release"
gpg --batch --yes -u "$KEYID" -abs -o "$REPO/dists/stable/Release.gpg" "$REPO/dists/stable/Release"
rm -rf "$GNUPGHOME"
# 5. Upload: pool trước, dists sau (tránh client thấy index trỏ tới file chưa có)
rclone copy "$REPO/pool" "$R2/pool" --header-upload "Cache-Control: public, max-age=31536000, immutable"
rclone copy "$REPO/dists" "$R2/dists" --header-upload "Cache-Control: public, max-age=60"
rclone copyto keys/duo-apt.asc "$R2/duo-apt.asc"
```

`scripts/apt-ftparchive.conf`:

```
APT::FTPArchive::Release::Origin "duo-apt";
APT::FTPArchive::Release::Label "Duo APT";
APT::FTPArchive::Release::Suite "stable";
APT::FTPArchive::Release::Codename "stable";
APT::FTPArchive::Release::Architectures "amd64 arm64";
APT::FTPArchive::Release::Components "main";
APT::FTPArchive::Release::Description "Duo self-hosted APT repo for CLI tools";
```

Cấu hình rclone cho R2 (biến môi trường trong CI):

```
RCLONE_CONFIG_R2_TYPE=s3
RCLONE_CONFIG_R2_PROVIDER=Cloudflare
RCLONE_CONFIG_R2_ACCESS_KEY_ID=...        # R2 API token (Object Read & Write, chỉ bucket duo-apt)
RCLONE_CONFIG_R2_SECRET_ACCESS_KEY=...
RCLONE_CONFIG_R2_ENDPOINT=https://<ACCOUNT_ID>.r2.cloudflarestorage.com
RCLONE_CONFIG_R2_REGION=auto
```

### Pipeline `.gitlab-ci.yml`

```yaml
stages: [update]

variables:
  NFPM_VERSION: "2.43.0"          # pin version, kiểm tra bản mới nhất khi triển khai
  SLSA_VERIFIER_VERSION: "2.7.1"  # pin version

build-publish:
  stage: update
  image: debian:trixie-slim
  rules:
    - if: $CI_PIPELINE_SOURCE == "schedule"
    - if: $CI_PIPELINE_SOURCE == "trigger"
    - if: $CI_PIPELINE_SOURCE == "web"
  resource_group: apt-publish        # chỉ một job publish tại một thời điểm
  before_script:
    - apt-get update -qq && apt-get install -y -qq --no-install-recommends
        ca-certificates curl gnupg apt-utils xz-utils rclone python3 python3-yaml git
    - curl -fsSLo /tmp/nfpm.deb "https://github.com/goreleaser/nfpm/releases/download/v${NFPM_VERSION}/nfpm_${NFPM_VERSION}_amd64.deb"
    - dpkg -i /tmp/nfpm.deb
    - curl -fsSLo /usr/local/bin/slsa-verifier "https://github.com/slsa-framework/slsa-verifier/releases/download/v${SLSA_VERIFIER_VERSION}/slsa-verifier-linux-amd64"
    - chmod +x /usr/local/bin/slsa-verifier
    # Nên pin sha256 của nfpm và slsa-verifier ở đây (sha256sum -c)
  script:
    - mkdir -p state && rclone copyto r2:duo-apt/state/state.json state/state.json || true
    - python3 scripts/updater.py
    - if [ "$(cat changed)" = "1" ]; then bash scripts/publish.sh; rclone copyto state/state.json r2:duo-apt/state/state.json; else echo "Không có version mới"; fi
```

Thiết lập trong GitLab:
- **CI/CD → Variables:** `APT_SIGNING_KEY` (type File, Protected, Masked), các `RCLONE_CONFIG_R2_*` (Protected, Masked), `GITHUB_TOKEN` (fine-grained PAT chỉ đọc public repo, dùng để tăng rate limit).
- **Build → Pipeline schedules:** cron `*/30 * * * *`, branch `main`. Có thể tạo nhanh bằng `glab schedule create --cron "*/30 * * * *" --description "poll upstream" --ref main`.\[49\]
- `resource_group` đảm bảo hai pipeline không ghi đè index của nhau.

Biến thể GitHub Actions (nếu muốn): `on: schedule: - cron: "*/30 * * * *"` cộng `workflow_dispatch`, `concurrency: apt-publish`, và dùng `GITHUB_TOKEN` (1.000 request/giờ/repo).\[50\] Các bước giống hệt.

### (Tùy chọn) Cloudflare Worker cron để tiết kiệm CI minutes

```ts
// worker/src/index.ts
export default {
  async scheduled(_e: ScheduledEvent, env: Env) {
    const state = await (await env.BUCKET.get("state/state.json"))?.json<Record<string,string>>() ?? {};
    const checks: [string, string][] = [
      ["gitleaks", "https://api.github.com/repos/gitleaks/gitleaks/releases/latest"],
      ["osv-scanner", "https://api.github.com/repos/google/osv-scanner/releases/latest"],
      ["glab", "https://gitlab.com/api/v4/projects/gitlab-org%2Fcli/releases/permalink/latest"],
    ];
    let dirty = false;
    for (const [name, url] of checks) {
      const r = await fetch(url, { headers: { "User-Agent": "duo-apt", Authorization: `Bearer ${env.GH_TOKEN}` } });
      const tag = ((await r.json()) as any).tag_name?.replace(/^v/, "");
      if (tag && state[name] !== tag) dirty = true;
    }
    if (dirty) {
      const body = new FormData();
      body.append("token", env.GITLAB_TRIGGER_TOKEN);
      body.append("ref", "main");
      await fetch(`https://gitlab.com/api/v4/projects/${env.GITLAB_PROJECT_ID}/trigger/pipeline`, { method: "POST", body });
    }
  },
};
```

Trong `wrangler.toml`: `[triggers] crons = ["*/15 * * * *"]` và binding R2 `BUCKET` trỏ vào bucket `duo-apt`. (Chỉ gửi header Authorization tới GitHub; với GitLab có thể bỏ.)

### Tạo khóa ký (làm một lần, trên máy tin cậy)

```bash
gpg --quick-gen-key "Duo APT Signing <apt@duo.example>" ed25519 sign 2y
gpg --armor --export apt@duo.example > keys/duo-apt.asc          # commit file này
gpg --armor --export-secret-keys apt@duo.example > duo-apt.secret.asc  # đưa vào biến CI rồi xóa bản cục bộ / cất offline
gpg --fingerprint apt@duo.example                                  # công bố fingerprint trong README
```

Đặt hạn 2 năm và lên lịch gia hạn (`gpg --quick-set-expire`), sau đó publish lại khóa công khai. Nếu client chạy APT/gpgv rất cũ, dùng `rsa4096` thay cho `ed25519`.

### Hướng dẫn cài cho client (thay cho `curl | sudo bash`)

```bash
sudo install -d -m 0755 /etc/apt/keyrings
curl -fsSL https://apt.duo.example/duo-apt.asc | sudo tee /etc/apt/keyrings/duo-apt.asc >/dev/null
gpg --show-keys /etc/apt/keyrings/duo-apt.asc     # so fingerprint với README trước khi tin
sudo tee /etc/apt/sources.list.d/duo-apt.sources >/dev/null <<'EOF'
Types: deb
URIs: https://apt.duo.example
Suites: stable
Components: main
Architectures: amd64 arm64
Signed-By: /etc/apt/keyrings/duo-apt.asc
EOF
sudo apt update
sudo apt install glab gitleaks osv-scanner
```

Dọn cài đặt cũ:
- `sudo rm /usr/local/bin/gitleaks /usr/local/bin/osv-scanner`. Các file này nằm trước `/usr/bin` trong `PATH` và sẽ che bản do apt cài.
- Gỡ WakeMeOps: xóa file nguồn trong `/etc/apt/sources.list.d/` và khóa tương ứng.

Tự cập nhật hằng ngày: thêm vào `/etc/apt/apt.conf.d/52duo-apt`:

```
Unattended-Upgrade::Origins-Pattern { "origin=duo-apt,suite=stable"; };
```

Cài phiên bản cụ thể (vì pool giữ lịch sử): `sudo apt install glab=1.134.0`. Với gói tự build: `gitleaks=8.30.1-1`.

### Kế hoạch triển khai theo bước

1. **Ngày 0 – hạ tầng:**
   - Tạo bucket R2 `duo-apt` và gắn custom domain `apt.duo.example` (không dùng r2.dev).
   - Tạo R2 API token giới hạn đúng bucket.
   - Tạo khóa GPG và đưa bí mật vào biến CI.
2. **Ngày 0 – repo:** khởi tạo `duo-apt-server` trên GitLab với cấu trúc ở trên. Commit `tools.yaml` có 3 tool, `keys/duo-apt.asc`, các script và `.gitlab-ci.yml`.
3. **Ngày 1 – chạy thủ công:** chạy pipeline (Run pipeline). Kiểm tra `https://apt.duo.example/dists/stable/InRelease` và cài thử trên một container `debian:trixie` và `ubuntu:24.04` cho cả amd64 và arm64 (dùng runner arm hoặc qemu).
4. **Ngày 1 – tự động:** bật Pipeline Schedule 30 phút. Sau khi ổn định, chuyển sang Worker cron + trigger nếu thấy tốn CI minutes.
5. **Vận hành:**
   - Thêm job dọn dẹp hằng tuần, giữ `keep_versions` bản mỗi tool rồi sinh lại index.
   - Gửi cảnh báo khi pipeline fail (email/Slack của GitLab). Nếu updater fail do asset đổi tên (bài học từ WakeMeOps), bạn biết ngay thay vì trễ âm thầm hàng tháng.
   - Thêm job "smoke test" chạy `apt install` + `<tool> --version` trong container sau mỗi lần publish.
6. **Thêm tool mới:**
   - Thêm một khối vào `tools.yaml`: chọn `strategy` (passthrough nếu upstream có .deb, repackage nếu không), xác định `asset`, `arch_map`, `checksums` và `provenance` nếu có.
   - Mở MR. Pipeline MR có thể chạy `updater.py --dry-run` để kiểm tra URL resolve được.

## Recommendations

1. **Đừng fork WakeMeOps.** Mượn ý tưởng blueprint, nhưng tự viết updater kiểu "luôn lấy latest" và để pipeline fail ầm ĩ khi không resolve được asset.
2. **glab: pass-through .deb chính thức. gitleaks/osv-scanner: repackage bằng nFPM.** Bật `slsa-verifier` cho osv-scanner. Với gitleaks, checksum là mức tối đa có thể.
3. **Host trên Cloudflare R2 + custom domain**, set Cache-Control khác nhau cho `dists/` và `pool/`. Tránh GitHub/GitLab Pages vì giới hạn 1 GB.
4. **Poll mỗi 30 phút** (hoặc 15 phút bằng Worker). Luôn dùng token khi gọi GitHub API.
5. **Client dùng `/etc/apt/keyrings` + `.sources` + `Signed-By`.** Công bố fingerprint và không bao giờ hướng dẫn `curl | sudo bash`.
6. Nếu chỉ phục vụ chính máy bạn và không cần apt, hãy cân nhắc `mise`/`aqua` trước khi bỏ công dựng hạ tầng.

## Caveats

- Ngày phát hành chính xác của glab 1.135.0 chỉ xác nhận gián tiếp (Chocolatey ghi 3/12/2026, gói Arch cập nhật 3/12/2026).\[11\]\[51\] Trang releases của GitLab không render được khi truy cập trực tiếp.
- Giải thích "WakeMeOps chậm vì đổi tên asset/semver/review" là suy luận từ lịch sử version và tài liệu của họ, chưa được upciti xác nhận.
- Tình trạng "không có APT repo chính thức cho glab" dựa trên tài liệu cài đặt của gitlab-org/cli ở thời điểm nghiên cứu. GitLab có thể thay đổi; hãy kiểm tra lại `docs/installation_options.md` trước khi quyết định.
- Giới hạn của Cloudflare Pages (20.000 file ở gói Free, 25 MiB mỗi asset) lấy từ tài liệu Cloudflare Pages Limits. Giá R2 lấy từ trang R2 Pricing của Cloudflare (cập nhật 30/10/2026). Giới hạn GitHub Pages được trích lại qua các trang thứ cấp (figment.so, convika.com) dẫn tài liệu chính thức, chưa đối chiếu trực tiếp với docs.github.com. Giới hạn GitLab Pages và rate limit GitHub lấy từ tài liệu chính thức hoặc bản trích dẫn tài liệu chính thức.
- Version nFPM/slsa-verifier trong ví dụ CI chỉ để minh họa. Hãy pin theo bản mới nhất kèm SHA-256 khi triển khai.
- Endpoint GitLab `releases/permalink/latest` và trường `digest` của asset GitHub là API tương đối mới. Nếu không có, dùng `/releases?per_page=1` và bỏ bước đối chiếu digest.

## Sources

1. Cloudflare Developer Platform
2. [Home - WakeMeOps](https://docs.wakemeops.com/)
3. [GitHub - upciti/ops2deb: Generate Debian packages for common devops tools such as kubectl, kustomize, helm, ... · GitHub](https://github.com/upciti/ops2deb/tree/main)
4. [GitHub - upciti/wakemebot: Bunch of tools needed in wakemeops CI pipelines · GitHub](https://github.com/upciti/wakemebot)
5. [Upciti · GitHub](https://github.com/upciti)
6. [wakemebot - WakeMeOps](https://docs.wakemeops.com/packages/wakemebot/)
7. [wakemebot](https://kandi.openweaver.com/python/upciti/wakemebot)
8. [Upciti / wakemeops-ci · GitLab](https://gitlab.com/upciti/wakemeops-ci)
9. [wakemeops/blueprints/dev/glab/ops2deb.yml at main · upciti/wakemeops · GitHub](https://github.com/upciti/wakemeops/blob/main/blueprints/dev/glab/ops2deb.yml)
10. [Releases · GitLab.org / cli · GitLab](https://gitlab.com/gitlab-org/cli/-/releases)
11. [Chocolatey Software](https://community.chocolatey.org/packages/glab)
12. [glab - WakeMeOps](https://docs.wakemeops.com/packages/glab/)
13. [Overview - WakeMeOps](https://docs.wakemeops.com/packages/)
14. [How to Scan Your Repo for Vulnerabilities for Free With AI Agents](https://sharkly.ai/blog/scan-your-repo-for-vulnerabilities-free-ai-agents/)
15. [osv-scanner · Actions · GitHub Marketplace · GitHub](https://github.com/marketplace/actions/osv-scanner)
16. [Package registry · GitLab.org / cli · GitLab](https://gitlab.com/gitlab-org/cli/-/packages/34364116)
17. [glab/docs/installation\_options.md at main · kaisenlinux/glab · GitHub](https://github.com/kaisenlinux/glab/blob/main/docs/installation_options.md)
18. [docs/installation\_options.md · main · GitLab.org / cli · GitLab](https://gitlab.com/gitlab-org/cli/-/blob/main/docs/installation_options.md)
19. [GitLab.org / cli · GitLab](https://gitlab.com/gitlab-org/cli)
20. [superpowers-plus/skills/engineering/gitlab-cli/reference.md at main · bordenet/superpowers-plus · GitHub](https://github.com/bordenet/superpowers-plus/blob/main/skills/engineering/gitlab-cli/reference.md)
21. [DEV Community](https://dev.to/abbazs/how-to-install-glab-cli-for-gitlab-on-ubuntu-using-apt-40b0)
22. [Install glab with Homebrew, apk, chocolatey, apt, dnf, MacPorts, Nix, pacman, zypper, scoop, winget](https://pkg.so/brew/glab/)
23. [GitHub - ElFalillo/gitleaks-playbook · GitHub](https://github.com/ElFalillo/gitleaks-playbook)
24. [Gitleaks: scan a repo for secrets, and what it misses](https://dopbase.com/blog/gitleaks)
25. [Add pinned, verified osv-scanner installer to the tool list by guybeju · Pull Request #98 · guybeju/firstmate · GitHub](https://github.com/guybeju/firstmate/pull/98)
26. [Installation](https://google.github.io/osv-scanner/installation/)
27. [Ubuntu Manpage: aptly - Debian repository management tool](https://manpages.ubuntu.com/manpages/xenial/man1/aptly.1.html)
28. [aptly - aptly publish snapshot](https://www.aptly.info/doc/aptly/publish/snapshot/)
29. [Max artifact size on self-hosted runners - How to Use GitLab - GitLab Forum](https://forum.gitlab.com/t/max-artifact-size-on-self-hosted-runners/120931)
30. [Error: "413 Request Entity Too Large Error" when uploading artifacts](https://support.gitlab.com/hc/en-us/articles/23156779679004-Error-413-Request-Entity-Too-Large-Error-when-uploading-artifacts)
31. [Artifact and pages size limits are not consistent](https://gitlab.com/gitlab-org/gitlab/-/issues/2823)
32. [Gitlab.com Pages + CI + "too large archive"](https://forum.gitlab.com/t/gitlab-com-pages-ci-too-large-archive/55963)
33. [Publishing to S3 - OmniPackage documentation](https://docs.omnipackage.org/guides/s3_repository/)
34. [GitHub API Rate Limit Guide: Best Practices for AI Agents](https://fast.io/resources/github-api-rate-limiting-strategies/)
35. [Rate limits for the REST API - GitHub Docs](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api)
36. [GitHub API rate limit exceeded in Actions - DEV Community](https://dev.to/kalemi/github-api-rate-limit-exceeded-in-actions-1ec1)
37. [Actions limits - GitHub Docs](https://docs.github.com/en/actions/reference/limits)
38. [APT repository keys without apt-key: keyrings and Signed-By](https://www.pgp.net/guides/apt-repository-keys)
39. [Adding a third-party apt repository safely with signed-by](https://safeguard.sh/resources/blog/signed-apt-repository-signed-by-instead-of-apt-key)
40. [sources.list and signed-by: add an apt repo](https://www.cloudrepo.io/guides/apt-sources-list)
41. [Exploring APT: Repository Trust, Keyrings and Safe Package Management](https://blog.anass.ch/posts/exploring_apt/)
42. [deb822 Source Format (.sources)](https://www.debian.club/en/administration/deb822)
43. [chore(toolchain): pin osv-scanner 2.7.1 by constantin-jais · Pull Request #303 · libre-ai/project-governance · GitHub](https://github.com/libre-ai/project-governance/pull/303)
44. [fix(ci): bump osv-scanner to v2.7.1 for OSV severity source field by mfreeman451 · Pull Request #7141 · carverauto/serviceradar · GitHub](https://github.com/carverauto/serviceradar/pull/7141)
45. [fix(ci-gate): verify the gitleaks download against its release sha256 before unpacking by grant-phillips · Pull Request #80 · fulcrum-labs/shared-workflows · GitHub](https://github.com/fulcrum-labs/shared-workflows/pull/80)
46. [Take osv-scanner from the sbom-tools osv bundle by vpetersson-bot · Pull Request #2003 · sbomify/sbomify · GitHub](https://github.com/sbomify/sbomify/pull/2003)
47. [Configuration - nFPM - GoReleaser](https://nfpm.goreleaser.com/docs/configuration/)
48. [osv-scanner package versions - Repology](https://repology.org/project/osv-scanner/versions)
49. [Gitlab von der Kommandozeile aus bedienen - zufallsheld](https://www.zufallsheld.de/2024/06/03/gitlab-von-der-cli-bedienen/)
50. [API Rate Limit Exceeded in GitHub Actions: Fixes](https://compiler.dev/errors/api-rate-limit-exceeded)
51. [\[Git\]\[archlinux/packaging/packages/glab\]\[main\] upgpkg: 1.135.0-1](http://www.mail-archive.com/arch-commits@lists.archlinux.org/msg1267352.html)
