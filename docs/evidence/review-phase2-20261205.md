# Review độc lập Phase 2 — 2026-12-05

Reviewer: subagent độc lập, read-only (đọc code + chạy test/thử nghiệm trong thư mục tạm). Phạm vi: `scripts/updater.py`, `scripts/publish.sh`, `scripts/install-toolchain.sh`, `.gitlab-ci.yml`, lockfiles, tests. Kết luận: **không có Blocker**; 34/34 test OK lúc review.

| ID | Mức | Phát hiện | Xử lý |
|---|---|---|---|
| R1 | Major | Thêm kiến trúc vào `tools.yaml` → `Release does not list …` → repo kẹt vĩnh viễn | Kiến trúc chưa có trong `Architectures:` của Release đang chạy = rỗng; test `test_architecture_added_later` |
| R2 | Major | Hook test (`DUO_NOW`, `DUO_ALLOW_HTTP`, `DUO_TEST_STOP_AFTER`, `KEYRING`) đặt được bằng biến pipeline → có thể bỏ qua grace | Hook bị từ chối khi `GITLAB_CI=true`; `KEYRING` chốt cứng trong script CI; test `test_test_hooks_refused_in_ci` |
| R3 | Minor | BOOTSTRAP chỉ dựa vào 404 qua URL công khai | `publish.sh` kiểm trực tiếp bucket: có `InRelease` hoặc `state/retirements.json` → từ chối; test |
| R4 | Minor | `delete_key` coi lỗi `lsf` là "already gone" | Chỉ "gone" khi `lsf` rc 0/3 và rỗng; ngược lại lỗi trước D8 |
| R5 | Minor | Không phát hiện state cũ (cache/URL sai) → reconcile trên index cũ | Plan lưu SHA-256 của InRelease đã đọc; `publish.sh` so với `rclone cat` từ bucket trước mọi ghi/xóa (cả delete-only); test |
| R6 | Minor | `GITHUB_TOKEN` còn trong env lúc build; file biến File còn trên đĩa | `env -u GITHUB_TOKEN`; `publish.sh` xóa file biến File sau khi import; test |
| R7 | Minor | Không kiểm mô hình A sau import | Từ chối nếu `sec` không phải stub (`#`); test với khóa có primary secret |
| R8 | Minor | GitLab.com có thể mặc định chặn pipeline variables cho project mới → không đặt được `BOOTSTRAP=1` | Ghi vào bước Phase 3 (handoff): đặt "Minimum role to use pipeline variables" = Maintainer/Owner, kiểm tài liệu GitLab |
| R9 | Nit | `fetch` nhận mọi 2xx; redirect có thể hạ xuống http | Chỉ chấp nhận 200; redirect handler từ chối scheme ≠ https |
| R10 | Nit | `lsf` rc 3 trên S3 có thể là NoSuchBucket | Chấp nhận: `put` sau đó sẽ lỗi; ghi chú |
| T1 | Minor | Thiếu crash sau D3, D7 | Thêm D3 vào vòng crash; `test_crash_after_d7_converges` |
| T2 | Minor | "index unchanged" chỉ kiểm log | So snapshot bucket (trừ retirements.json) |
| T3 | Minor | Thiếu e2e: tool bị gỡ, khóa qua đường dẫn File, dọn GNUPGHOME/TMP, kiến trúc mới, hook CI | Thêm `test_removed_tool_retired_and_deleted`, `test_primary_secret_refused_and_file_variable_path` (TMPDIR rỗng sau chạy), các test trên |

Sau sửa: **40/40 test OK**; smoke test dữ liệu thật chạy lại (trixie + noble) pass.
Reviewer xác nhận đúng: I5 + guard tiền tố, quy tắc 8 (tham chiếu lại), upsert, D2 trước index / D8 sau xóa, ADR-002 ở cả plan/build/index, thứ tự D1→D6 + by-hash cho cửa sổ D4–D6, I1 qua listing + so SHA-256, `set -e`/pipefail, xử lý khóa (không lọt argv, xóa ngay, agent bị kill), sqv có trong image, kiểm upstream fail-closed, CI rules/resource_group/pin.
