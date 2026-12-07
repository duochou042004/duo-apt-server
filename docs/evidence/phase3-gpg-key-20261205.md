# Phase 3 — P3-1 khóa ký GPG (2026-12-05)

Mô hình A (ADR-004). Tạo trong `GNUPGHOME` tạm (scratchpad session, chmod 700), không passphrase lúc tạo; **không in khóa bí mật**.

```
gpg --quick-gen-key "Duo APT Signing <apt@duo-apt.invalid>" ed25519 cert 0
gpg --quick-add-key <FPR> ed25519 sign 2y
```

| | Giá trị |
|---|---|
| Primary (cert, không hết hạn) | `51EEBF678BE022FD727AD9DC5A4A644D537FC837` |
| Subkey sign (hết hạn 2028-12-04) | `52AE1D05FF7E5DCD8B1234C16DB71CE4FDAA3802` |

Sản phẩm:
- `keys/duo-apt.asc` — chỉ khóa công khai (commit). Không chứa `PRIVATE`.
- Bản offline cho người dùng (ngoài repo, 0600): `/home/deb/duo-apt-key-offline/{duo-apt-full.secret.asc, duo-apt-revocation.rev, duo-apt.asc}` — **người dùng cần đặt passphrase + chuyển offline (USB/giấy), rồi xóa bản trên đĩa.**
- Bản CI: `gpg --export-secret-subkeys | base64 -w0` (780 byte, một dòng) → biến `APT_SIGNING_KEY_B64` ở P3-3.

Kiểm chứng (output rút gọn):
- Import bản CI vào GNUPGHOME sạch: `sec secret-flag=#` (primary là stub), `ssb secret-flag=+ caps=s` → đúng mô hình A (publish.sh R7 sẽ chấp nhận).
- Ký clearsign bằng bản CI → `sqv --keyring keys/duo-apt.asc` OK; `gpgv` (keyring dearmor) "Good signature".

## Cất khóa offline (2026-12-07, người dùng thực hiện)
- Người dùng tự đặt passphrase cho khóa đầy đủ (primary + subkey), xuất bản có passphrase, thử ký (hỏi passphrase → OK), chép bản có passphrase + `duo-apt-revocation.rev` + `duo-apt.asc` ra USB offline (kiểm `sha256sum -c`), rồi `shred -u`/xóa thư mục trên đĩa. Claude không đọc file khóa nào.
- Kiểm của Claude (chỉ liệt kê, 2026-12-07): `ls -ld /home/deb/duo-apt-key-offline` → "No such file or directory"; `find /home/deb -maxdepth 3 -name 'duo-apt-full*' -o -name 'duo-apt-revocation*'` → không có; `gpg --list-secret-keys 51EEBF67…C837` (keyring mặc định) → "No secret key".
- Hạn chế: `shred` không bảo đảm trên SSD/FS journaling; CI chỉ giữ subkey nên không ảnh hưởng ký.
- Cần cho: gia hạn subkey trước 2028-12-04, thu hồi/thay khóa nếu CI lộ (runbook Phase 4).
