# P4-b — Diễn tập runbook §5 (gia hạn subkey) bằng khóa test dùng một lần — 2026-12-07

Toàn bộ trong scratchpad session (đã xóa sau khi chạy). **Không** dùng khóa thật; Claude không đọc khóa thật. GnuPG 2.4.7, sqv (Debian 13).

1. Mô phỏng bản offline: `--quick-gen-key ... ed25519 cert 0` + `--quick-add-key ... ed25519 sign 1d`, có passphrase, export `--armor --export-secret-keys`.
2. GNUPGHOME mới, import bản có passphrase; `gpg --quick-set-expire <primary> 2y <subkey>` → hạn subkey 1796707512 → 1859693115 (≈ +2 năm). Export pubkey mới: 2 khối `PGP PUBLIC`, không có `PRIVATE`.
3. Export subkey **không gỡ passphrase**: `gpg --export-secret-subkeys` trong batch → "error receiving key from agent: Timeout - skipped"; ở dạng có passphrase, CI (`--batch`, không passphrase) sẽ **không ký được** → runbook bắt buộc bước gỡ passphrase trong thư mục tạm.
4. Gỡ passphrase ở chế độ batch (`--passphrase-fd`/`--command-fd` + loopback): **thất bại** (2 biến thể). Gỡ tương tác `gpg --change-passphrase <primary>` (pinentry giả lập ghi lại hội thoại): hỏi passphrase cũ 1 lần → passphrase mới (trống) + CONFIRM "You have not entered a passphrase" → lặp lại cho subkey → rc=0.
5. Export subkey (760 ký tự base64) → import vào GNUPGHOME sạch như `publish.sh import_key`: `sec #` (primary stub, đạt kiểm R7), `ssb +`; `--clearsign` batch không passphrase → OK; `sqv --keyring <pubkey mới> --cleartext` → OK.
6. One-liner tự kiểm ở RUNBOOK §5 bước 7 chạy nguyên văn (đổi keyring sang khóa test) → `sec #`, `ssb +`, fingerprint, `SELF-CHECK OK`.

Chưa diễn tập: RUNBOOK §6 (thu hồi + subkey mới + ký lại thủ công), upload qua Cloudflare Dashboard, `glab variable update` với biến File thật (cú pháp kiểm bằng `glab variable update --help`: chỉ đổi thuộc tính được truyền).
