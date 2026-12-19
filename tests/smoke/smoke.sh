#!/usr/bin/env bash
# Local-only smoke test (PROJECT_BRIEF §9 Phase 2): REAL upstream releases -> plan/build (real
# SHA-256 + slsa-verifier) -> publish.sh to a local directory (rclone) signed with a throwaway
# model-A key -> serve over HTTP on 127.0.0.1 -> apt in Podman/Docker containers.
# Usage: tests/smoke/smoke.sh [image ...]   (default: debian:trixie ubuntu:rolling)
#   CONTAINER=podman|docker (default: podman if installed, else docker).
#   SMOKE_WAKEMEOPS_DIR=dir with pipx_*~ops2deb_all.deb + python3.11-build-standalone_*.deb: also test the
#     upgrade from the WakeMeOps pipx to ours + pipx reinstall-all + autoremove (README, ADR-007).
#   SMOKE_ARM64=1 also runs debian:trixie as linux/arm64 under qemu-user-static.
#   SMOKE_REUSE=1 keep work/smoke/remote from a previous run (skip download/build).
set -euo pipefail
cd "$(dirname "$0")/../.."
ROOT=$PWD
W=$ROOT/work/smoke
PORT=${SMOKE_PORT:-18080}
export PATH="$ROOT/work/toolchain/bin:$PATH"
CONTAINER=${CONTAINER:-$(command -v podman >/dev/null 2>&1 && echo podman || echo docker)}
IMAGES=("$@")
[ ${#IMAGES[@]} -gt 0 ] || IMAGES=(docker.io/library/debian:trixie docker.io/library/ubuntu:rolling)

if [ "${SMOKE_REUSE:-0}" != "1" ]; then
  rm -rf "$W"
  mkdir -p "$W/remote"
  python3 -I - "$W" <<'EOF'
import sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd() / "tests"))
from helpers import make_test_key
w = Path(sys.argv[1])
pub, b64, fpr = make_test_key(w / "gnupg")
(w / "key.b64").write_text(b64)
(w / "key.b64").chmod(0o600)
(w / "fpr").write_text(fpr + "\n")
EOF
  gpgconf --homedir "$W/gnupg" --kill all
  printf '' >"$W/rclone.conf"
  export KEYRING=$W/duo-apt-test.asc RCLONE_CONFIG=$W/rclone.conf RCLONE_REMOTE=$W/remote OUT_DIR=$W/out
  BOOTSTRAP=1 python3 scripts/updater.py plan --state-url "file://$W/remote" --json "$W/out/plan.json"
  python3 scripts/updater.py build --plan "$W/out/plan.json" --out "$W/out"
  APT_SIGNING_KEY_B64=$(cat "$W/key.b64") scripts/publish.sh "$W/out/plan.json"
  # second run right away must be a no-op (early exit, no writes)
  python3 scripts/updater.py plan --state-url "file://$W/remote" --json "$W/out2/plan.json"
  [ ! -e "$W/out2/plan.json" ] || { echo "second run was not a no-op" >&2; exit 1; }
fi

python3 -m http.server --bind 127.0.0.1 --directory "$W/remote" "$PORT" 2>"$W/http.log" &
HTTP_PID=$!
trap 'kill $HTTP_PID 2>/dev/null || true' EXIT
sleep 1

run_client() { # image [platform]
  local img=$1 plat=${2:-linux/amd64}
  echo "=== $img ($plat)"
  : >"$W/http.log"
  "$CONTAINER" run --rm --network=host --platform "$plat" -v "$W/duo-apt-test.asc:/key.asc:ro,Z" "$img" bash -ec "
    export DEBIAN_FRONTEND=noninteractive
    install -d -m 0755 /etc/apt/keyrings && cp /key.asc /etc/apt/keyrings/duo-apt.asc
    cat >/etc/apt/sources.list.d/duo-apt.sources <<EOT
Types: deb
URIs: http://127.0.0.1:$PORT
Suites: stable
Components: main
Architectures: amd64 arm64
Signed-By: /etc/apt/keyrings/duo-apt.asc
EOT
    apt-get update -q 2>&1 | tail -4
    echo \"apt \$(dpkg-query -W -f='\${Version}' apt); sqv: \$(dpkg-query -W -f='\${Version}' sqv 2>/dev/null || echo none); gpgv: \$(dpkg-query -W -f='\${Version}' gpgv 2>/dev/null || echo none)\"
    apt-get install -y -q --no-install-recommends glab gitleaks osv-scanner rclone pipx >/dev/null
    glab --version | head -1; gitleaks version; osv-scanner --version | head -1; rclone version | head -1
    echo \"pipx \$(pipx --version) (deb \$(dpkg-query -W -f='\${Version} \${Architecture}' pipx)); launcher: \$(tail -1 /usr/bin/pipx)\"
    pipx install -q pycowsay >/dev/null && /root/.local/bin/pycowsay 'duo-apt pipx OK' | tail -4
    echo \"pycowsay venv python: \$(readlink -f /root/.local/share/pipx/venvs/pycowsay/bin/python)\"
    case \$(readlink -f /root/.local/share/pipx/venvs/pycowsay/bin/python) in /usr/bin/python3*) ;; *) echo 'venv not on Debian python' >&2; exit 1;; esac
    apt-cache policy glab | sed -n '1,8p'
    prev=\$(apt-cache madison glab | awk 'NR==2{print \$3}')
    apt-get install -y -q --allow-downgrades glab=\$prev >/dev/null && echo \"rollback OK: glab \$(dpkg-query -W -f='\${Version}' glab)\"
  "
  grep -ao 'GET /dists/[^ ]*' "$W/http.log" | sort -u | sed 's/^/  http: /'
  if grep -aq 'by-hash/SHA256/' "$W/http.log"; then echo "  by-hash/SHA256: requested OK"; else
    echo "  by-hash/SHA256: NOT requested" >&2; return 1; fi
}

run_wakemeops_upgrade() { # WakeMeOps pipx (bundled Python 3.11) -> duo-apt pipx (Debian python3)
  echo "=== WakeMeOps pipx -> duo-apt pipx (debian:trixie)"
  "$CONTAINER" run --rm --network=host -v "$W/duo-apt-test.asc:/key.asc:ro,Z" \
    -v "$SMOKE_WAKEMEOPS_DIR:/wmo:ro,Z" docker.io/library/debian:trixie bash -ec "
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq && apt-get install -y -qq /wmo/*.deb >/dev/null
    apt-mark auto python3.11-build-standalone >/dev/null  # as on a real machine: pulled in by pipx
    echo \"before: pipx \$(dpkg-query -W -f='\${Version}' pipx), \$(pipx --version)\"
    pipx install -q pycowsay >/dev/null
    echo \"before: venv python \$(readlink -f /root/.local/share/pipx/venvs/pycowsay/bin/python)\"
    install -d -m 0755 /etc/apt/keyrings && cp /key.asc /etc/apt/keyrings/duo-apt.asc
    printf 'Types: deb\nURIs: http://127.0.0.1:$PORT\nSuites: stable\nComponents: main\nSigned-By: /etc/apt/keyrings/duo-apt.asc\n' \
      >/etc/apt/sources.list.d/duo-apt.sources
    apt-get update -qq && apt-get install -y -q pipx >/dev/null  # README: new Depends python3, python3-venv
    v=\$(dpkg-query -W -f='\${Version}' pipx); echo \"after upgrade: pipx \$v, \$(pipx --version)\"
    case \$v in *ops2deb*) echo 'pipx was NOT upgraded' >&2; exit 1;; esac
    pipx reinstall-all >/dev/null
    apt-get autoremove -y -q --purge >/dev/null
    ! dpkg -s python3.11-build-standalone >/dev/null 2>&1 || { echo 'bundled python still installed' >&2; exit 1; }
    echo \"after reinstall-all + autoremove: venv python \$(readlink -f /root/.local/share/pipx/venvs/pycowsay/bin/python)\"
    /root/.local/bin/pycowsay 'migrated' | tail -3
  "
}

for img in "${IMAGES[@]}"; do run_client "$img"; done
if [ -n "${SMOKE_WAKEMEOPS_DIR:-}" ]; then run_wakemeops_upgrade; fi
if [ "${SMOKE_ARM64:-0}" = "1" ]; then run_client docker.io/library/debian:trixie linux/arm64; fi
echo "smoke test passed"
