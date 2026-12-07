# Kiểm free tier — 2026-12-07 (P4-c, tháng đầu tính đến ngày 7)

Nguồn: `glab api graphql` (ciMinutesUsage) + `glab api` pipelines/jobs; Cloudflare GraphQL Analytics (`r2OperationsAdaptiveGroups`, `r2StorageAdaptiveGroups`) qua Cloudflare MCP, chỉ đọc. Phân loại Class A/B theo https://developers.cloudflare.com/r2/pricing/ (đọc 2026-12-07).

## GitLab compute minutes (namespace `duochou042004`, id 138227299, user, project private)

| Tháng | Minutes (quota) | Shared runner duration (s) |
|---|---|---|
| 2026-12 (tới ngày 7) | **3** | 186 |
| 2026-10 | **410** (> 400) | 24 502 |
| 2026-09 | 192 | 11 498 |
| 2026-08 | **423** (> 400) | 25 302 |
| 2026-07 | 182 | 10 932 |

- duo-apt tháng 12: 4 job `update` = 189 s (bootstrap 137 s, 3 no-op 15–21 s). Ước lượng ổn định: ~10 no-op × ~0,3 phút + vài publish × ~1–2,5 phút ≈ **5–10 phút/tháng** (thấp hơn nhiều so với ước lượng 15–30 phút trong ARCHITECTURE §10).
- ⚠️ **Quota 400 phút tính cho cả namespace**, không theo project. Tháng 7–10 đã dùng 182–423 phút bởi **các project khác** (duo-apt tạo 2026-12-05); tháng 8 và 10 vượt 400. Vượt quota trên GitLab Free **không tự thu tiền** — job trên instance runner bị dừng tới đầu tháng sau (không mua thêm minutes). Hệ quả: nếu project khác dùng hết quota, schedule duo-apt sẽ fail tới ngày 1 tháng sau (repo vẫn phục vụ client bình thường, chỉ chậm cập nhật).

## Cloudflare R2 (account, 2026-12-01 → 2026-12-07)

Storage bucket `duo-apt` (mẫu 2026-12-07 04:50Z): **35 object, 286 918 685 B ≈ 0,29 GB** (free 10 GB-month → ~2,9%). Bucket duy nhất có dữ liệu trong account.

Operations bucket `duo-apt` (tổng 183):

| Lớp | Action: requests | Tổng |
|---|---|---|
| Class A | PutObject 36, ListObjects 8, ListMultipartUploads 4, PutBucket 1 | **49** / 1 000 000 |
| Class B | GetObject 73, HeadObject 46, HeadBucket 5, GetBucketLifecycleConfiguration 2, GetBucketCors 1 | **127** / 10 000 000 |
| Khác (Dashboard: GetBucketSippyConfiguration 4, GetBucketNotificationConfiguration 3) | không có trong danh sách A/B | 7 |

Ops cấp account (không gắn bucket, chủ yếu Dashboard/ListBuckets): 31 — kể cả tính hết là Class A vẫn < 100.

## Kết luận
Tháng 12 nằm sâu trong free tier: GitLab 3/400 phút (duo-apt), R2 ~0,29 GB, ~80 Class A, ~130 Class B. Rủi ro duy nhất: quota GitLab dùng chung namespace với project khác (xem trên). Lặp lại hằng tháng bằng skill `.claude/skills/free-tier-check`.
