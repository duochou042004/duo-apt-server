---
name: session-handoff
description: Thủ tục kết thúc/chuyển giao session duo-apt-server an toàn qua file Markdown (khi chạm ~300K context, xong Phase, bị chặn chờ người dùng, hoặc người dùng yêu cầu). Dùng trước khi kết thúc bất kỳ session nào.
---

# session-handoff

Nguồn quy tắc: `PROJECT_BRIEF.md` §12. Session sau **không** có lịch sử chat — mọi thứ phải nằm trong file.

## Thủ tục
1. **Dọn trạng thái:** hoàn tất hoặc hoàn tác bước đang dở. `git status` phải sạch, hoặc ghi rõ thay đổi chưa commit trong handoff.
2. **Cập nhật** `docs/STATUS.md` (≤ 1 trang) và `docs/BACKLOG.md` (mỗi mục có tiêu chí "xong").
3. **Tên file:** `docs/handoff/HANDOFF-$(date -u +%Y%m%d)-NN.md`; `NN` = số thứ tự trong ngày, bắt đầu `01`:
   `ls docs/handoff/HANDOFF-$(date -u +%Y%m%d)-*.md 2>/dev/null | wc -l` → +1, đệm 2 chữ số.
4. **Viết handoff** theo template dưới (tiếng Việt). Mỗi mục "Đã xong" phải có bằng chứng (commit hash, file, `docs/evidence/...`).
5. **Goal prompt** (tiếng Anh US) đặt trong khối ```text ở mục cuối. Trích ra file tạm và đo:
   `awk '/^## Goal prompt/{f=1;next} f' <handoff> | sed '/^```/d' | wc -m` → phải < 4000.
   Goal prompt phải: nêu mục tiêu dự án, Phase hiện tại/tiếp theo, thứ tự đọc file (brief → handoff mới nhất → STATUS/BACKLOG → ARCHITECTURE/ADR), quyền hạn + giới hạn cứng, ngân sách context 300K/400K, yêu cầu handoff khi kết thúc.
6. **Commit:** `git add -A && git commit -m "docs: handoff YYYYMMDD-NN"` (kiểm tra không có secret trong diff).
7. **In goal prompt** nguyên văn trong một khối code ở cuối tin nhắn cuối cùng.

## Template
```markdown
# HANDOFF YYYYMMDD-NN
## Mục tiêu tổng / Phase hiện tại
## Đã xong (mỗi mục kèm bằng chứng: commit, file, output trong docs/evidence/)
## Đang dở (trạng thái chính xác, file liên quan)
## Quyết định đã đưa ra (+ lý do, link ADR)
## Câu hỏi mở / đang chờ người dùng
## Rủi ro & giả định chưa kiểm chứng
## Bước tiếp theo chính xác (có thứ tự, có lệnh)
## File đã tạo/sửa
## Lệnh kiểm tra nhanh trạng thái
## KHÔNG làm (những hướng đã loại bỏ)
## Goal prompt cho session sau (< 4.000 ký tự)
```
