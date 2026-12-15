# Lần xóa thật đầu tiên trên R2 — pipeline 3191352881 (2026-12-13)

Kiểm 2026-12-15 04:00 UTC.

## Pipeline
- 3191352881, `source=schedule`, **success**, 2026-12-13T04:09:58Z; job `update` 18920448034, 43 s.
- Log: `mode: delete-only`; desired không đổi (glab 1.138/1.137/1.136; gitleaks 8.30.1-1/8.30.0-1/8.29.1-1; osv-scanner 2.7.1-1/2.7.0-1/2.6.0-1). `reconcile: 12 retired, 12 due for deletion`; `== D7 delete retired objects past grace (no index change)`; 12 dòng `deleted …` khớp **đúng** 12 mục `state/retirements.json` ghi ngày 2026-12-10 (6 `.deb` glab 1.133/1.134/1.135 × amd64/arm64 + 6 by-hash index cũ, 3/arch); `== D8` ghi lại retirements; `publish complete`.

## Trạng thái R2 sau xóa
- `pool/main/g/glab/glab_{1.133.0,1.134.0,1.135.0}_{amd64,arm64}.deb`: **404** (6/6). `glab_1.136.0_*.deb`: 200.
- by-hash cũ (mẫu `592b9cd8…`, `4d3cb4e5…`): 404. Mọi by-hash được `Release` hiện tại tham chiếu (Packages, .gz, .xz × 2 arch): 200.
- `InRelease` không đổi (`Date: Thu, 10 Dec 2026 04:10:29 +0000`) — không ghi lại index khi chỉ xóa.
- `Packages` amd64 = arm64 không đổi: 3 bản/gói.
- `state/retirements.json`: `entries` = 0.

## Client
- `client-test` hằng tuần (schedule) run 49447838636, 2026-12-15T02:34Z (sau lần xóa): **success** — Debian 13 + Ubuntu 26.10 × amd64/arm64 cài glab 1.138.0, rollback 1.137.0 OK. Không cần chạy tay thêm.

Kết luận: chu trình retention đầy đủ (retire → grace ≥ 24 h → delete) chạy đúng trên cloud lần đầu.
