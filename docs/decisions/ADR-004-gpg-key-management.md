# ADR-004 — Quản lý khóa ký GPG

- Trạng thái: **Chấp nhận — mô hình A (primary offline + signing subkey cho CI)** (người dùng, 2026-12-05). UID tên/email: **còn chờ người dùng** (cần trước Phase 3, không chặn Phase 2) · Ngày: 2026-12-05 · Liên quan: brief §13, evidence `free-tier-20261205.md` (biến CI)

## Bối cảnh
- Khóa chỉ dùng ký repo. Private key chỉ ở biến CI + bản offline của người dùng.
- GitLab: biến Masked/Hidden phải **một dòng, không khoảng trắng, ≥ 8 ký tự**; ký tự cho phép có `+ / =` → base64 một dòng đạt yêu cầu; khóa armored nhiều dòng thì **không** mask được. Biến File giới hạn 1 MiB, thường 128 KiB/10 000 ký tự trên UI.

## Phương án mô hình khóa
- **A. Primary offline + signing subkey cho CI** (khuyến nghị): primary ed25519 chỉ có quyền certify, giữ offline (USB/giấy). Subkey ed25519 sign, hạn 2 năm, export bằng `gpg --export-secret-subkeys` → CI chỉ có subkey. Lộ CI → thu hồi subkey bằng primary offline, tạo subkey mới; fingerprint primary (công bố trong README) **không đổi**. Chi phí: thêm vài lệnh khi tạo/gia hạn.
- **B. Một khóa ký đơn** ed25519, hạn 2 năm, cùng khóa ở CI và bản offline. Đơn giản nhất; lộ khóa → phải tạo khóa mới, fingerprint mới, mọi client cài lại keyring.

Cả hai: mỗi lần gia hạn/xoay subkey, client phải tải lại `duo-apt.asc` (apt đọc keyring từ file). Runbook Phase 4.

## Quyết định lưu trữ (áp dụng cho A hoặc B)
- Biến `APT_SIGNING_KEY_B64` = `base64 -w0` của khóa bí mật dạng binary (không armor). Kiểu **File** (đúng brief §9/§13), **Protected + Masked and hidden**, chỉ dùng trên `main` protected. Nếu GitLab không cho mask biến File → dùng kiểu Variable và ghi sai khác vào đây (Phase 3 kiểm).
- Khóa chỉ giải mã trong `publish.sh`; bước build chạy dưới `env -u` để không thấy secret; tự kiểm chữ ký bằng `sqv` và `gpgv`.
- Job: `GNUPGHOME=$(mktemp -d)`, `chmod 700`, giải mã base64 vào file trong `GNUPGHOME`, import, xóa file, ký, `gpgv` tự kiểm, `trap` xóa thư mục + `gpgconf --kill all` khi EXIT.
- Khóa không có passphrase trong CI (passphrase trong biến CI không thêm bảo vệ thật). Bản offline của người dùng nên có passphrase.
- Thuật toán ed25519 (APT ≥ 1.x/gpgv 2.2 hỗ trợ; Debian 13, Ubuntu 24.04 OK). Kiểm chứng bằng smoke test Phase 2.
- Repo chỉ commit `keys/duo-apt.asc` (công khai). `.gitignore` chặn `*.secret.asc`, `*.key`.
- Tạo khóa: trên máy người dùng (hoặc Claude tạo trong `GNUPGHOME` tạm theo yêu cầu người dùng ở Phase 3, không in khóa bí mật, đưa thẳng vào biến CI bằng `glab variable set` đọc từ file/stdin).

## Câu hỏi cho người dùng
- Chọn A (primary offline + subkey) hay B (khóa đơn)?
- Tên/email UID cho khóa (vd `Duo APT Signing <...>`)? Email có thể là địa chỉ không nhận thư.

## Quyết định của người dùng (2026-12-05)
- Chọn **A**: primary ed25519 (certify) giữ offline; subkey ed25519 sign, hạn 2 năm, chỉ subkey vào CI (`gpg --export-secret-subkeys`).
- Còn chờ: tên + email cho UID (email có thể là địa chỉ không nhận thư). Phase 2 dùng khóa test tạm, không cần UID thật.

## Quyết định UID + duyệt Phase 3 (2026-12-05, session 4)
- Người dùng **duyệt bắt đầu Phase 3**; xác nhận R2 đã bật trên Dashboard; GitLab không yêu cầu xác minh thẻ.
- UID khóa: `Duo APT Signing <apt@duo-apt.invalid>` (`.invalid` không nhận thư — có chủ đích). `tools.yaml` `maintainer` = `Duo APT <apt@duo-apt.invalid>`.
- Phase 3: biến `APT_SIGNING_KEY_B64` tạo được ở kiểu **File + Protected + Masked + Hidden** (GitLab.com, 2026-12-05) → không cần fallback kiểu Variable.
