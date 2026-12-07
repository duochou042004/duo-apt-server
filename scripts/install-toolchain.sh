#!/usr/bin/env bash
# Install the pinned toolchain (ci/toolchain.lock) and verify SHA-256 before use.
# Usage: scripts/install-toolchain.sh [DEST_DIR]   (default: work/toolchain/bin)
#   SKIP_APT=1   do not apt-get install system packages (local runs; never sudo here)
#   DL_CACHE=dir reuse already downloaded files (still re-verified)
set -euo pipefail
cd "$(dirname "$0")/.."
DEST="${1:-work/toolchain/bin}"
CACHE="${DL_CACHE:-$(mktemp -d)}"
mkdir -p "$DEST" "$CACHE"

if [ "${SKIP_APT:-0}" != "1" ]; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  apt-get install -y -qq --no-install-recommends \
    apt-utils gnupg gpgv sqv xz-utils curl ca-certificates unzip dpkg-dev jq >/dev/null
fi

while read -r name version sha url; do
  case "$name" in ''|'#'*) continue ;; esac
  file="$CACHE/$(basename "$url")"
  [ -s "$file" ] || curl -fsSL --retry 3 -o "$file" "$url"
  echo "$sha  $file" | sha256sum -c --quiet - || { echo "checksum mismatch: $name" >&2; exit 1; }
  case "$file" in
    *.tar.gz) tar -xzf "$file" -C "$DEST" "$name" ;;
    *.zip)    unzip -q -o -j "$file" "*/$name" -d "$DEST" ;;
    *)        install -m 0755 "$file" "$DEST/$name" ;;
  esac
  chmod 0755 "$DEST/$name"
  echo "installed $name $version"
done < ci/toolchain.lock
