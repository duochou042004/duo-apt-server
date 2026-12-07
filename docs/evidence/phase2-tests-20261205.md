# Phase 2 — kết quả test local — 2026-12-05

## Unit + e2e (`python3 -m unittest discover -s tests`)
- **34 test, OK** (sau review Phase 2: **40 test, OK**) trên máy local (~35 s) và **trong image CI ghim** `python:3.13-slim-trixie@sha256:168d3a5d…` sau `scripts/install-toolchain.sh` (toolchain ~15 s).
- Job `validate` mô phỏng trong image ghim: `pip --require-hashes`, `yamllint .`, `updater.py validate`, `test_unit.py` (26 OK), `plan --dry-run --fixtures tests/fixtures` (18 build) — OK; e2e tự skip khi thiếu công cụ.
- `tests/test_unit.py` (offline): semver ≠ ngày, bản vá nhánh cũ (vào/không vào top-3), draft/prerelease/upcoming, tag lạ (`v2.8.0-rc.1` với prerelease=false — thực tế gặp ở slsa-verifier `v2.7.1-rc.2`, `nightly`, `v2.7`, `release-2.6.0`, `+build`), nhiều bản giữa 2 lần chạy, < keep / 0 bản, thiếu asset 1 arch (fail closed, tool giữ nguyên), API lỗi cô lập, bump revision, tool bị gỡ, grace 23h/24h, retirement của key còn trong index không bao giờ due, checksum sai / thiếu tên / digest API sai / dòng trùng, tar thiếu member / member là symlink, reconcile (tham chiếu lại → bỏ mục, upsert, mồ côi, due), key retirements ngoài prefix bị từ chối, vercmp, deb822, validate schema.
- `tests/test_e2e.py` (plan → build → `publish.sh` → rclone local remote, khóa test mô hình A: primary ed25519 [C] + subkey ed25519 [S], chỉ export secret subkey):
  - vòng đời: BOOTSTRAP → no-op không ghi gì → BOOTSTRAP trên repo thật bị từ chối → 2 bản mới giữa 2 lần chạy (retire 2, giữ file trong grace, retire cả by-hash cũ) → 23h không due → 24h delete-only (không ký lại, InRelease giữ nguyên byte) → file bị xóa, retirements rỗng;
  - ADR-002: checksum sai (gitleaks) + SLSA fail (osv) + glab tốt → exit 3, glab cập nhật, 2 tool kia giữ nguyên; digest sai + thiếu tên trong checksums → exit 3, "index unchanged", không ký lại;
  - crash giả lập sau D1/D2/D4/D5 → index cũ vẫn phục vụ đầy đủ qua by-hash; chạy lại → "same SHA-256 (resuming)"; crash sau D6 → lần sau hội tụ;
  - mồ côi (crash sau D1 rồi upstream rút bản) → retirements `orphan` → xóa sau grace;
  - I1/I6: upstream đổi nội dung cùng version → tool fail exit 3, object cũ không bị ghi đè;
  - nFPM tái lập được (2 lần build → cùng SHA-256), glab pass-through byte-for-byte;
  - đọc state: repo rỗng không BOOTSTRAP → fail; thiếu retirements.json → fail; InRelease bị sửa → fail; keyring khác → fail;
  - **ADR-001 tương đương**: sau mỗi lần publish, tập stanza merge == `apt-ftparchive packages` trên toàn pool đang giữ (so từng trường) — **đạt** → giữ phương án (b). Logic merge (`merge_stanzas` + phần lọc trong `cmd_index`) < 60 dòng.

## nFPM tái lập (thử tay)
Cùng input, đổi mtime file nguồn, có/không `SOURCE_DATE_EPOCH` → cùng SHA-256 (`mtime` = thời điểm publish upstream trong config). nFPM **không** mở rộng biến môi trường trong `mtime`/`contents.src` → updater sinh config từ `packaging/nfpm.yaml`.

## Smoke test Podman với dữ liệu upstream THẬT (`tests/smoke/smoke.sh`, `SMOKE_ARM64=1`)
- BOOTSTRAP plan/build/publish thật: 18 gói (glab 1.133–1.135, gitleaks 8.29.1–8.30.1, osv-scanner 2.6.0–2.7.1), SHA-256 + digest + `slsa-verifier` thật (bản pin) cho osv-scanner — pass; repo 274 MB; lần chạy ngay sau: `mode: noop`, không ghi.
- Tự kiểm chữ ký sau khi ký: `sqv` và `gpgv` đều OK với khóa công khai.
- Client (HTTP 127.0.0.1, deb822 + `Signed-By: /etc/apt/keyrings/duo-apt.asc`):
  | Image | apt | Verifier | Kết quả |
  |---|---|---|---|
  | debian:trixie amd64 | 3.0.4 | sqv 1.3.0 | install 3 tool OK, `--version` OK, rollback `glab=1.134.0` OK |
  | ubuntu:24.04 amd64 | 2.8.4ubuntu0.1 | gpgv 2.4.4 | như trên |
  | debian:trixie arm64 (qemu-user-static) | 3.0.4 | sqv 1.3.0 | như trên |
- Log HTTP: apt chỉ gọi `GET /dists/stable/InRelease` và `…/binary-<arch>/by-hash/SHA256/<hash>` (Packages.xz) → xác nhận Release chỉ SHA256 khiến apt dùng by-hash/SHA256 (review M1).
- ed25519 (primary [C] + subkey [S]) được chấp nhận bởi cả sqv (apt 3) và gpgv (apt 2.8).
- `.deb` glab có `Section:` rỗng: apt-ftparchive bỏ trường rỗng, apt không cảnh báo.
