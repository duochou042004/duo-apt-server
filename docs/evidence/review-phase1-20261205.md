# Review độc lập Phase 1 — 2026-12-05

Reviewer: subagent độc lập, read-only (chỉ đọc file + kiểm tra lệnh local trong scratchpad). Phạm vi: brief ↔ ARCHITECTURE ↔ ADR-001..004 ↔ CI; retention/xóa, thứ tự publish, ký GPG, CI.

| ID | Mức | Phát hiện | Xử lý (commit sau review) |
|---|---|---|---|
| B1 | Blocker | 404 `InRelease` bị hiểu là repo rỗng → ghi đè index thật, tool lỗi biến mất, retirements bị xóa | ≠200 = lỗi tầng chung; bootstrap chỉ với `BOOTSTRAP=1` + 404 (ARCH §7, ADR-002) |
| M1 | Major | apt-ftparchive mặc định liệt kê SHA512 → apt tra `by-hash/SHA512`, bản SHA256 vô dụng (đã kiểm local) | Release chỉ liệt kê SHA256 (ARCH §8); smoke test xác nhận |
| M2 | Major | Object mồ côi (job chết sau D1, version rời D) tồn tại mãi | List 2 prefix chỉ ở lần chạy có publish, mồ côi → retirements (ARCH §5.9) |
| M3 | Major | Version quay lại D rồi bị retire lại → xóa ngay, không grace | Xóa mục retirement khi được tham chiếu lại; upsert `retired_at=now`; I5 gồm by-hash (ARCH §5.8) |
| M4 | Major | `gpgv` không đọc keyring armored (đã kiểm local) | Dùng `sqv` ở bước plan; tự kiểm bằng sqv + gpgv (ARCH §7–8) |
| m1 | Minor | Brief nói biến File, ADR nói Variable | ADR-004: File + base64 một dòng; fallback ghi lại |
| m2 | Minor | Đổi tên file glab trong pool khác brief §14 | Ghi rõ sai khác có chủ đích (ARCH §3.1) |
| m3 | Minor | Secret có trong env khi xử lý archive upstream | `env -u` ở bước build; giải mã khóa chỉ trong publish.sh |
| m4 | Minor | Cache-buster theo pipeline id trùng khi retry | `CI_JOB_ID`+epoch; Packages.xz qua by-hash |
| m5 | Minor | rclone `--immutable` so size/modtime, không hash | Tự kiểm tồn tại + SHA-256 (I1) |
| m6 | Minor | Lần chạy chỉ có xóa không cần ký lại | Bỏ qua C, D1–D6 (ARCH §5.11) |
| m7 | Minor | Thiếu `RCLONE_CONFIG_R2_TYPE/PROVIDER` | Thêm vào `variables:` CI |
| m8 | Minor | Tool bị gỡ khỏi tools.yaml chưa định nghĩa | Retire tất cả (ARCH §5.10) |
| m9 | Minor | Cửa sổ 404 cố hữu khi index client cũ hơn grace | Chấp nhận; README: `apt update` trước `apt install` |
| nits | Nit | validate thiếu yamllint/--dry-run; plan phải tự tạo `out/`; diễn đạt I6 | Đã sửa trong ARCH §5, §9 |

Mục reviewer xác nhận OK: thứ tự publish; ghi retirements trước index; revision bump không ghi đè; ADR-001 (b) với test tương đương làm cổng; workflow rules + protected vars; resource_group; base64 masked+hidden; GNUPGHOME tạm; ed25519 với sqv/gpgv; không Valid-Until; Cache-Control; DeleteObject từng key; chi phí $0; top-3 semver.
