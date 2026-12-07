# ADR-001 — Cách sinh `Packages`

- Trạng thái: **Chấp nhận** (người dùng duyệt Phase 1, 2026-12-05) · Ngày: 2026-12-05 · Liên quan: brief §4, ARCHITECTURE §8

## Bối cảnh
Không đồng bộ pool từ R2 (brief §7). Mỗi lần publish phải sinh `Packages` cho `amd64`, `arm64` gồm ≤ 9 gói/arch (3 tool × 3 bản), trong đó chỉ vài gói là mới.

## Phương án
- **(a) Tải lại toàn bộ `.deb` còn giữ** (≤ 18 file, ~200–300 MB) rồi `apt-ftparchive packages` trên toàn pool. Đơn giản, chắc chắn đúng; tốn CI time (~1–2 phút tải) và ~18 Class B/lần publish (không đáng kể).
- **(b) Merge stanza:** đọc `Packages` hiện tại (đã xác minh chữ ký qua InRelease), bỏ stanza retire, thêm stanza do `apt-ftparchive packages` sinh cho riêng `.deb` mới (trong cây thư mục mô phỏng `pool/main/<c>/<pkg>/`), sắp theo (Package, Version).

## Quyết định
Chọn **(b)**, với điều kiện Phase 2 có test chứng minh: với cùng tập `.deb`, tập stanza do (b) sinh **trùng hoàn toàn** (so sánh từng trường) với `apt-ftparchive` chạy trên toàn pool. Nếu test không đạt hoặc logic merge vượt ~60 dòng → chuyển sang (a), ghi ADR mới.

## Lý do
- Stanza của `apt-ftparchive` chỉ phụ thuộc vào nội dung file + đường dẫn `Filename` → stanza cũ vẫn đúng nguyên văn khi file pool bất biến (I1).
- Không phải tải lại gói đã publish → phù hợp "chỉ build phần thay đổi", tiết kiệm CI minutes.
- `Packages` cũ được xác minh bằng chữ ký trước khi dùng, nên không mở thêm bề mặt tấn công.

## Hệ quả
- Cần parser deb822 đơn giản (stanza ngăn bởi dòng trống, trường nhiều dòng bắt đầu bằng khoảng trắng).
- Có chế độ khôi phục: `updater.py index --rebuild-from-pool` (tải mọi `.deb` được tham chiếu, chạy (a)) dùng khi nghi index hỏng.
