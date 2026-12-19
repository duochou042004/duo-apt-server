# Schedule 2026-12-19 — publish osv-scanner 2.8.0 + xóa 10 object (pipeline 3221380751)

Kiểm 2026-12-19 05:15 UTC.

## Pipeline
- 3221380751, `source=schedule`, **success**, 2026-12-19T04:09:05Z; job `update` 19140633869, 63 s.
- `mode: publish`. Desired: glab 1.140.0/1.139.0/1.138.0 (không đổi); gitleaks 8.30.1-1/8.30.0-1/8.29.1-1 (không đổi); **osv-scanner 2.8.0-1**/2.7.1-1/2.7.0-1 (upstream ra 2.8.0).
- Toolchain pin: nfpm 2.49.0, slsa-verifier 2.7.1, rclone 1.76.0. Build osv-scanner 2.8.0-1 amd64 + arm64 (SHA-256 + SLSA, fail closed → build thành công = đã verify).
- `index: changed=True uploads=2`; `signatures verified with sqv and gpgv against keys/duo-apt.asc`; `reconcile: 18 retired, 10 due for deletion`.
- Thứ tự D1 pool → D2 retirements → D3 by-hash → D4 Packages → D5 Release → D6 InRelease (cuối) → D7 xóa → D8 retirements → `publish complete`.
- D7: 10 dòng `deleted …` = đúng 10 mục retire ngày 2026-12-16 (glab 1.136.0/1.137.0 × amd64/arm64 + 6 by-hash, 3/arch).

## Trạng thái R2 sau chạy
- `glab_{1.136.0,1.137.0}_{amd64,arm64}.deb`: **404** (4/4). glab 1.138/1.139/1.140: 200.
- `Packages` amd64 = arm64: gitleaks 8.29.1-1/8.30.0-1/8.30.1-1; glab 1.138.0/1.139.0/1.140.0; osv-scanner 2.7.0-1/2.7.1-1/2.8.0-1 — đúng 3 bản/gói.
- `InRelease` `Date: Sat, 19 Dec 2026 04:09:54 +0000`, `Acquire-By-Hash: yes`; gpgv local: Good signature (subkey `52AE1D05…FDAA3802`).
- `state/retirements.json`: 8 mục mới (retired_at 2026-12-19T04:09:22Z): `osv-scanner_2.6.0-1_{amd64,arm64}.deb` (vẫn 200, trong grace) + 6 by-hash cũ → xóa ở schedule 2026-12-22.

## Client
- `client-test` chạy tay run 50447514171: **success** amd64 + arm64 (Debian 13 + ubuntu:rolling) — glab 1.140.0, osv-scanner 2.8.0, rollback glab 1.139.0 OK.
