# Lần schedule đầu tiên có publish — pipeline 3178378989 (2026-12-10)

Kiểm 2026-12-12 11:50 UTC.

## Pipeline
- 3178378989, `source=schedule`, **success**, tạo 2026-12-10T04:09:46Z; job `update` 18828409580, 59,9 s.
- Log (trích): `mode: publish`; glab desired **1.138.0, 1.137.0, 1.136.0** → build 6 `.deb` (pass-through, amd64+arm64), retire 1.133.0/1.134.0/1.135.0 (6 file); gitleaks, osv-scanner không đổi. `index: changed=True uploads=6 errors=[]`; `signatures verified with sqv and gpgv against keys/duo-apt.asc`; `reconcile: 12 retired, 0 due for deletion`; `publish complete`.
- Đối chiếu upstream (`glab api projects/gitlab-org%2Fcli/releases`): v1.136.0 (2026-12-08), v1.137.0 (2026-12-09 09:43), v1.138.0 (2026-12-09 20:32), không có `upcoming_release` → 3 bản mới nhất đúng. Upstream ra 3 bản giữa 2 lần chạy → retention thay toàn bộ 3 bản glab (đúng brief §4).

## Trạng thái R2 sau publish
- `InRelease` `Date: Thu, 10 Dec 2026 04:10:29 +0000`, `Acquire-By-Hash: yes`.
- `Packages` amd64 = arm64: glab 1.136.0/1.137.0/1.138.0; gitleaks 8.29.1-1/8.30.0-1/8.30.1-1; osv-scanner 2.6.0-1/2.7.0-1/2.7.1-1 (đúng 3 bản/gói).
- `state/retirements.json`: 12 mục `retired_at 2026-12-10T04:10:11Z` — 6 `.deb` glab cũ + 6 `by-hash` index cũ (3/arch). Chưa xóa gì (grace 24 h).
- Plan local (chỉ đọc) 2026-12-12: chỉ còn `delete (grace passed)` 6 `.deb` glab cũ (+ by-hash) → **lần schedule 2026-12-13 sẽ là lần xóa thật đầu tiên trên cloud** (cần kiểm sau).

## Client test (GitHub Actions)
- Run 48970678858 (`workflow_dispatch`), amd64 + arm64 **success**, billable 0 ms.
- Debian 13 và Ubuntu 26.10 (`ubuntu:rolling`) × amd64/arm64: fingerprint OK; cài `glab 1.138.0`, gitleaks 8.30.1, osv-scanner 2.7.1; rollback `glab=1.137.0` OK.
- Client-test hằng tuần (schedule) 2026-12-07 20:08 UTC cũng success.

## Chi phí
GitLab: 2 lần schedule (≈ 15 s + 60 s). GitHub: 0 ms billable. Không có gì phát sinh phí.
