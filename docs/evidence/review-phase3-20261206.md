# Review độc lập trước publish đầu (Phase 3) — 2026-12-06

Reviewer: subagent độc lập, read-only (đọc code, chạy test/lint, `glab api` GET chỉ key/cờ). Kết luận: **GO** cho `BOOTSTRAP=1`; không Blocker. Baseline 41/41 test, shellcheck + yamllint sạch.

Đã xác nhận: guard bootstrap (`publish.sh` lsf rc 3/rỗng → qua; có InRelease/retirements → từ chối; lỗi khác → dừng), thứ tự D1–D8, Cache-Control đúng §3.2, xử lý biến File (đọc, xóa, unset, kiểm mô hình A, tự kiểm sqv+gpgv), rule CI, `sqv` có trong image, `check_live_index` chống state cũ.

| ID | Mức | Phát hiện | Xử lý |
|---|---|---|---|
| F1 | Minor | Job bootstrap chết sau D2 trước D6 → `state/retirements.json` có mà không có InRelease → kẹt (BOOTSTRAP bị từ chối, không BOOTSTRAP thì 404) | Runbook: log có `== D2` nhưng không có `== D6` → xóa **chỉ** `state/retirements.json` (Dashboard) rồi chạy lại `BOOTSTRAP=1`; object còn lại được list là mồ côi |
| F2 | Minor | HTTP 429 (rate limit r2.dev) bị coi là 4xx, không retry | Sửa: 429 retry với backoff như 5xx (`updater.py`) |
| F3 | Minor | Chưa có schedule | Tạo sau khi bootstrap được kiểm (P3-5) |
| F4 | Nit | rclone không `-v` → log thiếu vết từng object | Sửa: `put` dùng `rclone copyto -v` |
| F5 | Nit | File biến khóa còn trên đĩa lúc `build` (`env -u` chỉ ẩn đường dẫn) | Chấp nhận (build chỉ chạy nfpm/slsa-verifier) — rủi ro tồn dư |

Cần kiểm trong log/bucket sau publish: PUT R2 OK; `curl -sI` Cache-Control; apt install trixie/noble; DRY_RUN không BOOTSTRAP → noop; rate limit GitHub API (không có `GITHUB_TOKEN`).
Sau sửa F2/F4: 41/41 test OK.
