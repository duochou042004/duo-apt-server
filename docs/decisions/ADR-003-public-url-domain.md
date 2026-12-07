# ADR-003 — URL công khai / domain cho repo

- Trạng thái: **Chấp nhận — phương án 1 (`r2.dev`)** (người dùng, 2026-12-05) · Ngày: 2026-12-05 · Liên quan: brief §7, evidence `readonly-checks-20261205.md`, `free-tier-20261205.md`

## Bối cảnh
- Cloudflare account hiện có **0 zone** → không có `apt.<domain>` sẵn. Brief cấm mua domain.
- Custom domain cho R2 phải là zone trong **cùng account**.
- `r2.dev`: Cloudflare ghi "rate-limited and should only be used for development purposes"; vượt giới hạn → 429; không có cache/WAF.

## Phương án
1. **`r2.dev` public URL** — $0, bật bằng một thao tác. Phù hợp vài máy cá nhân, lưu lượng rất thấp (apt update vài lần/ngày, mỗi gói tải 1 lần/bản). Rủi ro: rate limit không công bố con số; Cloudflare có thể đổi chính sách.
2. **Domain người dùng đã sở hữu** (đăng ký ở nơi khác) → thêm vào Cloudflare dạng zone Free (đổi nameserver của cả domain). $0 nếu đã có domain. Ảnh hưởng toàn bộ DNS của domain đó → chỉ người dùng quyết định.
3. (Loại) Mua domain mới — trái brief. (Loại) GitHub/GitLab Pages — trái quyết định hosting R2.

## Đề xuất
Chọn **1 (r2.dev)** ngay cho Phase 3; thiết kế không phụ thuộc host: URL nằm trong biến `R2_PUBLIC_URL`, client chỉ cần sửa một dòng `URIs:` khi chuyển sang phương án 2 sau này. CI chỉ đọc vài object/lần chạy, không đáng kể với rate limit.

## Câu hỏi cho người dùng
- Chấp nhận `r2.dev` cho dùng cá nhân? Hay có domain sẵn muốn thêm vào Cloudflare?

## Quyết định của người dùng (2026-12-05)
Đồng ý `r2.dev`. Nguyên tắc người dùng nhấn mạnh: **giữ mọi thứ miễn phí, tối ưu để luôn nằm trong free tier**, không phát sinh chi phí. Không mua domain. Có thể chuyển sang domain sẵn có sau này (chỉ đổi `R2_PUBLIC_URL` + dòng `URIs:` ở client).
