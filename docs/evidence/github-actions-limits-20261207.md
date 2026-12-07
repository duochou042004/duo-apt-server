# GitHub Actions — giới hạn liên quan (đọc docs.github.com 2026-12-07)

| Thông tin | Nguồn |
|---|---|
| "The use of standard GitHub-hosted runners is free: In public repositories"; larger runners vẫn tính phí | https://docs.github.com/en/billing/managing-billing-for-your-products/managing-billing-for-github-actions/about-billing-for-github-actions |
| arm64 `ubuntu-24.04-arm` cho repo public: **chưa xác nhận** từ trang đã đọc (bảng giá có "Linux 2-core (arm64)") — kiểm trước khi dùng | https://docs.github.com/en/actions/using-github-hosted-runners/using-github-hosted-runners/about-github-hosted-runners |
| "In a public repository, scheduled workflows are automatically disabled when no repository activity has occurred in 60 days." | https://docs.github.com/en/actions/managing-workflow-runs-and-deployments/managing-workflow-runs/disabling-and-enabling-a-workflow |
| "With the exception of GITHUB_TOKEN, secrets are not passed to the runner when a workflow is triggered from a forked repository." | https://docs.github.com/en/actions/security-for-github-actions/security-guides/using-secrets-in-github-actions |
| "The rate limit for GITHUB_TOKEN is 1,000 requests per hour per repository." | https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api |
| Job ≤ 6 h; Free plan 20 job đồng thời | https://docs.github.com/en/actions/reference/limits |

Kiểm local (2026-12-07): `gh auth status` → logged in `duochou042004`, scope `repo`, `workflow`. `gitleaks git` 35 commit → no leaks. Tác giả commit: `duochou042004 <Gmail cá nhân>`.
