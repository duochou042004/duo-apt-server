# ADR-002 — Cô lập lỗi theo tool

- Trạng thái: **Chấp nhận** (người dùng duyệt Phase 1, 2026-12-05) · Ngày: 2026-12-05 · Liên quan: brief §5

## Bối cảnh
Một tool có thể lỗi (API lỗi, asset đổi tên, checksum sai, SLSA fail) trong khi tool khác có bản mới hợp lệ.

## Quyết định
- Lỗi ở bước resolve/download/verify/build của tool X → X **giữ nguyên** mọi stanza đang publish, **không** sinh retire cho X, không xóa gì của X.
- Các tool khác vẫn được build, index, ký, publish bình thường.
- Sau khi publish xong phần hợp lệ, job thoát **mã ≠ 0** (mã 3 = "publish một phần") để GitLab gửi email báo lỗi.
- Lỗi ở tầng chung (đọc/xác minh state, ký, upload index) → **dừng toàn bộ**, không publish gì thêm, exit ≠ 0.
- Đọc state trả ≠ 200 là lỗi tầng chung; 404 chỉ được coi là repo rỗng khi chạy tay với `BOOTSTRAP=1` (nếu không, một tool lỗi trong lần chạy có P = ∅ sẽ biến mất khỏi repo — review B1).
- Lỗi upload ở giữa D1–D6: dừng ngay; bất biến I1/I2/I5 + thứ tự upload đảm bảo lần chạy sau tự hồi phục.

## Phương án đã loại
- Fail toàn bộ khi một tool lỗi: an toàn hơn chút nhưng một upstream hỏng (vd đổi tên asset) chặn cập nhật bảo mật của tool khác hàng ngày.
- Bỏ qua lỗi và exit 0: lỗi âm thầm — đúng nguyên nhân WakeMeOps trễ.

## Hệ quả
Test Phase 2: fixture một tool checksum sai + một tool có bản mới → index chứa bản mới của tool tốt, tool lỗi giữ nguyên, exit 3.
