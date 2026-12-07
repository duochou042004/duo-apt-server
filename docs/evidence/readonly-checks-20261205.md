# Kiểm tra read-only: Cloudflare, GitLab, upstream — 2026-12-05

## Cloudflare (MCP Cloudflare API, chỉ GET)
- 1 account (type standard). Account ID không ghi vào repo (không bí mật nhưng không cần).
- `GET /zones` → **0 zone**. Không có domain nào dùng được cho `apt.<domain>`.
- `GET /accounts/{id}/r2/buckets` → HTTP 403, code 10042 "Please enable R2 through the Cloudflare Dashboard." → **R2 chưa được bật** trên account.
- Hệ quả: (1) người dùng phải tự bật R2 subscription trên Dashboard (Phase 3, có thể yêu cầu phương thức thanh toán dù free tier — người dùng quyết định); (2) domain: xem ADR-003.

## GitLab
- Xem `env-check-20261205.md`: user `duochou042004`, namespace plan free, chưa có project `duo-apt-server`.

## Upstream release APIs (không token)
Lệnh: `curl https://gitlab.com/api/v4/projects/gitlab-org%2Fcli/releases?per_page=30`, `curl https://api.github.com/repos/{repo}/releases?per_page=30`.

| Tool | 3 bản stable mới nhất (semver) | Ghi chú |
|---|---|---|
| glab | v1.135.0 (2026-12-03), v1.134.0 (12-01), v1.133.0 (11-25) | Mọi release có `glab_{v}_linux_{amd64,arm64}.deb` + `checksums.txt` trong `assets.links`; `upcoming_release=false`. **v1.129.0 và v1.130.0 cùng ngày 2026-11-10** → xác nhận phải sắp theo semver, không theo ngày. |
| gitleaks | v8.30.1 (2026-03-21), v8.30.0 (2025-11-26), v8.29.1 (2025-11-19) | Asset `gitleaks_{v}_linux_{x64,arm64}.tar.gz` + `gitleaks_{v}_checksums.txt`; GitHub API có trường `digest: sha256:...` cho từng asset. |
| osv-scanner | v2.7.1 (2026-11-09), v2.7.0 (2026-10-12), v2.6.0 (2026-09-14) | `osv-scanner_linux_{amd64,arm64}`, `osv-scanner_SHA256SUMS`, `multiple.intoto.jsonl`; có `digest`. |

Lần publish đầu: 9 version × 2 arch = **18 gói** (khớp brief §4).
