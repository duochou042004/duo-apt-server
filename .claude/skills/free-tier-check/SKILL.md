---
name: free-tier-check
description: Đo usage free tier hằng tháng của duo-apt-server (GitLab compute minutes của namespace, R2 storage + Class A/B qua Cloudflare GraphQL Analytics, chỉ đọc) và ghi docs/evidence/free-tier-check-YYYYMMDD.md.
---

# free-tier-check

Chỉ đọc. Không tạo/sửa tài nguyên. Ghi kết quả vào `docs/evidence/free-tier-check-$(date -u +%Y%m%d).md` theo mẫu `free-tier-check-20261207.md`, rồi commit.

## 1. GitLab compute minutes (quota 400/tháng cho **cả namespace**)
```bash
glab api graphql -f query='query { ciMinutesUsage(namespaceId: "gid://gitlab/Namespace/138227299") { nodes { monthIso8601 minutes sharedRunnersDuration } } }' | jq -c '.data.ciMinutesUsage.nodes[]'
```
Phần của duo-apt trong tháng (đổi `updated_after`):
```bash
glab api "projects/89913922/pipelines?per_page=100&updated_after=2026-12-01T00:00:00Z" | jq -r '.[].id' | while read p; do glab api projects/89913922/pipelines/$p/jobs | jq -r --arg p "$p" '.[]|"\($p) \(.name) \(.status) \(.duration // 0)"'; done | awk '{print; s+=$4} END {printf "TOTAL %.1f min\n", s/60}'
```
Cảnh báo nếu namespace > 300 phút (project khác có thể làm schedule duo-apt fail tới đầu tháng sau).

## 2. R2 (Cloudflare MCP `execute`, POST `/graphql`)
```graphql
query($a:String!,$s:Date!,$e:Date!,$st:Time!,$et:Time!){viewer{accounts(filter:{accountTag:$a}){
  ops: r2OperationsAdaptiveGroups(limit:200, filter:{date_geq:$s, date_leq:$e}){ sum{requests} dimensions{actionType bucketName} }
  stor: r2StorageAdaptiveGroups(limit:20, filter:{datetime_geq:$st, datetime_leq:$et}, orderBy:[datetime_DESC]){ max{objectCount payloadSize} dimensions{datetime bucketName} }
}}}
```
Biến: `a` = accountId, `s/e` = ngày đầu/cuối tháng, `st/et` = cửa sổ vài giờ gần nhất.
Phân loại (https://developers.cloudflare.com/r2/pricing/): **Class A** = ListBuckets, PutBucket, ListObjects, PutObject, CopyObject, *MultipartUpload, UploadPart*, ListParts, PutBucket{Encryption,Cors,LifecycleConfiguration}. **Class B** = HeadBucket, HeadObject, GetObject, UsageSummary, GetBucket{Encryption,Location,Cors,LifecycleConfiguration}. DeleteObject miễn phí.
Free: 10 GB-month, 1M Class A, 10M Class B (account, chỉ Standard). Cảnh báo nếu > 50%.

## 3. Cập nhật
`docs/STATUS.md` (một dòng), commit `docs: free-tier check YYYYMMDD`.
