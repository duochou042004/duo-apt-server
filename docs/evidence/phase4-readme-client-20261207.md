# P4-a — Kiểm README client (2026-12-07)

Trích nguyên văn các khối ```bash trong `README.md` (mục "Cài đặt trên client" + "Rollback về bản trước"), chạy trong container Podman sạch với `sudo(){ "$@"; }` và `APT::Get::Assume-Yes` (README để người dùng xác nhận tay).

| Image | Kết quả |
|---|---|
| `debian:trixie` | tải khóa → fingerprint OK (script `set -e` không dừng) → deb822 → `apt install glab gitleaks osv-scanner` OK → `apt install --allow-downgrades glab=1.134.0`: "downgrading glab (1.135.0) to (1.134.0)" → `apt-mark hold`: "glab set on hold." |
| `ubuntu:24.04` | giống trên: "downgrading glab from 1.135.0 to 1.134.0", "glab set on hold." |

Dòng in tóm tắt cuối của script test lỗi quoting (`${Package}` trong nháy kép) — lỗi của script test, không phải README.

Máy người dùng (đọc, không sửa): còn `/etc/apt/sources.list.d/wakemeops.sources` + `/usr/share/keyrings/wakemeops-keyring.asc`, `glab 1.130.0-1~ops2deb` từ WakeMeOps, `/usr/local/bin/gitleaks` cài tay; chưa có osv-scanner. README mục "Dọn bản cài cũ" khớp đúng các đường dẫn này.
