# BACKLOG — duo-apt-server

Ưu tiên từ trên xuống. Mỗi mục có tiêu chí "xong".

## Phase 0 — Bootstrap
- [x] P0-1 Kiểm tra môi trường → `docs/evidence/env-check-20261205.md` tồn tại.
- [x] P0-2 Khung harness: `CLAUDE.md`, `docs/{STATUS,BACKLOG}.md`, `docs/{decisions,evidence,handoff}/`, `.claude/skills/session-handoff/SKILL.md`, `.gitignore` → commit đầu tiên.
- [x] P0-3 Xác minh giới hạn GitLab Free + R2 từ tài liệu chính thức → `docs/evidence/free-tier-*.md` có URL + ngày.
- [x] P0-4 Kiểm tra read-only zone Cloudflare + upstream release API → `docs/evidence/`.

## Phase 1 — Design review ⛔
- [x] P1-1 `docs/ARCHITECTURE.md` viết lại đầy đủ, không mâu thuẫn brief.
- [x] P1-2 ADR: sinh `Packages`, cô lập lỗi theo tool, domain, quản lý khóa GPG.
- [x] P1-3 Review độc lập (subagent) → `docs/evidence/review-phase1-*.md`, đã xử lý phát hiện.
- [x] P1-4 Báo cáo + handoff; **dừng chờ duyệt** (HANDOFF-20261205-01).
- [x] P1-5 Người dùng duyệt Phase 1 (2026-12-05): ADR-001..004 Chấp nhận; r2.dev; khóa mô hình A.
- [x] P1-6 UID khóa: `Duo APT Signing <apt@duo-apt.invalid>` (2026-12-05).

## Phase 2 — Implement & test local
- [x] P2-1 Toolchain pin + `sqv` có trong image CI → `ci/toolchain.lock`, `docs/evidence/toolchain-20261205.md`.
- [x] P2-2 Updater validate/plan/build/index/reconcile + `publish.sh` + `packaging/nfpm.yaml` + `tools.yaml` + `.gitlab-ci.yml`.
- [x] P2-3 Unit test retention + fail-closed (26) + e2e local rclone (8) → `docs/evidence/phase2-tests-20261205.md`.
- [x] P2-4 Smoke test Podman trixie, noble, trixie/arm64 với dữ liệu thật (by-hash/SHA256, sqv/gpgv ed25519).
- [x] P2-5 Test tương đương ADR-001 → đạt, giữ phương án (b).
- [x] P2-6 nFPM tái lập được.
- [x] P2-7 Review độc lập code rủi ro cao → `docs/evidence/review-phase2-*.md`, đã xử lý phát hiện.
- [x] P2-8 Đồng bộ ARCHITECTURE (§15); handoff HANDOFF-20261205-03; dừng chờ duyệt Phase 3.

## Phase 3 — Provision & first publish — XONG 2026-12-06
- [x] P3-1 Khóa GPG thật (mô hình A, UID người dùng cung cấp): primary offline, subkey sign 2 năm → commit `keys/duo-apt.asc`, fingerprint vào README.
- [x] P3-2 R2 bật (người dùng) → bucket `duo-apt` + token Object R/W chỉ bucket này; bật r2.dev → `R2_PUBLIC_URL`.
- [x] P3-3 Project GitLab private, push `main` (protected), biến CI (ARCH §9), "Minimum role to use pipeline variables" = Maintainer (review R8); kiểm biến File mask được không (ADR-004).
- [x] P3-4 Run pipeline `DRY_RUN=1` → rồi `BOOTSTRAP=1` → kiểm InRelease, cài thử client thật.
- [x] P3-5 Pipeline Schedule `17 3 */3 * *` UTC; lần chạy kế: no-op, không ghi R2.

## Phase 4
Theo `PROJECT_BRIEF.md` §9 (README, runbook, free-tier check). **Người dùng duyệt bắt đầu Phase 4: 2026-12-07.**

### Phase 4 — việc mở từ Phase 3 (chưa làm)
- [x] P4-a README (2026-12-07, `phase4-readme-client-20261207.md`): hướng dẫn client đầy đủ (URL r2.dev, keyring, deb822 — như `tests/smoke/client-remote.sh`), dọn `/usr/local/bin`, gỡ WakeMeOps, rollback.
- [x] P4-b Runbook `docs/RUNBOOK.md` (2026-12-07, diễn tập §5: `phase4-runbook-rehearsal-20261207.md`): gia hạn subkey (2028-12-04), xoay token R2 (`scripts/set-r2-vars.sh`), xử lý pipeline fail, khôi phục bootstrap kẹt (review Phase 3 F1), thêm tool.
- [x] P4-c Kiểm lần chạy schedule đầu: **xong** — pipeline 3162174714 no-op 15 s, không ghi R2 (`docs/evidence/phase4-schedule-20261207.md`). Free tier tháng 12: `free-tier-check-20261207.md` + skill `free-tier-check`.
- [ ] P4-d (tùy chọn, **không cần lúc này**) `GITHUB_TOKEN` fine-grained nếu rate limit GitHub lặp ≥ 2 lần (chưa gặp tới 2026-12-07) — thủ tục RUNBOOK §3.3.
- [x] P4-e Review độc lập README/RUNBOOK → `docs/evidence/review-phase4-20261207.md`, đã xử lý 12 phát hiện.

## ADR-006 — GitHub
- [x] G-1 ADR-006 Bước A (2026-12-07): GitHub public snapshot + `validate`/`client-test` workflows, đều pass, $0 — `github-mirror-20261207.md`.
- [x] G-3 (2026-12-07) Client test dùng `ubuntu:rolling` thay 24.04; run 47786818059 pass — `client-test-rolling-20261207.md`.
- [ ] G-2 (hoãn) ADR-006 Bước B: publish dự phòng trên GitHub — chỉ khi quota GitLab gây vấn đề; cần token R2 thứ 2 + subkey xuất lại từ USB.

## ADR-007 — pipx + rclone (bỏ WakeMeOps)
- [x] A7-1 (2026-12-19) Updater hỗ trợ `architecture: all`, `digest_only`, `depends`/`extra_files`/`install_mode`; `tools.yaml` thêm rclone + pipx; 49 test; review độc lập (`review-adr007-20261219.md`).
- [x] A7-2 (2026-12-19) Smoke Docker: trixie + ubuntu:rolling + nâng cấp từ pipx WakeMeOps (`smoke-adr007-20261219.md`).
- [x] A7-3 (2026-12-19) Publish pipeline 3221607832 + client-test 50451767509 pass (`publish-adr007-20261219.md`).
- [ ] A7-4 (người dùng tự làm trên máy) Chuyển khỏi WakeMeOps theo README: `apt install pipx` → `pipx reinstall-all` → gỡ nguồn WakeMeOps → hạ `glab`/`rclone` sang bản duo-apt (`--allow-downgrades`), trivy sang repo Aqua → `apt autoremove --purge`. Xong khi `apt-cache policy` không còn `ops2deb`.
- [ ] A7-5 (tùy chọn, hoãn) Kiểm release attestation pipx (`gh release verify-asset`) trong CI — cần `gh` pin + token GitHub.

## Vận hành (định kỳ)
- [x] 2026-12-07 06:20 UTC kiểm vận hành: không pipeline mới, plan local no-op, 41 test OK (`env-check-20261207.md`). Lần kiểm kế: sau schedule 2026-12-10.
- [x] 2026-12-12 kiểm schedule 2026-12-10: publish glab 1.136–1.138 đúng, client-test pass (`schedule-publish-20261212.md`).
- [x] 2026-12-15 kiểm lần xóa thật đầu tiên (schedule 2026-12-13) — đạt, `schedule-delete-20261215.md`. Tiêu chí cũ: — pipeline success, `state/retirements.json` rỗng (hoặc chỉ còn mục mới), 6 `.deb` glab 1.133–1.135 trả 404, `Packages` không đổi, client-test pass.
- [x] 2026-12-16 kiểm schedule 2026-12-16: publish glab 1.139.0 + 1.140.0, retire 1.136/1.137, client-test pass (`schedule-publish-20261216.md`).
- [x] 2026-12-19 kiểm schedule 2026-12-19: xóa 10 object glab 1.136/1.137 (404), publish osv-scanner 2.8.0-1, retire 2.6.0-1, client-test pass (`schedule-publish-20261219.md`).
- [ ] Sau schedule 2026-12-22 (~04:10 UTC): 14 object retire 2026-12-19 đã xóa (`osv-scanner_2.6.0-1_*` → 404 + 12 by-hash), `retirements.json` không còn chúng, `Packages` đúng 3 bản/gói cho 5 gói (pipx ra bản dày → có thể có publish mới).
- [ ] Đầu mỗi tháng: skill `free-tier-check`.
- [x] 2026-12-19 RUNBOOK §10: quy trình chuyển dự án sang máy mới.
- [ ] Tháng 9/2028: gia hạn subkey (RUNBOOK §5), client tải lại khóa trước 2028-12-04.
