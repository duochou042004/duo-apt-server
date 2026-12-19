#!/usr/bin/env bash
# Client test against the PUBLISHED repository (ARCHITECTURE §12), in throwaway Podman containers.
# Usage: tests/smoke/client-remote.sh [image ...]   (default: debian:trixie ubuntu:rolling)
#   REPO_URL (default: the r2.dev URL), EXPECT_FPR (default: primary fingerprint from README).
#   SMOKE_ARM64=1 also runs debian:trixie as linux/arm64 under qemu-user-static.
#   CONTAINER=docker to use Docker instead of Podman (GitHub Actions, ADR-006).
set -euo pipefail
REPO_URL=${REPO_URL:-https://pub-5a5f631b04af4b0686866d0ba0481674.r2.dev}
EXPECT_FPR=${EXPECT_FPR:-51EEBF678BE022FD727AD9DC5A4A644D537FC837}
IMAGES=("$@")
[ ${#IMAGES[@]} -gt 0 ] || IMAGES=(docker.io/library/debian:trixie docker.io/library/ubuntu:rolling)

read -r -d '' CLIENT <<'EOF' || true
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
. /etc/os-release; echo "OS: $PRETTY_NAME ($(dpkg --print-architecture))"
apt-get update -qq >/dev/null
apt-get install -y -qq ca-certificates curl gnupg >/dev/null
install -d -m 0755 /etc/apt/keyrings
curl -fsSL "$REPO_URL/duo-apt.asc" -o /etc/apt/keyrings/duo-apt.asc
pubs=$(gpg --show-keys --with-colons /etc/apt/keyrings/duo-apt.asc | awk -F: '$1=="pub"{n++} $1=="fpr"&&!f{f=$10} END{print n" "f}')
[ "$pubs" = "1 $EXPECT_FPR" ] || { echo "FINGERPRINT MISMATCH (count fpr): $pubs" >&2; exit 1; }
echo "fingerprint OK: $pubs"
cat >/etc/apt/sources.list.d/duo-apt.sources <<SRC
Types: deb
URIs: $REPO_URL
Suites: stable
Components: main
Architectures: amd64 arm64
Signed-By: /etc/apt/keyrings/duo-apt.asc
SRC
apt-get update 2>&1 | grep -E 'duo|r2.dev|Err|W:' || true
apt-get install -y -qq glab gitleaks osv-scanner rclone pipx >/dev/null
glab --version | sed -n 1p
gitleaks version
osv-scanner --version | sed -n 1p
rclone version | sed -n 1p
echo "pipx $(pipx --version) (deb $(dpkg-query -W -f='${Version} ${Architecture}' pipx))"
pipx install -q pycowsay >/dev/null && /root/.local/bin/pycowsay 'duo-apt pipx OK' | tail -3
py=$(readlink -f /root/.local/share/pipx/venvs/pycowsay/bin/python); echo "pipx venv python: $py"
case $py in /usr/bin/python3*) ;; *) echo "pipx venv not on Debian/Ubuntu python3" >&2; exit 1 ;; esac
apt-cache policy glab | sed -n '1,8p'
prev=$(apt-cache madison glab | awk '{print $3}' | sed -n 2p)
apt-get install -y -qq --allow-downgrades "glab=$prev" >/dev/null
echo "rollback OK: $(dpkg-query -W -f='${Version}' glab)"
EOF

run() { # run IMAGE [extra podman args]
  local img=$1; shift
  echo "===== $img $*"
  "${CONTAINER:-podman}" run --rm "$@" -e REPO_URL="$REPO_URL" -e EXPECT_FPR="$EXPECT_FPR" "$img" bash -c "$CLIENT"
}
for img in "${IMAGES[@]}"; do run "$img"; done
if [ "${SMOKE_ARM64:-0}" = "1" ]; then run docker.io/library/debian:trixie --platform linux/arm64; fi
echo "client-remote: all OK"
