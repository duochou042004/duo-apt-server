# ADR-006 Bước A — GitHub mirror + CI test — 2026-12-07

- Repo public `https://github.com/duochou042004/duo-apt-server` tạo bằng `gh repo create --public --disable-wiki`.
- `scripts/sync-github.sh` đẩy snapshot `b6b3192` = cây của GitLab `main` `560dcce`, **1 commit, không lịch sử**, tác giả/committer `135544218+duochou042004@users.noreply.github.com` (kiểm bằng `gh api repos/.../commits`). Trước khi public: `gitleaks git` 35 commit → no leaks.
- Hook `pre-push` (giả lập input, không đẩy thật): đẩy `main` có lịch sử → rc=1 "refusing to publish non-snapshot commits"; snapshot → rc=0; remote GitLab → rc=0.

| Run | Workflow | Kết quả |
|---|---|---|
| 47761567305 | validate (push) | success, 60 s — `Ran 41 tests in 42.030s OK` (toolchain pin → e2e chạy, không skip) |
| 47761645925 | client-test (dispatch) | success — amd64 52 s, arm64 45 s; trixie + noble mỗi arch: `fingerprint OK: 1 51EE…C837`, cài 3 tool, `osv-scanner version: 2.7.1`, `rollback OK: 1.134.0`, `client-remote: all OK` |

Chi phí: `GET /repos/.../actions/runs/47761645925/timing` → `billable.UBUNTU.total_ms = 0` cho cả 2 job (gồm `ubuntu-24.04-arm`) → runner arm64 miễn phí cho repo public (xác nhận điểm còn mở trong `github-actions-limits-20261207.md`). API billing usage của user không đọc được bằng scope hiện tại (không cần).
