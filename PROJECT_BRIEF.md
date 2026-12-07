# PROJECT_BRIEF — duo-apt-server

> **Vai trò của file này:** nguồn sự thật (source of truth) cao nhất của dự án. Mọi session Claude đều phải đọc file này trước khi làm bất cứ việc gì.
> **Thứ tự ưu tiên khi có mâu thuẫn:** `PROJECT_BRIEF.md` > `docs/decisions/ADR-*.md` > `docs/ARCHITECTURE.md` > `docs/handoff/` mới nhất > báo cáo nghiên cứu (chỉ là bằng chứng nền).
> **Báo cáo nghiên cứu có 2 bản:** `duo-apt-server_ Xây dựng APT repository tự host, tự động theo dõi bản phát hành glab, gitleaks, osv-scanner.md` (bản gốc người dùng xuất từ Artifact — đầy đủ bằng chứng và nguồn) và `RESEARCH_REPORT.md` (bản sao có chú thích các phần đã bị loại bỏ). Đọc cả hai; không sửa nội dung hai file này.
> **Ngôn ngữ:** tài liệu dự án viết tiếng Việt; goal prompt cho session viết bằng **tiếng Anh (US)**.
> **Ngày lập:** 05/12/2026 · **Trạng thái:** đã chốt quyết định, chưa viết code, chưa tạo tài nguyên cloud.

---

## 0. Đọc nhanh (TL;DR)

- **Mục tiêu:** một APT repository cá nhân, tự động cập nhật `glab`, `gitleaks`, `osv-scanner` (mở rộng được cho tool khác), cài bằng `apt install` / nâng cấp bằng `apt upgrade`, **chi phí $0**.
- **Kiến trúc chốt:** GitLab Free (source + CI) → **Pipeline Schedule mỗi 3 ngày** + chạy tay khi cần → updater Python → verify SHA-256 (+ SLSA cho osv-scanner) → glab pass-through `.deb`, gitleaks/osv-scanner repackage bằng nFPM → `apt-ftparchive` → ký GPG → **Cloudflare R2** (pool/dists).
- **Retention:** chỉ giữ **3 bản stable mới nhất thực sự** của mỗi package (đủ amd64 + arm64). Bản cũ bị gỡ khỏi index ngay, xóa file sau grace period ≥ 24 giờ.
- **Đã loại bỏ:** Cloudflare Worker Cron, polling 15–30 phút, GitLab Pipeline Trigger API, giữ toàn bộ lịch sử, full sync pool mỗi lần chạy, VPS, mọi dịch vụ trả phí.
- **Cách làm việc:** theo Phase (mục 9), có **harness** (mục 10): ngân sách context 300K/400K, handoff bằng Markdown, goal prompt < 4.000 ký tự cho session sau (mục 12).

---

## 1. Bối cảnh và vấn đề

- Đang cài `glab` qua WakeMeOps → chạy được nhưng **trễ nhiều bản** so với upstream (05/12/2026: WakeMeOps 1.130.0, upstream 1.135.0).
- `gitleaks` và `osv-scanner` đang cài tay vào `/usr/local/bin` bằng `curl` → **không có cơ chế cập nhật**. WakeMeOps không có hai gói này.
- Script cài WakeMeOps dùng `curl | sudo bash` → không chấp nhận.
- Chi tiết nghiên cứu, bằng chứng, nguồn: `duo-apt-server_ Xây dựng APT repository tự host, tự động theo dõi bản phát hành glab, gitleaks, osv-scanner.md` (bản gốc) và `RESEARCH_REPORT.md` (bản có chú thích).

---

## 2. Quyết định đã chốt (không thay đổi nếu không có lý do kỹ thuật rõ ràng + ADR)

| Thành phần | Quyết định |
|---|---|
| Hosting | **Cloudflare R2 Standard**, bucket riêng cho repo |
| Release monitoring | **GitLab Pipeline Schedule mỗi 3 ngày** + manual run. Không Worker, không Trigger API |
| CI/CD | **GitLab CI trên GitLab Free shared runners** |
| Concurrency | `resource_group: apt-publish` |
| glab | **Pass-through `.deb` chính thức** (không sửa nội dung) |
| gitleaks | Repackage bằng **nFPM** |
| osv-scanner | Repackage bằng **nFPM** |
| Package indexing | **apt-ftparchive** |
| Repository signing | **GPG** → `InRelease` + `Release.gpg` |
| Upstream verification | **SHA-256** (fail closed) |
| osv-scanner provenance | **SLSA verification** (`slsa-verifier`) |
| Client keyring | `/etc/apt/keyrings/duo-apt.asc` |
| APT source | **deb822** `/etc/apt/sources.list.d/duo-apt.sources` |
| Suite / Component | `stable` / `main` |
| Architectures | `amd64`, `arm64` |
| Layout | Debian `pool/` + `dists/` |
| Retention | **3 bản stable mới nhất / package**, grace ≥ 24h trước khi xóa file |

---

## 3. Kiến trúc cuối cùng

```
GitLab Pipeline Schedule (cron, 3 ngày/lần, UTC)  ── hoặc ──  Run pipeline (manual)
                         │
                         ▼
   job "update" (resource_group: apt-publish, image pin bằng digest)
   ┌──────────────────────────────────────────────────────────────────────┐
   │ 1. Đọc state đang publish: dists/stable/main/binary-*/Packages        │
   │    + state/retirements.json (từ R2)                                   │
   │ 2. Gọi API upstream → 3 bản stable mới nhất (theo semver) mỗi tool    │
   │ 3. So sánh desired vs published (+ retirement đến hạn)                │
   │    → không có gì thay đổi: EXIT 0 (không cài tool, không build,       │
   │      không ghi R2)                                                    │
   │ 4. Cài toolchain đã pin + verify checksum của chính toolchain         │
   │ 5. Chỉ tải package/arch còn thiếu → verify SHA-256 (+ SLSA)           │
   │ 6. glab: giữ nguyên .deb │ gitleaks/osv-scanner: nfpm                 │
   │ 7. Sinh index mới (apt-ftparchive), Acquire-By-Hash                   │
   │ 8. Ký InRelease + Release.gpg (GNUPGHOME tạm, xóa sau job)            │
   │ 9. Upload pool/ mới (immutable, không ghi đè)                         │
   │10. Upload by-hash → Packages* → Release/Release.gpg → InRelease (cuối)│
   │11. Ghi retirements mới; xóa file đã quá grace period                  │
   └──────────────────────────────────────────────────────────────────────┘
                         │
                         ▼
   Cloudflare R2 bucket (Standard) ── custom domain (nếu có zone sẵn) ── client apt
```

**Nguyên tắc:** R2 là nơi lưu trữ chính thức. Không có database, không có CI artifact lưu trạng thái lâu dài. Trạng thái = index đang publish + `state/retirements.json`.

---

## 4. Retention 3 phiên bản — thiết kế và tính khả thi

**Yêu cầu:** giữ đúng 3 bản stable mới nhất *thực sự* của upstream, kể cả khi upstream ra nhiều bản giữa hai lần chạy.

**Thuật toán (mỗi tool, độc lập):**
1. Lấy danh sách release từ API (không dùng `latest`):
   - GitHub: `GET /repos/{repo}/releases?per_page=30` → loại `draft == true`, `prerelease == true`.
   - GitLab: `GET /projects/gitlab-org%2Fcli/releases?per_page=30` → loại `upcoming_release == true`.
   - Cả hai: loại tag có hậu tố prerelease theo semver (`-rc`, `-beta`, …); tag không parse được semver → bỏ qua + log cảnh báo.
2. Sắp xếp theo **semver** (không theo ngày — upstream có thể ra bản vá cho nhánh cũ sau bản mới). Lấy top 3 = **desired set D**.
3. **Published set P** = các (package, version, arch) trong `Packages` hiện tại trên R2.
4. Build `D \ P` (đủ cả amd64 + arm64; thiếu asset của một arch → fail closed cho tool đó).
5. `P \ D` → **gỡ khỏi index ngay** trong lần publish này, ghi vào `state/retirements.json` kèm thời điểm.
6. File trong `retirements.json` có tuổi ≥ `grace_hours` (24) → xóa khỏi R2 ở lần chạy sau. Với lịch 3 ngày, grace thực tế ≈ 3 ngày (≥ 24h, an toàn). Manual run sớm vẫn tôn trọng mốc 24h.

**Khả thi:** 30 release/trang dư cho mọi trường hợp (glab ~1–2 bản/tuần → tối đa ~6 bản trong 3 ngày nghỉ dài nhất là 4 ngày). Nếu cả trang 30 đều là prerelease (không thực tế) → fail rõ ràng thay vì lấy sai. Lần chạy đầu sẽ build 3 bản × 2 arch × 3 tool = 18 gói.

**Bất biến (invariants) — phải có test:**
- Không bao giờ ghi đè `.deb` đã publish cùng `Package`/`Version`/`Architecture` (dùng `rclone --immutable` hoặc kiểm tra tồn tại trước). Nếu upstream thay đổi nội dung cùng version → **fail**, không ghi đè.
- Index mới không được tham chiếu tới file chưa upload xong.
- Gói đã ra khỏi retention không còn trong bất kỳ `Packages` nào.
- Không prerelease/draft nào xuất hiện trong repo.

**Câu hỏi mở cho Phase 1 (ADR):** sinh `Packages` bằng cách (a) tải lại các `.deb` còn giữ (≤ 18 file, ~200 MB, đơn giản, tốn CI time) hay (b) giữ stanza cũ từ `Packages` hiện tại + `apt-ftparchive` chỉ cho gói mới rồi merge (không tải pool, phức tạp hơn). Khuyến nghị ban đầu: (b) nếu test chứng minh output tương đương `apt-ftparchive` chạy trên toàn pool; nếu không, (a).

---

## 5. Lịch chạy và CI

- **Schedule:** cron theo ngày trong tháng, timezone UTC. Ví dụ người dùng đưa: `0 3 */3 * *`. Khuyến nghị lệch phút để tránh giờ cao điểm: `17 3 */3 * *`.
  - Ghi rõ: đây **không phải timer 72 giờ tuyệt đối**. `*/3` chạy các ngày 1, 4, 7, …, 28, 31 → cuối tháng có khoảng cách 1–3 ngày (vd ngày 31 → ngày 1).
- **Manual run:** `rules: $CI_PIPELINE_SOURCE == "web"` (và `"schedule"`). Không có rule `trigger`.
- **Thoát sớm:** bước so sánh desired/published chạy trước khi cài nFPM/slsa-verifier/rclone nặng; không có thay đổi → exit 0, không ghi R2.
- **Chỉ build phần thay đổi:** theo `D \ P` ở mục 4.
- **Không tạo artifact CI** (trừ khi debug tạm thời, `expire_in` ngắn).
- **MR pipeline:** chỉ job `validate` nhẹ (lint YAML, unit test offline, `--dry-run`), chạy khi đổi `tools.yaml`/scripts. Test nặng (podman smoke test) chạy **local** để tiết kiệm compute minutes.
- **Thông báo lỗi:** dùng email mặc định khi pipeline fail của GitLab (miễn phí). Không thêm dịch vụ giám sát.
- **Lỗi một tool:** cô lập theo tool — tool lỗi giữ nguyên trạng thái đang publish, các tool khác vẫn publish; job kết thúc **exit ≠ 0** để có email báo lỗi. (Xác nhận trong ADR Phase 1.)

---

## 6. `tools.yaml` (bản chốt, mẫu)

```yaml
repo:
  origin: duo-apt
  label: Duo APT
  suite: stable
  codename: stable
  component: main
  architectures: [amd64, arm64]
  maintainer: "Duo APT <apt@REPLACE.example>"   # chốt ở Phase 3
  retention:
    keep: 3            # số bản stable mới nhất mỗi package
    grace_hours: 24    # tối thiểu trước khi xóa file khỏi R2

tools:
  - name: glab
    source: { type: gitlab, project: gitlab-org/cli }
    strategy: passthrough
    asset: "glab_{version}_linux_{arch}.deb"
    arch_map: { amd64: amd64, arm64: arm64 }
    checksums: "checksums.txt"
    homepage: https://gitlab.com/gitlab-org/cli

  - name: gitleaks
    source: { type: github, repo: gitleaks/gitleaks }
    strategy: repackage
    asset: "gitleaks_{version}_linux_{arch}.tar.gz"
    arch_map: { amd64: x64, arm64: arm64 }
    checksums: "gitleaks_{version}_checksums.txt"
    binary_in_archive: gitleaks
    install_as: /usr/bin/gitleaks
    revision: 1
    summary: Detect secrets in git repos, files and stdin
    homepage: https://github.com/gitleaks/gitleaks
    license: MIT

  - name: osv-scanner
    source: { type: github, repo: google/osv-scanner }
    strategy: repackage
    asset: "osv-scanner_linux_{arch}"
    arch_map: { amd64: amd64, arm64: arm64 }
    checksums: "osv-scanner_SHA256SUMS"
    provenance: { type: slsa, file: multiple.intoto.jsonl, source_uri: github.com/google/osv-scanner }
    install_as: /usr/bin/osv-scanner
    revision: 1
    summary: Vulnerability scanner using the OSV database
    homepage: https://github.com/google/osv-scanner
    license: Apache-2.0
```

Đã bỏ: `keep_versions: 20`, `min_age_hours` (không cần với lịch 3 ngày; có thể thêm lại sau nếu có lý do).

---

## 7. R2: publish, Cache-Control, chi phí request

- **Thứ tự upload:** `pool/` mới → `dists/.../by-hash/SHA256/*` → `Packages`, `Packages.gz`, `Packages.xz` → `Release`, `Release.gpg` → **`InRelease` cuối cùng**. Bật `Acquire-By-Hash: yes` trong `Release` để client không bị "Hash Sum mismatch" khi cache lệch.
- **Cache-Control:** `pool/` và `by-hash/` = `public, max-age=31536000, immutable`; `dists/` (trừ by-hash) = `public, max-age=60` (hoặc `no-cache`). Kiểm tra cache rule của Cloudflare cho custom domain ở Phase 3.
- **Tránh Class A vô ích:** không `rclone sync` toàn bucket; không list cả bucket mỗi lần chạy (dùng `Packages` làm danh mục); chỉ upload object mới/đổi; không re-upload `pool/`.
- **Xóa:** chỉ qua cơ chế retirement (mục 4). Không dùng R2 lifecycle rule để xóa gói (dễ xóa nhầm gói còn trong index). Chỉ giữ lifecycle mặc định cho multipart upload dang dở.
- **Domain:** trước tiên kiểm tra (read-only, qua Cloudflare MCP) xem tài khoản đã có zone/domain nào dùng được cho subdomain kiểu `apt.<domain>`. **Không mua domain.** Nếu không có: trình bày phương án cho người dùng (vd `r2.dev` — bị rate-limit, Cloudflare ghi là không dành cho production; chấp nhận được cho dùng cá nhân hay không là quyết định của người dùng) rồi **dừng chờ quyết định**.

---

## 8. Chi phí và Free tier (tiêu chí kiến trúc bắt buộc)

| Thành phần | Lựa chọn | Mục tiêu |
|---|---|---|
| Source control | GitLab Free | $0 |
| CI/CD | GitLab Free shared runners | $0 |
| Scheduler | GitLab Pipeline Schedule | $0 |
| Storage | Cloudflare R2 Standard | $0 trong free quota |
| Egress | Cloudflare R2 | $0 |
| Worker / VPS / paid runner | Không dùng | $0 |

**Số liệu cần xác minh lại bằng tài liệu chính thức ở Phase 0** (ghi kết quả + ngày + URL vào `docs/evidence/`):
- GitLab Free: 400 compute minutes/tháng; cost factor cho project public/private; yêu cầu xác minh danh tính để dùng shared runners; giới hạn schedule.
- R2: 10 GB-month, 1M Class A, 10M Class B/tháng (chỉ Standard); DeleteObject có tính phí không; request qua custom domain có cache hit có tính Class B không.

**Ước lượng sơ bộ (cần kiểm lại):** ~10 lần chạy/tháng × ~1 phút khi không có thay đổi + vài lần × 3–5 phút khi có build → < 60 phút/tháng. Storage: 3 bản × 2 arch × (glab ~13 MB + 2 tool nhỏ hơn) ≈ < 200 MB. Class A: vài chục–vài trăm/tháng.

**Không tự ý:** nâng GitLab Premium, mua compute minutes, tạo VPS, đăng ký hosting trả phí, mua domain, bật bất kỳ tính năng nào yêu cầu thẻ thanh toán. Gặp tình huống cần tiền → dừng và hỏi.

---

## 9. Quy trình làm việc theo Phase

Mỗi Phase kết thúc bằng: cập nhật `docs/STATUS.md`, `docs/BACKLOG.md`, commit local. Phase có **⛔** = phải dừng chờ người dùng duyệt.

### Phase 0 — Bootstrap harness & môi trường (không tạo tài nguyên cloud)
1. Đọc `PROJECT_BRIEF.md`, báo cáo gốc `duo-apt-server_ Xây dựng APT repository tự host, tự động theo dõi bản phát hành glab, gitleaks, osv-scanner.md`, rồi `RESEARCH_REPORT.md` (bản có chú thích).
2. **Kiểm tra môi trường Debian** (mục 11). Ghi `docs/evidence/env-check-YYYYMMDD.md`. Thiếu công cụ → báo người dùng kèm lệnh cài gợi ý; **không tự `sudo` cài**.
3. `git init` (nếu chưa), tạo khung: `CLAUDE.md`, `docs/{STATUS,BACKLOG}.md`, `docs/{decisions,evidence,handoff}/`, `.claude/skills/session-handoff/SKILL.md`, `.gitignore` (chặn `*.secret.asc`, `*.key`, `.env`, `out/`, `work/`).
4. Xác minh giới hạn GitLab Free + R2 từ tài liệu chính thức (mục 8). Kiểm tra read-only: namespace GitLab (`glab auth status`, `glab api user`), zone Cloudflare hiện có.

### Phase 1 — Design review ⛔
1. Viết `docs/ARCHITECTURE.md`: bản kiến trúc đã chỉnh sửa đầy đủ, thay thế các phần lỗi thời của hai bản báo cáo nghiên cứu (Executive Summary, hosting, monitoring, retention, `tools.yaml`, updater, publish scripts, `.gitlab-ci.yml`, schedule, R2 lifecycle/cleanup, deployment plan, cost, security). Không chỉ thêm ghi chú — viết lại để không còn mâu thuẫn.
2. ADR cho các điểm mở: cách sinh `Packages` (mục 4), cô lập lỗi theo tool (mục 5), domain (mục 7), quản lý khóa GPG (mục 13).
3. Rà soát nhất quán (dùng subagent `reviewer` độc lập): kiến trúc ↔ manifest ↔ scripts ↔ CI.
4. Báo cáo: thay đổi, giả định còn tồn tại, rủi ro chưa giải quyết. **⛔ Dừng chờ duyệt.**

### Phase 2 — Implement & test local (không cloud)
- Updater (resolve, diff, download, verify), packaging, index + by-hash, ký (khóa test tạm), publish tới **target local** (thư mục / rclone local remote).
- Unit test retention với fixture: nhiều bản giữa hai lần poll, prerelease, draft, tag lạ, bản vá nhánh cũ, asset thiếu arch, checksum sai, upstream đổi nội dung cùng version.
- Smoke test bằng Podman: `debian:trixie`, `ubuntu:rolling` (Ubuntu bản mới nhất; đổi từ 24.04 theo yêu cầu người dùng 2026-12-07) (amd64; arm64 nếu có qemu-user-static) — `apt update && apt install glab gitleaks osv-scanner && <tool> --version`.
- Pin version + SHA-256 của nfpm, slsa-verifier, rclone (`ci/toolchain.lock`); pin image CI bằng digest.

### Phase 3 — Provision & first publish ⛔ (từng bước tạo tài nguyên phải chắc chắn $0)
1. Khóa GPG (thống nhất với người dùng cách giữ primary key — mục 13). Commit **chỉ** public key; công bố fingerprint trong README.
2. R2 bucket + API token chỉ quyền Object Read & Write trên đúng bucket. Domain theo quyết định Phase 1.
3. GitLab project (private), CI/CD variables (Protected + Masked/Hidden; khóa ký dạng File), protected branch `main`.
4. Manual pipeline → kiểm tra `InRelease`, cài thử từ client thật.
5. Tạo Pipeline Schedule (`glab schedule create --cron "17 3 */3 * *" --cron-timezone UTC --ref main --description "duo-apt update"`; kiểm tra cú pháp flag với `glab schedule create --help`).

### Phase 4 — Vận hành & tài liệu
- `README.md`: hướng dẫn client (keyrings + deb822, không `curl | sudo bash`), fingerprint, dọn bản cài cũ ở `/usr/local/bin`, gỡ WakeMeOps, rollback `apt install <pkg>=<version>` (chỉ 3 bản gần nhất).
- Runbook: thêm tool mới, gia hạn/xoay khóa GPG, xử lý pipeline fail, kiểm tra usage free tier hằng tháng.

---

## 10. Harness — khung làm việc an toàn cho Claude

**Harness** = bộ quy tắc + file + checkpoint mà mọi session phải tuân theo, để công việc không phụ thuộc vào trí nhớ hội thoại.

### 10.1 File của harness
```
CLAUDE.md                      # điểm vào: trỏ tới PROJECT_BRIEF.md + quy tắc ngắn (Claude Code tự đọc)
PROJECT_BRIEF.md               # quyết định + harness (file này)
duo-apt-server_ Xây dựng APT ... osv-scanner.md   # báo cáo nghiên cứu gốc (không sửa)
RESEARCH_REPORT.md             # bản sao báo cáo có chú thích phần đã loại bỏ (không sửa)
docs/ARCHITECTURE.md           # kiến trúc chi tiết (Phase 1)
docs/STATUS.md                 # trạng thái hiện tại, ≤ 1 trang
docs/BACKLOG.md                # việc cần làm, có ưu tiên, mỗi mục có tiêu chí "xong"
docs/decisions/ADR-NNN-*.md    # quyết định + lý do + phương án đã loại
docs/evidence/                 # output lệnh, kết quả kiểm tra, trích dẫn tài liệu (kèm ngày, URL)
docs/handoff/HANDOFF-YYYYMMDD-NN.md
.claude/skills/<name>/SKILL.md # thủ tục lặp lại
.claude/agents/<name>.md       # subagent
```

### 10.2 Skills (tạo khi thủ tục lặp lại ≥ 2 lần; không tạo sẵn cho đủ bộ)
- `session-handoff` — **tạo ngay ở Phase 0**: thủ tục handoff (mục 12).
- `add-tool` — thêm tool vào `tools.yaml` + test + dry-run (Phase 2–4).
- `release-dry-run` — chạy updater ở chế độ dry-run, đọc kết quả diff.
- `free-tier-check` — đo usage GitLab minutes + R2 storage/ops (Phase 4).

### 10.3 Agents (subagent — dùng tiết kiệm, mỗi lần spawn tốn context)
- `reviewer` (read-only): rà soát độc lập các thay đổi rủi ro cao — logic retention/xóa, ký GPG, thứ tự publish, xử lý secrets, `.gitlab-ci.yml`. Không review công việc của chính nó.
- `researcher` (read-only, web): xác minh giới hạn/tài liệu chính thức, trả về kết luận + URL + ngày.

### 10.4 Quyền hạn
- **git và GitLab CLI (`glab`) đã được cấu hình và xác thực.** Claude được **toàn quyền** dùng chúng cho công việc của dự án này — commit, branch, push, tạo project, MR, CI/CD variables, pipeline, schedule — mà không cần hỏi từng bước. Quyền này **chỉ dành cho công việc của Claude trong dự án duo-apt-server**, không dùng cho project/repo khác.
- Cloudflare: truy cập qua Cloudflare MCP đã kết nối trong Claude Code. Đọc thoải mái; tạo tài nguyên chỉ từ Phase 3.
- **Giới hạn cứng (luôn áp dụng, kể cả khi có toàn quyền):**
  - Không phát sinh chi phí (mục 8).
  - Không tạo tài nguyên GitLab/Cloudflare trước khi người dùng duyệt Phase 1.
  - Không xóa GitLab project, R2 bucket, khóa GPG; không force-push `main`; không xóa lịch sử git.
  - Không in secret ra terminal/log/chat; không commit private key, token, `.env`.
  - Không `sudo` cài gói — báo người dùng.
  - Hành động không thể hoàn tác mà có thể hiểu hai cách → dừng và hỏi.

### 10.5 Ngân sách context (cửa sổ 1M token)
| Mốc | Hành động |
|---|---|
| Mọi lúc | Checkpoint sau mỗi bước xong: cập nhật `STATUS.md`/`BACKLOG.md`, commit local |
| **~300K** | **Bắt đầu chuẩn bị handoff:** không mở việc lớn mới; hoàn tất bước nguyên tử đang làm (hoặc rollback về trạng thái sạch); viết handoff |
| **400K** | **Giới hạn cứng — không bao giờ vượt.** Handoff phải hoàn tất và session kết thúc trước mốc này |

- Đo bằng `/context` hoặc statusline của Claude Code. Nếu không tự đo được: nhờ người dùng chạy `/context` ở mỗi ranh giới Phase; khi nghi ngờ, handoff sớm.
- Giữ context gọn: đọc file theo đoạn, không dump log dài (ghi vào `docs/evidence/` rồi trích dòng cần thiết), giao việc tra cứu rộng cho subagent.

---

## 11. Kiểm tra môi trường Debian (đầu mỗi session)

Môi trường người dùng báo đã có: Claude Code (đã kết nối Cloudflare Developer Platform), Python 3.13, Podman, Node.js 26, Git, GitLab CLI (đã xác thực). Node.js **không cần** cho kiến trúc mới (không còn Worker).

Kiểm tra bằng `command -v` / `--version` / `dpkg -s`:

| Nhóm | Công cụ | Gói Debian gợi ý |
|---|---|---|
| Bắt buộc | git, glab (+ `glab auth status`), python3 ≥ 3.13, python3-venv, python3-yaml, curl, jq | `git python3-venv python3-yaml curl jq` |
| Repo APT | apt-ftparchive, dpkg-deb, gpg, gpgv, xz, gzip | `apt-utils dpkg-dev gnupg xz-utils` |
| Upload | rclone | `rclone` (hoặc bản pin từ GitHub) |
| Đóng gói/verify | nfpm, slsa-verifier | tải bản pin + verify SHA-256 (không có trong Debian) |
| Test | podman, shellcheck, (tùy chọn) qemu-user-static, yamllint | `podman shellcheck qemu-user-static yamllint` |

Thiếu → liệt kê trong báo cáo đầu session + lệnh cài gợi ý; tiếp tục phần việc không phụ thuộc công cụ đó.

---

## 12. Handoff — chuyển giao session an toàn

**Nguyên tắc:** session sau **không** dựa vào lịch sử chat, bộ nhớ hội thoại hay session state đã lưu. Mọi thứ cần biết phải nằm trong file Markdown trong repo, và Claude của session sau **phải đọc chúng**.

**Kích hoạt khi:** chạm ~300K context, hoặc xong mục tiêu Phase, hoặc bị chặn chờ người dùng, hoặc người dùng yêu cầu.

**Thủ tục:**
1. Hoàn tất hoặc hoàn tác bước đang dở; `git status` sạch hoặc ghi rõ thay đổi chưa commit.
2. Cập nhật `docs/STATUS.md`, `docs/BACKLOG.md`.
3. Viết `docs/handoff/HANDOFF-YYYYMMDD-NN.md` theo template dưới.
4. Commit (`docs: handoff YYYYMMDD-NN`).
5. **In goal prompt** bằng **tiếng Anh (US)** (< 4.000 ký tự) trong một khối code ở cuối tin nhắn cuối cùng để người dùng copy; đồng thời lưu trong file handoff. Kiểm tra độ dài bằng lệnh (`wc -m`).

**Template handoff:**
```markdown
# HANDOFF YYYYMMDD-NN
## Mục tiêu tổng / Phase hiện tại
## Đã xong (mỗi mục kèm bằng chứng: commit, file, output trong docs/evidence/)
## Đang dở (trạng thái chính xác, file liên quan)
## Quyết định đã đưa ra (+ lý do, link ADR)
## Câu hỏi mở / đang chờ người dùng
## Rủi ro & giả định chưa kiểm chứng
## Bước tiếp theo chính xác (có thứ tự, có lệnh)
## File đã tạo/sửa
## Lệnh kiểm tra nhanh trạng thái
## KHÔNG làm (những hướng đã loại bỏ)
## Goal prompt cho session sau (< 4.000 ký tự)
```

---

## 13. Bảo mật

- Fail closed khi checksum không khớp, asset thiếu, tên file không có trong checksums, SLSA verify thất bại, hoặc upstream đổi nội dung cùng version.
- Đối chiếu thêm `digest` của asset trong GitHub API khi có.
- Pin version + SHA-256 của nfpm, slsa-verifier, rclone; verify trước khi chạy. Pin image CI bằng digest.
- Không `curl | sudo bash` ở bất kỳ đâu (client hay CI).
- Khóa ký: chỉ dùng cho repo; private key chỉ ở CI variable (File, Protected, Masked/Hidden) và bản lưu offline của người dùng; import vào `GNUPGHOME` tạm, xóa sau job; job publish chỉ chạy trên protected branch. Có hạn (vd 2 năm) + runbook gia hạn. **Câu hỏi mở cho người dùng:** dùng primary key offline + signing subkey cho CI, hay một khóa ký đơn giản?
- Công khai fingerprint trong README; client phải so fingerprint trước khi tin.
- R2 token: chỉ Object Read & Write trên đúng bucket. GitHub token: fine-grained, chỉ đọc public repo (dùng để tránh rate limit IP chung của shared runners).

---

## 14. Rủi ro & giả định đã biết

- Giới hạn GitLab Free / R2 free tier có thể đã đổi → xác minh ở Phase 0.
- GitLab có thể yêu cầu xác minh danh tính (thẻ/điện thoại) để dùng shared runners → nếu cần thẻ, hỏi người dùng (xác minh ≠ trả phí, nhưng người dùng quyết định).
- Không có custom domain → phải chọn giữa `r2.dev` (rate-limit) hoặc domain sẵn có.
- Upstream đổi tên asset (bài học WakeMeOps) → pipeline fail ầm ĩ, có email; sửa `tools.yaml`.
- gitleaks chỉ có checksum cùng release (không chữ ký) → tin vào tài khoản maintainer.
- `*/3` cron không đều ở cuối tháng (chấp nhận).
- glab `.deb` pass-through: tên file trong pool theo upstream; cần kiểm tra trường `Version` bên trong `.deb` khớp tag.

---

## 15. Tiêu chí hoàn thành dự án

- [ ] `apt install glab gitleaks osv-scanner` chạy được trên Debian 13 và Ubuntu bản mới nhất (`ubuntu:rolling`) (amd64; arm64 kiểm tra ít nhất bằng metadata/qemu).
- [ ] Repo chỉ chứa 3 bản stable mới nhất mỗi package; rollback `apt install <pkg>=<bản trước>` hoạt động.
- [ ] Schedule 3 ngày chạy; lần không có thay đổi thoát sớm, không ghi R2.
- [ ] Mọi gói đã qua verify SHA-256 (+ SLSA cho osv-scanner); test fail-closed pass.
- [ ] Usage tháng đầu nằm trong free tier (có bằng chứng trong `docs/evidence/`).
- [ ] README + runbook + fingerprint công khai.

---

## 16. Goal prompt — dán vào để bắt đầu session tiếp theo

> Dùng nguyên văn khối dưới cho session đầu tiên (tiếng Anh US, < 4.000 ký tự). Các session sau dùng goal prompt in ra ở cuối handoff gần nhất.

```text
You are Claude Code working in /home/deb/Projects/duo-apt-server on Debian.

GOAL: Build duo-apt-server, a personal APT repository that auto-updates glab, gitleaks and osv-scanner (keep the 3 newest stable releases per package, amd64 + arm64), driven by a GitLab CI Pipeline Schedule every 3 days plus manual runs, stored on Cloudflare R2, at $0 cost. This session: Phase 0, then Phase 1 of PROJECT_BRIEF.md.

Do NOT rely on chat history, memory or saved session state. The files in this repo are the only source of truth. Read in this order:
1. PROJECT_BRIEF.md (locked decisions, harness, handoff rules). Highest priority. Written in Vietnamese; read all of it.
2. Latest file in docs/handoff/, then docs/STATUS.md and docs/BACKLOG.md (if they exist).
3. The original research report: "duo-apt-server_ Xây dựng APT repository tự host, tự động theo dõi bản phát hành glab, gitleaks, osv-scanner.md" (full evidence and sources).
4. RESEARCH_REPORT.md: an annotated copy of that report marking superseded parts.
Both reports are background evidence only. Where they conflict with the brief (Worker cron, 15-30 min polling, Pipeline Trigger API, keeping full history, full pool sync), the brief wins. Do not edit either report; write the revised design in docs/ARCHITECTURE.md.

FIRST STEPS:
- Check the Debian environment per brief section 11 (command -v / --version: git, glab, python3>=3.13, python3-venv, python3-yaml, curl, jq, apt-ftparchive, dpkg-deb, gpg, xz, rclone, nfpm, slsa-verifier, podman, shellcheck; qemu-user-static optional). Run `glab auth status` and check git user.name/user.email. Save results to docs/evidence/env-check-<YYYYMMDD>.md. If anything is missing, tell the user and suggest the install command (e.g. `sudo apt install ...`). Never sudo-install yourself; continue with work that does not depend on it.
- Summarize the state in 5-10 lines, then follow the Phases/BACKLOG.

PERMISSIONS: git and the GitLab CLI (glab) are configured and authenticated. You have full, unrestricted use of them for this project's work (commit, branch, push, project, MR, CI variables, pipelines, schedules) without asking step by step. This privilege is reserved exclusively for your work on duo-apt-server. Cloudflare is reachable via the connected MCP. Hard limits: incur no cost (no Premium, compute minutes, VPS, new domain or paid service); create no GitLab/Cloudflare resources before the user approves Phase 1; never delete projects, buckets or keys, never force-push main; never print secrets or commit private keys.

HARNESS - context budget (1M window): checkpoint STATUS/BACKLOG and commit after each completed step. ~300K: start handoff prep (no new large tasks, finish the current atomic step). 400K: hard limit, never exceed. Measure with /context or the statusline; if unsure, ask the user and hand off early.

HANDOFF via files, not memory: docs/handoff/HANDOFF-<YYYYMMDD>-<NN>.md using the template in brief section 12 (goal, done + evidence, in progress, decisions + rationale, open questions, risks, exact next steps with commands, files touched, DO NOT do). End it with a goal prompt for the next session in US English, under 4,000 characters (verify with wc -m), and PRINT that prompt in a code block in your final message so the user can copy it.

WORKING STYLE: follow the Phases in section 9 and stop at the approval gates. Create .claude/skills/session-handoff in Phase 0; add other skills only when a procedure repeats. Use an independent reviewer subagent for high-risk changes (retention/deletion, GPG signing, publish order, CI). Verify GitLab Free and R2 limits against official docs and record URL + date in docs/evidence/. Don't over-engineer: every component must justify its operating cost.

END THE SESSION when Phase 1 is done and awaiting approval, at ~300K context, or when blocked on the user: write the handoff, commit, print the goal prompt.
```
