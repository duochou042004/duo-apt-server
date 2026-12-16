# Schedule 2026-12-16 — publish glab 1.139.0 + 1.140.0 (pipeline 3205616040)

Kiểm 2026-12-16 11:30 UTC.

## Pipeline
- 3205616040, `source=schedule`, **success**, 2026-12-16T04:09:36Z; job `update` 19022313778, 47 s.
- Log: `mode: publish`; glab desired **1.140.0, 1.139.0, 1.138.0** → build 4 `.deb` (1.139.0, 1.140.0 × amd64/arm64), retire 1.136.0 + 1.137.0 (4 file); gitleaks/osv-scanner không đổi. `index: changed=True uploads=4 errors=[]`; `signatures verified with sqv and gpgv`; `reconcile: 10 retired, 0 due for deletion`; `publish complete`.
- Upstream (`glab api projects/gitlab-org%2Fcli/releases`): v1.140.0 (2026-12-15 12:20), v1.139.0 (2026-12-14 03:02), v1.138.0 — không có `upcoming_release` → top 3 đúng. (Kế hoạch 2026-12-15 chỉ thấy 1.139.0; upstream ra 1.140.0 sau đó → retention thay 2 bản.)

## Trạng thái R2
- `InRelease` `Date: Wed, 16 Dec 2026 04:10:07 +0000`.
- `Packages` amd64 = arm64: glab 1.138.0/1.139.0/1.140.0; gitleaks 8.29.1-1/8.30.0-1/8.30.1-1; osv-scanner 2.6.0-1/2.7.0-1/2.7.1-1.
- `state/retirements.json`: 10 mục `retired_at 2026-12-16T04:09:49Z` — `.deb` glab 1.136.0/1.137.0 × 2 arch + 6 by-hash cũ. File vẫn trả 200 (trong grace) → xóa ở schedule 2026-12-19.

## Client test
- GitHub run 49785553790 (`workflow_dispatch`): Debian 13 + Ubuntu 26.10 × amd64/arm64 **success** — fingerprint OK, `glab 1.140.0`, gitleaks 8.30.1, osv-scanner 2.7.1, rollback `glab=1.139.0` OK. Billable 0 ms.
