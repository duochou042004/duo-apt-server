# ADR-007 — Thêm pipx và rclone (bỏ phụ thuộc WakeMeOps)

- Trạng thái: **Chấp nhận** (người dùng duyệt 2026-12-19) · Ngày: 2026-12-19 · Liên quan: brief §2, §4, §6, §13; ADR-001, ADR-002
- Nguồn đề xuất: người dùng (2026-12-19): thêm `pipx` (pypa/pipx, luôn theo bản stable mới nhất) và `rclone` để bỏ WakeMeOps; pipx phải chạy bằng Python của Debian (không kéo Python riêng như gói WakeMeOps), vẫn xác minh checksum, và nâng cấp đè được bản `1.21.3-1~ops2deb` đang cài.

## Bối cảnh (kiểm 2026-12-19)
- Máy người dùng có từ WakeMeOps: `glab 1.139.0-1~ops2deb`, `pipx 1.21.3-1~ops2deb` (Depends `python3.11-build-standalone`, 56 MB), `rclone 1.76.1-2~ops2deb`, `trivy 0.77.0-1~ops2deb`. trivy đã có repo chính thức của Aqua (`trivy.list`) → **không** đưa vào duo-apt.
- **pipx upstream** (GitHub `pypa/pipx`): mỗi release chỉ có **1 asset `pipx.pyz`** (zipapp, shebang `#!/usr/bin/env python3`, đã gói sẵn thư viện phụ thuộc trong `site-packages/`), cần Python ≥ 3.11. **Không có file checksum.** Release **immutable** (`"immutable": true`), API trả `digest: sha256:…`; có release attestation (`https://in-toto.io/attestation/release/v0.2`) do GitHub ký. Tần suất cao (3 bản ngày 2026-12-17).
- Wheel PyPI của pipx 1.21.8 đòi `packaging>=26.3`, `platformdirs>=4.12.2`, `argcomplete>=3.7.2`… — trixie cũ hơn → **không** đóng gói wheel vào `dist-packages` phụ thuộc gói Debian được.
- **rclone upstream** (GitHub `rclone/rclone`): `.deb` chính thức amd64/arm64 (~32 MB; `Version: 1.76.1`, `/usr/bin/rclone` + man page), `SHA256SUMS` (clearsigned PGP), API digest. Release không immutable.
- So sánh phiên bản (`dpkg --compare-versions`): `1.21.8-1 > 1.21.3-1~ops2deb` ✓; `1.76.1 < 1.76.1-2~ops2deb` và `1.140.0 < 1.140.0-1~ops2deb` (passthrough thua WakeMeOps khi **cùng** upstream version).

## Quyết định
1. **rclone = passthrough** `.deb` chính thức (như glab): `asset: rclone-v{version}-linux-{arch}.deb`, `checksums: SHA256SUMS` + API digest, kiểm `Package/Version/Architecture` bên trong `.deb`. Không sửa version (không dùng revision giả kiểu `1.76.1-3`). Chuyển từ WakeMeOps: gỡ nguồn WakeMeOps rồi `apt install rclone=<bản duo-apt> --allow-downgrades` một lần (hoặc chờ upstream ra bản mới hơn) — README.
2. **pipx = repackage nFPM thành 1 gói `Architecture: all`** (`pipx_<ver>-1_all.deb`):
   - `/usr/lib/pipx/pipx.pyz` (0644, cùng đường dẫn gói WakeMeOps) + launcher `/usr/bin/pipx` (0755, `packaging/pipx/pipx`): `exec /usr/bin/python3 /usr/lib/pipx/pipx.pyz "$@"` → venv tạo bằng Python của Debian.
   - `Depends: python3 (>= 3.11), python3-venv`. Không phụ thuộc thư viện Python của Debian (đã bundled trong `.pyz`).
   - Cùng tên gói + cùng đường dẫn → `apt upgrade` thay thẳng gói WakeMeOps; `python3.11-build-standalone` thành autoremovable.
3. **Xác minh pipx = `digest_only: true`** (chỉ cho nguồn GitHub): SHA-256 của asset phải khớp **API digest** (bắt buộc có, dạng `sha256:<hex>`) **và** release phải `immutable: true`; thiếu một trong hai → fail closed cho tool đó (ADR-002). Khác các gói khác: không có file checksum do upstream công bố; immutable đảm bảo asset không bị thay sau khi đăng.
4. **Hỗ trợ `Architecture: all` trong updater**: build 1 lần, liệt kê trong **mọi** `binary-<arch>/Packages`; khi sinh index, stanza `all` được gom từ mọi index cũ (index thiếu — ví dụ arch thêm sau — được bổ sung lại). Retention/retire/xóa theo `Filename` như cũ (1 object).
5. Trường repackage mới (tùy chọn): `install_mode` (0644|0755), `depends` (danh sách `pkg` hoặc `pkg (op ver)`), `extra_files` (`src` trong `packaging/`, `dst` dưới `/usr/`, `mode`). Đổi launcher → **tăng `revision`** (I1 cấm ghi đè cùng version).

## Phương án đã loại
- pipx từ wheel PyPI vào `dist-packages` + Depends thư viện Debian: thư viện trixie quá cũ.
- pipx build 2 gói amd64/arm64 giống hệt nội dung (tránh code `all`): sai ngữ nghĩa Debian, gấp đôi object.
- Kiểm release attestation của GitHub (`gh release verify-asset`) trong CI: cần `gh` (pin) + token GitHub trong GitLab CI → hoãn (BACKLOG).
- rclone repackage với revision ≥ 3 để thắng `-2~ops2deb`: hack phiên bản vĩnh viễn; lợi ích chỉ cho 1 lần chuyển.
- Kiểm chữ ký PGP của `SHA256SUMS` rclone: chưa cần (tương đương mức gitleaks); có thể thêm sau.

## Hệ quả
- Repo: 5 gói; R2 +~0,2 GB (rclone 3 bản × 2 arch × ~32 MB) → ~0,5/10 GB. CI: publish nhiều lần hơn (pipx ra bản dày), mỗi lần ~1 phút → vẫn trong 400 phút (chung namespace — theo dõi).
- Client chuyển từ WakeMeOps (README): sau khi pipx lên bản duo-apt, chạy `pipx reinstall-all` (venv cũ trỏ vào `/usr/lib/python-build-standalone/3.11`) **trước** `apt autoremove`.
- Test: unit/e2e mới (arch all, digest_only fail-closed, arch thêm sau, nfpm tái lập); smoke test Podman/Docker gồm kịch bản nâng cấp từ pipx WakeMeOps.
