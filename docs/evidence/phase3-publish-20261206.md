# Phase 3 — P3-4, P3-5: publish đầu, client, no-op, schedule (2026-12-05/06)

## P3-4 BOOTSTRAP=1 (sau review GO, `docs/evidence/review-phase3-20261206.md`, commit `bbd7117`)
- `glab ci run -b main --variables BOOTSTRAP:1` → pipeline 3158208442, job 18680812586 **success, 137 s** (shared runner).
- Log: `index: changed=True uploads=18 errors=[]` · `signatures verified with sqv and gpgv against keys/duo-apt.asc` · thứ tự `== D1` (18 `.deb` + `duo-apt.asc`, đều "Copied (new)") → `D2 retirements.json` → `D3 by-hash` (6) → `D4 Packages*` (2 arch × 3) → `D5 Release, Release.gpg` → `D6 InRelease (last)` → `D7` (không có gì) → `D8`. Không có secret trong log (grep PGP PRIVATE/secret = 0).

## Kiểm từ URL công khai `https://pub-5a5f631b04af4b0686866d0ba0481674.r2.dev`
- `InRelease` → `sqv --keyring keys/duo-apt.asc` OK (fpr primary 51EEBF67…C837); `Release`: Origin duo-apt, Suite stable, Architectures amd64 arm64, Components main, `Acquire-By-Hash: yes`, Date 2026-12-05 17:19:04 UTC.
- Cache-Control (curl -sI, đều 200): `InRelease`, `Packages.xz` = `public, max-age=60`; `pool/…/glab_1.135.0_amd64.deb`, `by-hash/SHA256/…` = `public, max-age=31536000, immutable`; `state/retirements.json`, `duo-apt.asc` = `no-cache` → đúng ARCHITECTURE §3.2.
- `state/retirements.json` = `{"format":1,"entries":[]}`; `duo-apt.asc` công khai trùng byte với `keys/duo-apt.asc`.

## Client thật (`tests/smoke/client-remote.sh`, log `phase3-client-remote-20261206.log`)
debian:trixie (amd64), ubuntu:24.04 (amd64), debian:trixie (arm64/qemu): tải khóa từ R2, so fingerprint OK, deb822 `Signed-By`, `apt update` lấy InRelease + Packages từ r2.dev, cài `glab 1.135.0`, `gitleaks 8.30.1`, `osv-scanner 2.7.1`, rollback `glab=1.134.0` OK. → tiêu chí brief §15 (cài trên Debian 13 + Ubuntu 24.04, arm64 qua qemu, rollback) đạt.

## No-op
- `glab ci run -b main` (không biến) → pipeline 3158222228, job 18680894920 **success, 21 s**: `mode: noop … bootstrap=False`, `no changes`, thoát trước khi cài toolchain; không upload (InRelease `Date` vẫn 17:19:04).

## P3-5 Schedule
- `glab schedule create --cron "17 3 */3 * *" --cronTimeZone UTC --ref main --description "duo-apt update"` → id 4605723, active, owner `duochou042004`, `next_run_at 2026-12-07T04:00:00Z` (GitLab.com làm tròn theo chu kỳ worker schedule — giờ chạy thực tế có thể lệch tới ~1 h so với 03:17; chấp nhận).

## CI minutes đã dùng trong Phase 3 (ước lượng, job duration)
DRY_RUN 16 s + BOOTSTRAP 137 s + no-op 21 s ≈ 3 phút (hạn mức 400 phút/tháng).
