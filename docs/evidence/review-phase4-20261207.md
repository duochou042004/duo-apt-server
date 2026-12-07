# Review độc lập Phase 4 (README + RUNBOOK) — 2026-12-07

Subagent general-purpose, chỉ đọc, đối chiếu `publish.sh`, `updater.py`, `.gitlab-ci.yml`, `set-r2-vars.sh`, ARCHITECTURE, ADR-004, evidence diễn tập. Kết luận reviewer: §5 (gia hạn) đúng và an toàn; không BLOCKER; không có gì tốn tiền.

| # | Mức | Phát hiện | Xử lý |
|---|---|---|---|
| 1 | MAJOR | RUNBOOK §6 ký detached trên output `sqv --output` (mất `\n` cuối) → `Release.gpg` không khớp `Release` trên R2 | Sửa: tải nguyên `Release`, ký trên chính file đó, tự kiểm cả hai chữ ký bằng `sqv` với keyring mới (`RESIGN OK`) |
| 2 | MAJOR | §6: "sqv với keyring cũ qua" không chứng minh index sạch khi subkey lộ | Sửa: ghi rõ; thêm bước đối chiếu `Date` với log pipeline hợp lệ + SHA-256 `.deb` với upstream, lệch → dừng, dựng lại (§8.3); thêm bước 0 tắt schedule, bật lại ở bước 6 |
| 3 | MAJOR | README chỉ kiểm `fpr` đầu tiên → khóa lạ nối thêm vẫn `OK` | Sửa: yêu cầu đúng 1 `pub` + fpr khớp (README, `tests/smoke/client-remote.sh`, ARCH §12). Kiểm: keyring thật OK; thật+lạ → `MISMATCH: 2 …`; chỉ khóa lạ → MISMATCH |
| 4 | MINOR | §5 ghi đè bản sao lưu offline duy nhất | Sửa: tên có ngày, kiểm đọc được, ≥ 2 USB rồi mới xóa bản cũ |
| 5 | MINOR | Tự kiểm không fail-closed khi `sec` không có `#` | Sửa: awk `exit 1` → không in `SELF-CHECK OK` |
| 6 | MINOR | Bảng mã thoát chưa chính xác (3 từ plan no-op; publish.sh trả mã lệnh hỏng) | Sửa §0, §3.1, §3.2 |
| 7 | MINOR | §6 chỉ xoay token R2 "nếu nghi ngờ" | Sửa: luôn xoay |
| 8 | MINOR | §8.4 id cứng; `update` không tạo biến | Sửa: nhắc sửa `PID/REPO`, dùng `glab variable set --type file …` |
| 9 | MINOR | README: cùng bản upstream thì `…-1~ops2deb` > bản duo-apt | Xác nhận bằng `dpkg --compare-versions`. Sửa: pin `/etc/apt/preferences.d/duo-apt.pref` priority 900 khi giữ WakeMeOps; kiểm Podman trixie: `Candidate: 1.135.0`, `1.135.0 900` |
| 10 | NIT | Upload Dashboard không đặt Cache-Control | Ghi chú trong §5 bước 11 |
| 11 | NIT | §8.2 dễ làm nhầm trên repo sống | Thêm cảnh báo đậm |
| 12 | NIT | Build local cần toolchain | Ghi chú §4 bước 5 |

Sau sửa: `tests/smoke/client-remote.sh debian:trixie` → fingerprint OK (1 khóa), cài 3 tool, rollback OK; shellcheck OK.
