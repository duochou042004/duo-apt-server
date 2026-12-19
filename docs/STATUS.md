# STATUS — duo-apt-server

Cập nhật: 2026-12-19 · Phase hiện tại: **4 XONG** (2026-12-07) — dự án ở chế độ vận hành

## Tóm tắt
- Phase 0–2 xong (local). Phase 3 xong 2026-12-06:
  - Khóa mô hình A (primary `51EEBF67…C837` offline; subkey hết hạn 2028-12-04), `keys/duo-apt.asc`, README fingerprint.
  - R2 bucket `duo-apt` + r2.dev `https://pub-5a5f631b04af4b0686866d0ba0481674.r2.dev`; token R2 bucket-scoped (người dùng nạp).
  - GitLab private `duochou042004/duo-apt-server` (id 89913922), `main` protected, 5 biến CI, nguồn `api` (ADR-005).
  - Publish đầu `BOOTSTRAP=1` (18 gói) OK; client trixie/noble/arm64 cài + rollback OK; lần chạy không đổi = no-op 21 s, không ghi R2.
  - Schedule `17 3 */3 * *` UTC (id 4605723): lần đầu 2026-12-07 04:09 UTC — pipeline 3162174714 success, no-op 15 s, không ghi R2 (`phase4-schedule-20261207.md`). Kế tiếp 2026-12-10.
- Env check 2026-12-07 (2 lần) đủ công cụ; 41 unit test OK; kiểm vận hành 06:20 UTC: không pipeline mới, plan local no-op (`env-check-20261207.md`).
- Khóa đầy đủ đã có passphrase, cất USB offline, xóa khỏi đĩa (2026-12-07, `phase3-gpg-key-20261205.md`).
- Evidence: `docs/evidence/phase3-*-2026120{5,6}.*`, `review-phase3-20261206.md`.

- Phase 4 xong 2026-12-07 (người dùng duyệt cùng ngày):
  - README: hướng dẫn client (keyring, kiểm đúng 1 khóa + fingerprint, deb822, dọn `/usr/local/bin`, gỡ/pin WakeMeOps, rollback + hold) — kiểm Podman trixie/noble.
  - `docs/RUNBOOK.md`: pipeline fail/mã thoát, thêm tool, gia hạn subkey (diễn tập bằng khóa test), thay subkey khi lộ (chưa diễn tập), xoay token R2, khôi phục. Review độc lập: 3 MAJOR đã sửa (`review-phase4-20261207.md`).
  - Free tier tháng 12: GitLab 3/400 phút; R2 0,29 GB, ~80 Class A, ~130 Class B (`free-tier-check-20261207.md`). ⚠️ Quota GitLab chung namespace: tháng 8/10 project khác dùng > 400.
  - Skill `free-tier-check` (chạy đầu mỗi tháng).

## Còn chờ người dùng
- ADR-006 Bước A xong: GitHub public `duochou042004/duo-apt-server` (snapshot sạch, `scripts/sync-github.sh`), CI `validate` (41 test) + `client-test` (amd64+arm64) pass, $0. Bước B hoãn. Không có việc chặn (handoff `HANDOFF-20261219-01.md`). Máy này giữ nguyên theo ý người dùng (test client chạy trên CI GitHub). Gia hạn subkey tháng 9/2028 (RUNBOOK §5).
- 2026-12-07: client test Ubuntu đổi sang `ubuntu:rolling` (hiện 26.10) theo yêu cầu người dùng; run 47786818059 pass amd64+arm64 (`client-test-rolling-20261207.md`).
- 2026-12-12: schedule 2026-12-10 (pipeline 3178378989) **publish thật đầu tiên** — glab 1.136/1.137/1.138 thay 1.133–1.135; 12 object retired; client-test 48970678858 pass (`schedule-publish-20261212.md`). Lần 2026-12-13 sẽ xóa thật lần đầu các object đã retire → kiểm.
- 2026-12-15: schedule 2026-12-13 (pipeline 3191352881) **xóa thật lần đầu** đúng 12 object đã retire (glab 1.133–1.135 + by-hash cũ → 404), index không đổi, `retirements.json` rỗng; client-test hằng tuần 49447838636 pass (`schedule-delete-20261215.md`). Upstream có glab 1.139.0 → schedule 2026-12-16 sẽ publish.
- 2026-12-16: schedule 2026-12-16 (pipeline 3205616040) publish glab 1.139.0 + 1.140.0, retire 1.136/1.137 (10 object, xóa 2026-12-19); client-test 49785553790 pass (`schedule-publish-20261216.md`).
- 2026-12-19: schedule 2026-12-19 (pipeline 3221380751) publish osv-scanner 2.8.0-1, retire 2.6.0-1 + 6 by-hash (8 object, xóa 2026-12-22); xóa đúng 10 object glab 1.136/1.137 (404); client-test 50447514171 pass (`schedule-publish-20261219.md`). Máy người dùng đã gỡ podman, nfpm, slsa-verifier → 14 test e2e local skip; CI không ảnh hưởng (`env-check-20261219.md`).
- 2026-12-19: **ADR-007 xong** (người dùng duyệt cùng ngày): thêm `rclone` (passthrough `.deb` chính thức) + `pipx` (gói `all`, `.pyz` upstream + launcher `/usr/bin/python3`, xác minh `digest_only` = API digest + release immutable). Review độc lập 0 CRITICAL/MAJOR, 6 MINOR đã sửa; 49 test; smoke Docker trixie/ubuntu:rolling + nâng cấp từ pipx WakeMeOps pass; pipeline 3221607832 publish 9 object; client-test 50451767509 pass 4 tổ hợp (`publish-adr007-20261219.md`). Máy người dùng: Docker thay Podman; tự chuyển khỏi WakeMeOps theo README "Chuyển pipx từ WakeMeOps".
