# Phase 3 — provision (P3-2, P3-3) — 2026-12-05

## P3-2 Cloudflare R2
- Bucket `duo-apt` tạo qua Cloudflare MCP: `location ENAM, storage_class Standard, jurisdiction default`, 2026-12-05T16:45:15Z.
- r2.dev bật (`PUT /accounts/{id}/r2/buckets/duo-apt/domains/managed {"enabled":true}`) → `https://pub-5a5f631b04af4b0686866d0ba0481674.r2.dev`. `GET …/dists/stable/InRelease` → 404 (đúng cho BOOTSTRAP).
- S3 endpoint: `https://01bc4f0382cca16ed69efe921e8762ef.r2.cloudflarestorage.com` (account ID không phải secret).
- Không đổi lifecycle (giữ mặc định). Không CORS.
- Token R2 (Object Read & Write, chỉ bucket `duo-apt`): **người dùng tạo trên Dashboard** và nạp thẳng vào biến GitLab bằng `read -s | glab variable set` — để secret không đi qua chat/log của Claude (API tạo token sẽ trả secret về cho Claude).

## P3-3 GitLab
- Project private `duochou042004/duo-apt-server` (id 89913922), `default_branch main`, shared runners bật.
- `main` protected: push/merge Maintainers, `allow_force_push false` (mặc định GitLab.com).
- **Review R8 xác nhận:** project mới có `ci_pipeline_variables_minimum_override_role = no_one_allowed` → đổi thành `maintainer` (để dùng `DRY_RUN`/`BOOTSTRAP`).
- Remote: HTTPS + credential helper `glab auth git-credential` (cấu hình local repo; SSH host key chưa có trên máy).
- **Lỗi phát hiện khi push đầu:** pipeline `push` #3158147038 failed "error on the CI/CD configuration file" — dòng `pip install … --only-binary=:all: -r …` chứa `": "` → YAML hiểu là mapping. Sửa bằng nháy đơn; `glab ci lint` → valid; thêm test `CiConfigTests`. Sau sửa, push không tạo pipeline (workflow rules đúng).
- Biến CI (giá trị không in; kiểm bằng API, chỉ xem cờ):

| Key | Kiểu | Protected | Masked | Hidden |
|---|---|---|---|---|
| `APT_SIGNING_KEY_B64` | **file** | ✓ | ✓ | ✓ |
| `RCLONE_CONFIG_R2_ENDPOINT` | env_var | ✓ | – | – |
| `R2_PUBLIC_URL` | env_var | – | – | – |
| `RCLONE_CONFIG_R2_ACCESS_KEY_ID` | env_var | ✓ | ✓ | ✓ | (người dùng nạp) |
| `RCLONE_CONFIG_R2_SECRET_ACCESS_KEY` | env_var | ✓ | ✓ | ✓ | (người dùng nạp) |

- **ADR-004 câu hỏi mở đã trả lời:** GitLab.com cho phép biến **File** đồng thời Masked + Hidden → giữ kiểu File đúng brief.

## P3-4 (một phần) — pipeline DRY_RUN đầu tiên (2026-12-05)
- `glab ci run -b main --variables DRY_RUN:1 --variables BOOTSTRAP:1` (nguồn `api`, ADR-005) → pipeline 3158153317, job `update` 18680488030 **success, 15.7 s** trên shared runner GitLab.com — **không bị đòi xác minh thẻ**.
- Log: `BOOTSTRAP=1 and no InRelease: starting from an empty repository`; bỏ `osv-scanner v2.0.0-rc1/-beta2/-beta1`; plan = **18 gói**:
  glab 1.135.0/1.134.0/1.133.0 · gitleaks 8.30.1-1/8.30.0-1/8.29.1-1 · osv-scanner 2.7.1-1/2.7.0-1/2.6.0-1 × amd64+arm64. Dừng ở `DRY_RUN` ("nothing to publish"), không ghi R2.

## Chặn: biến token R2 chưa có
- `RCLONE_CONFIG_R2_ACCESS_KEY_ID` / `RCLONE_CONFIG_R2_SECRET_ACCESS_KEY` **chưa có** trên project (kiểm 4 lần qua API). Đã mở tab Terminal chạy `scripts/set-r2-vars.sh` (nhập ẩn, chỉ in độ dài) nhưng chưa nhận giá trị.
- Bản sao tạm của khóa trong scratchpad đã xóa; khóa đầy đủ chỉ còn ở `/home/deb/duo-apt-key-offline/` (người dùng cần đặt passphrase + chuyển offline).

## Token R2 đã nạp (2026-12-06)
- Người dùng tạo token R2 mới (token cũ đã bị người dùng xóa vì mất secret) và chạy `scripts/set-r2-vars.sh` (bản sửa `7501d20`: cập nhật key đã có, kiểm độ dài 32/64).
- Output: `RCLONE_CONFIG_R2_ACCESS_KEY_ID saved (length 32)`, `RCLONE_CONFIG_R2_SECRET_ACCESS_KEY saved (length 64)`. API: cả 5 biến có mặt; 2 biến R2 Protected+Masked+Hidden.
- Bài học: lần đầu dán sai (giá trị rỗng / 14 ký tự) → script cũ vẫn lưu; script mới từ chối độ dài sai.
