# ADR-006 — GitHub (public) làm CI dự phòng + CI test client

- Trạng thái: **Chấp nhận — chỉ Bước A** (người dùng, 2026-12-07); Bước B hoãn · Ngày: 2026-12-07 · Liên quan: brief §2, §5, §8; ADR-004, ADR-005; `free-tier-check-20261207.md`; `github-actions-limits-20261207.md`
- Nguồn đề xuất: người dùng (2026-12-07): "hết quota GitLab thì qua GitHub, repo GitHub public nên không giới hạn CI"; "muốn test thì test trên CI GitHub, máy hiện tại giữ nguyên".

## Bối cảnh
- Quota GitLab Free 400 phút/tháng là **của cả namespace**; tháng 8 và 10/2026 các project khác dùng > 400 → schedule duo-apt có thể dừng tới đầu tháng sau.
- GitHub Actions (đã đọc docs 2026-12-07): runner chuẩn **miễn phí cho repo public**; secrets **không** được truyền cho workflow từ fork PR; `GITHUB_TOKEN` 1 000 req/h/repo (giải luôn rủi ro rate limit GitHub API — P4-d); job tối đa 6 h. **Lưu ý:** repo public không có hoạt động 60 ngày → workflow `schedule` tự bị tắt.
- `gh` đã đăng nhập (`duochou042004`, scope `repo`, `workflow`).
- Kiểm trước khi public (2026-12-07): `gitleaks git` toàn lịch sử 35 commit → no leaks. Nhưng lịch sử commit chứa **email tác giả cá nhân** (Gmail) và tài liệu có đường dẫn `/home/deb`, project/namespace id GitLab, endpoint R2 (chứa Cloudflare account ID — không phải secret, không dùng được nếu không có token).

## Đề xuất
**Bước A (rủi ro thấp, không secret):** repo GitHub public `duochou042004/duo-apt-server`, cùng nội dung; thêm remote `github`, đẩy song song. Workflow:
- `client-test.yml`: `workflow_dispatch` + sau mỗi lần publish — chạy `tests/smoke/client-remote.sh` (Docker thay Podman) trên `ubuntu-24.04` (trixie, noble) và `ubuntu-24.04-arm` (arm64 native, cần kiểm còn miễn phí cho repo public). Thay cho test trên máy người dùng.
- `validate.yml`: unit test + `updater.py validate` khi PR/push.

**Bước B (cần secrets — người dùng nạp):** `update.yml` = bản sao job `update` của GitLab (cùng image pin digest, cùng `publish.sh`), `concurrency: apt-publish`, chỉ chạy trên `main`, secrets nằm trong GitHub **Environment** `apt-publish` giới hạn branch `main`. Vai trò: **dự phòng lạnh** — `workflow_dispatch` luôn có; `schedule` chỉ bật khi chuyển nền tảng.
- Không chạy song song hai nền tảng theo lịch: chuyển = tắt schedule GitLab (`glab schedule update 4605723 --active=false`) rồi bật schedule GitHub (và ngược lại). `publish.sh` đã có chốt chặn: hủy nếu `InRelease` trong bucket khác bản plan đã đọc.
- Secrets: `APT_SIGNING_KEY_B64` (người dùng xuất lại subkey từ USB theo RUNBOOK §5 bước 1–2, 5–7 rồi `gh secret set … --env apt-publish`; biến GitLab Hidden không đọc lại được), 2 khóa R2 (token R2 mới riêng cho GitHub, để thu hồi độc lập), `RCLONE_CONFIG_R2_ENDPOINT`, `R2_PUBLIC_URL`.

## Phương án đã cân nhắc
- **Chuyển hẳn sang GitHub (chính)**: miễn phí không giới hạn, nhưng schedule tự tắt sau 60 ngày repo không có commit (repo này ít commit) → cần commit "keepalive" hoặc bật lại tay; trái brief §2 (GitLab CI) → cần người dùng đổi brief. Không đề xuất làm mặc định.
- **GitLab push mirror → GitHub**: GitLab Free có push mirror, nhưng thêm token GitHub vào GitLab; hai remote đơn giản hơn.
- **Không làm gì**: chấp nhận repo chậm cập nhật vài ngày cuối tháng khi hết quota.

## Câu hỏi cho người dùng
1. Đồng ý tạo repo GitHub **public** với toàn bộ lịch sử (email tác giả Gmail sẽ công khai trong commit), hay đẩy **một commit sạch** (squash, tác giả dùng email noreply GitHub) và giữ lịch sử đầy đủ chỉ trên GitLab private?
2. Vai trò GitHub: chỉ Bước A (test) bây giờ, hay A + B (dự phòng publish)?
3. Nếu B: bạn sẵn sàng tạo token R2 thứ hai + xuất lại subkey từ USB để nạp secret GitHub?

## Hệ quả
- Brief §2 ghi "CI/CD: GitLab CI" — Bước A/B không thay thế, chỉ bổ sung; cập nhật ARCHITECTURE + RUNBOOK sau khi duyệt.
- Thêm một nơi giữ secrets (GitHub Environment) → bề mặt rủi ro tăng; giảm thiểu bằng token R2 riêng, Environment khóa branch, không chạy workflow publish cho PR.

## Quyết định của người dùng (2026-12-07)
- **Commit sạch**: GitHub public chỉ nhận snapshot cây `main` (không lịch sử GitLab), tác giả `135544218+duochou042004@users.noreply.github.com`, qua `scripts/sync-github.sh` (cài hook `pre-push` chặn commit không phải noreply). Lịch sử đầy đủ chỉ ở GitLab private. **Không bao giờ `git push github main`.**
- **Chỉ Bước A**: `.github/workflows/validate.yml` (yamllint, validate, plan fixtures, toolchain pin, 41 test) + `client-test.yml` (cài từ repo đã publish: trixie/noble trên `ubuntu-24.04` và `ubuntu-24.04-arm`; thủ công + hằng tuần). Không secret nào trên GitHub. Máy người dùng giữ nguyên (không dọn WakeMeOps/`/usr/local/bin`).
- Bước B (publish dự phòng) làm khi quota GitLab thực sự gây vấn đề; khi đó trả lời câu hỏi 3.

## Cập nhật 2026-12-07
- `client-test` (và `tests/smoke/{client-remote,smoke}.sh`) test Ubuntu bằng `ubuntu:rolling` (bản Ubuntu mới nhất, hiện 26.10) thay `ubuntu:24.04` (noble), theo yêu cầu người dùng. Runner GitHub (`ubuntu-24.04`, `ubuntu-24.04-arm`) giữ nguyên — chỉ là host chạy container.
