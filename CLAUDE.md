# CLAUDE.md — duo-apt-server

Điểm vào cho mọi session Claude Code. **Đọc `PROJECT_BRIEF.md` trước tiên** (nguồn sự thật cao nhất).

Thứ tự đọc: `PROJECT_BRIEF.md` → `docs/handoff/` mới nhất → `docs/STATUS.md` → `docs/BACKLOG.md` → `docs/ARCHITECTURE.md` + `docs/decisions/ADR-*.md`. Hai báo cáo nghiên cứu chỉ là bằng chứng nền, **không sửa**.

Ưu tiên khi mâu thuẫn: PROJECT_BRIEF > ADR > ARCHITECTURE > handoff > báo cáo nghiên cứu.

## Quy tắc ngắn
- Không dựa vào lịch sử chat/bộ nhớ; mọi trạng thái nằm trong file repo.
- Làm theo Phase (brief §9); dừng ở cổng ⛔ chờ người dùng duyệt.
- $0: không Premium, compute minutes mua thêm, VPS, domain mới, dịch vụ trả phí.
- Không tạo tài nguyên GitLab/Cloudflare trước khi Phase 1 được duyệt (tạo từ Phase 3).
- Không xóa project/bucket/khóa; không force-push `main`; không in secret; không commit private key/token/.env.
- Không `sudo` cài gói — báo người dùng lệnh cài.
- Checkpoint: cập nhật `docs/STATUS.md` + `docs/BACKLOG.md` và commit sau mỗi bước xong.
- Context: ~300K bắt đầu handoff; 400K giới hạn cứng. Handoff theo skill `.claude/skills/session-handoff`.
- Thay đổi rủi ro cao (retention/xóa, ký GPG, thứ tự publish, secrets, CI) → review bằng subagent độc lập.
- Tài liệu tiếng Việt; goal prompt tiếng Anh (US) < 4.000 ký tự.
