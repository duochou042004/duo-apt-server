# Toolchain pin + image CI — 2026-12-05

## Toolchain (`ci/toolchain.lock`, linux amd64)
| Tool | Version | SHA-256 | Đối chiếu |
|---|---|---|---|
| nfpm | 2.49.0 (2026-11-12) | `2afaa5ff…125561c7` | `checksums.txt` upstream = GitHub `digest` = sha256sum local |
| slsa-verifier | 2.7.1 (2025-06-27) | `946dbec7…d5350339` | `SHA256SUM.md` (repo upstream) = GitHub `digest` = local; `slsa-verifier verify-artifact` trên provenance của chính nó: **PASSED** |
| rclone | 1.76.0 (2026-11-06) | `b00f00b3…2e46df7` | `SHA256SUMS` upstream = GitHub `digest` = local |

- `scripts/install-toolchain.sh` kiểm `sha256sum -c` trước khi giải nén; test sửa 1 byte → `checksum mismatch`, exit 1.
- Quan sát: GitHub release `slsa-verifier v2.7.1-rc.2` có `prerelease=false` → xác nhận cần lọc tag bằng regex `^v?\d+\.\d+\.\d+$` ngoài cờ `prerelease` (đã thành fixture test).

## Image CI
- `docker.io/library/python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7` (OCI image index, đa kiến trúc; bản amd64 `sha256:e123d49d…`, build 2026-11-24). Python 3.13.18.
- Có sẵn: `sqv` 1.3.0 (`/usr/bin/sqv`) → bước plan không cần cài gì ngoài PyYAML.
- Không có: `gpgv`, `gpg`, `apt-ftparchive`, `dpkg-deb`(dpkg-dev), `xz`, PyYAML → cài ở `install-toolchain.sh` (apt) và `ci/requirements.txt` (pip `--require-hashes`).

## Python deps (`ci/requirements.txt`, hash từ PyPI JSON API)
pyyaml 6.0.4 (wheel cp313 manylinux x86_64), yamllint 1.38.0, pathspec 1.1.1.
