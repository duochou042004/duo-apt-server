# ADR-005 — Cho phép pipeline nguồn `api` (chạy tay bằng glab)

- Trạng thái: **Chấp nhận** (người dùng, 2026-12-05, Phase 3) · Liên quan: brief §5 (manual run = `web` + `schedule`), ARCHITECTURE §4, §9

## Bối cảnh
`glab ci run` / `POST /projects/:id/pipeline` tạo pipeline nguồn `api`, không phải `web` → bị workflow rules bỏ qua. Không có cách khác để Claude/CLI chạy `DRY_RUN=1`/`BOOTSTRAP=1` mà không cần người dùng bấm UI.

## Quyết định
Thêm `api` vào `workflow:rules` và rule của job `update` (`$CI_PIPELINE_SOURCE =~ /^(schedule|web|api)$/` + protected + `main`).

## Lý do / rủi ro
- `api` yêu cầu token người dùng có quyền chạy pipeline trên `main` protected (Maintainer) — cùng mức tin cậy với nút "Run pipeline" (`web`).
- **Khác** Pipeline Trigger API (nguồn `trigger`, token trigger riêng) mà brief loại bỏ — vẫn **không** có rule `trigger`.
- Pipeline variables vẫn giới hạn Maintainer (`ci_pipeline_variables_minimum_override_role = maintainer`); hook test `DUO_*` bị từ chối trong CI (review R2).

## Phương án đã loại
Giữ chỉ `web`: mọi lần chạy tay (bootstrap, debug, runbook Phase 4) phải bấm UI.
