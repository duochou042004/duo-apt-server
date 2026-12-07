# Client test với `ubuntu:rolling` — 2026-12-07

Yêu cầu người dùng: test Ubuntu bản mới nhất thay 24.04. Docker Hub (2026-12-07): `ubuntu:rolling` = `26.10` = `stonking` (digest `sha256:29ac5e68…f38dd`); `latest` = 26.04 (resolute); `24.04` = noble.

Thay đổi (commit `1692b62`, snapshot GitHub `3ec0004`): `.github/workflows/client-test.yml`, `tests/smoke/{client-remote,smoke}.sh` (mặc định `ubuntu:rolling`; `client-remote.sh` in thêm dòng `OS:`), README, PROJECT_BRIEF §9/§15, ARCHITECTURE §Phase 2, ADR-006 (mục cập nhật).

GitHub Actions run 47786818059 (`workflow_dispatch`): job amd64 **success**, arm64 **success**; billable 0 ms (repo public).

| Job | Image | OS | Fingerprint | osv-scanner | Rollback glab |
|---|---|---|---|---|---|
| amd64 | debian:trixie | Debian 13 (amd64) | OK | 2.7.1 | 1.134.0 OK |
| amd64 | ubuntu:rolling | Ubuntu 26.10 (amd64) | OK | 2.7.1 | 1.134.0 OK |
| arm64 | debian:trixie | Debian 13 (arm64) | OK | 2.7.1 | 1.134.0 OK |
| arm64 | ubuntu:rolling | Ubuntu 26.10 (arm64) | OK | 2.7.1 | 1.134.0 OK |

Lưu ý: `rolling` tự chuyển sang bản Ubuntu mới (27.04 dự kiến 04/2027) — client-test hằng tuần sẽ phát hiện nếu bản mới làm hỏng việc cài.
