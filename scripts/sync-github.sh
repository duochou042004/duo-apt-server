#!/usr/bin/env bash
# Publish the current main tree to the PUBLIC GitHub mirror as ONE new snapshot commit (ADR-006):
# no GitLab history, author = GitHub noreply address. Never `git push github main` (would publish history).
# Usage: scripts/sync-github.sh   (REMOTE=github by default; installs a pre-push guard hook)
set -euo pipefail
cd "$(dirname "$0")/.."
REMOTE=${REMOTE:-github}
NAME=duochou042004
EMAIL=135544218+duochou042004@users.noreply.github.com
URL=https://github.com/duochou042004/duo-apt-server.git

git remote get-url "$REMOTE" >/dev/null 2>&1 || git remote add "$REMOTE" "$URL"
# guard: refuse any push to this remote whose commits are not authored with the noreply address
hook=.git/hooks/pre-push
if ! grep -q 'duo-apt sync guard' "$hook" 2>/dev/null; then
  cat >"$hook" <<HOOK
#!/usr/bin/env bash
# duo-apt sync guard (scripts/sync-github.sh): only noreply-authored snapshot commits go to $URL
[ "\$2" = "$URL" ] || exit 0
while read -r _lref lsha _rref rsha; do
  [ "\$lsha" = 0000000000000000000000000000000000000000 ] && continue
  range=\$lsha; [ "\$rsha" != 0000000000000000000000000000000000000000 ] && range="\$rsha..\$lsha"
  if git log --format='%ae %ce' "\$range" | grep -qv '^$EMAIL $EMAIL\$'; then
    echo "pre-push: refusing to publish non-snapshot commits to GitHub; use scripts/sync-github.sh" >&2; exit 1
  fi
done
HOOK
  chmod +x "$hook"
fi

[ -z "$(git status --porcelain)" ] || { echo "working tree not clean; commit first" >&2; exit 1; }
tree=$(git rev-parse 'main^{tree}')
src=$(git rev-parse --short main)
parent=()
if git ls-remote --exit-code "$REMOTE" refs/heads/main >/dev/null 2>&1; then
  git fetch -q "$REMOTE" main
  ptree=$(git rev-parse 'FETCH_HEAD^{tree}')
  [ "$ptree" != "$tree" ] || { echo "GitHub mirror already matches main ($src)"; exit 0; }
  parent=(-p FETCH_HEAD)
fi
msg="snapshot of main $src

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
commit=$(GIT_AUTHOR_NAME=$NAME GIT_AUTHOR_EMAIL=$EMAIL GIT_COMMITTER_NAME=$NAME GIT_COMMITTER_EMAIL=$EMAIL \
  git commit-tree "$tree" "${parent[@]}" -m "$msg")
git push "$REMOTE" "$commit:refs/heads/main"
echo "GitHub mirror updated to snapshot of $src ($commit)"
