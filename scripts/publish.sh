#!/usr/bin/env bash
# publish.sh PLAN — index, sign and upload in the fixed safe order (ARCHITECTURE §2 D1-D8, §8).
#
# Env:
#   RCLONE_REMOTE        rclone destination, e.g. "r2:duo-apt" (CI) or a local directory (tests)
#   KEYRING              published public key (armored), default keys/duo-apt.asc
#   APT_SIGNING_KEY_B64  base64 (one line) of the binary secret signing subkey, or a path to a
#                        file holding it (GitLab "File" variable). Unset right after import.
#   OUT_DIR              work dir from `updater.py build` (default out)
#   DUO_TEST_STOP_AFTER  tests only: abort after the named step (D1..D7) to simulate a crash
# Exit: 0 ok, 3 published but some tool failed (ADR-002), other = failure (nothing more published).
set -euo pipefail
cd "$(dirname "$0")/.."

PLAN=${1:?usage: publish.sh out/plan.json}
OUT=${OUT_DIR:-out}
REMOTE=${RCLONE_REMOTE:?RCLONE_REMOTE is not set}
KEYRING=${KEYRING:-keys/duo-apt.asc}
UPD=(python3 scripts/updater.py)
SUITE=$(jq -r .config.repo.suite "$PLAN")
COMP=$(jq -r .config.repo.component "$PLAN")
MODE=$(jq -r .mode "$PLAN")
IMMUTABLE="Cache-Control: public, max-age=31536000, immutable"
SHORT="Cache-Control: public, max-age=60"
NOCACHE="Cache-Control: no-cache"
GH=""
TMP=$(mktemp -d)

cleanup() {
  if [ -n "$GH" ]; then gpgconf --homedir "$GH" --kill all >/dev/null 2>&1 || true; rm -rf "$GH"; fi
  rm -rf "$TMP"
}
trap cleanup EXIT
trap 'echo "publish.sh: failed at line $LINENO (exit $?)" >&2' ERR

step() { echo "== $*" >&2; }
if [ -n "${DUO_TEST_STOP_AFTER:-}" ] && [ "${GITLAB_CI:-}" = "true" ]; then
  echo "DUO_TEST_STOP_AFTER is a test-only hook and is refused in CI" >&2
  exit 1
fi
stop_after() {
  if [ "${DUO_TEST_STOP_AFTER:-}" = "$1" ]; then echo "TEST: simulated crash after $1" >&2; exit 99; fi
}

put() { # put LOCAL_FILE KEY CACHE_HEADER — single PUT, no HEAD (existence already checked)
  rclone copyto -v --no-check-dest --s3-no-check-bucket --header-upload "$3" "$1" "$REMOTE/$2"
}

delete_key() { # DeleteObject one key; a key that is already gone is fine (crash after D7)
  local rc=0 lrc=0 out
  rclone deletefile "$REMOTE/$1" 2>"$TMP/del.err" || rc=$?
  if [ "$rc" -ne 0 ]; then
    out=$(rclone lsf "$REMOTE/$1" 2>/dev/null) || lrc=$?
    # gone only if the listing itself worked (0, or 3 = dir not found) and shows nothing (review R4)
    if { [ "$lrc" -eq 0 ] || [ "$lrc" -eq 3 ]; } && [ -z "$out" ]; then
      echo "already gone: $1" >&2
    else
      cat "$TMP/del.err" >&2
      return 1
    fi
  fi
  echo "deleted $1" >&2
}

list_prefix() { # remote keys under a prefix, one per line, prefixed
  local rc=0
  rclone lsf -R --files-only "$REMOTE/$1" >"$TMP/lsf" 2>"$TMP/lsf.err" || rc=$?
  if [ "$rc" -eq 3 ]; then return 0; fi # directory not found = empty
  if [ "$rc" -ne 0 ]; then cat "$TMP/lsf.err" >&2; return "$rc"; fi
  sed "/^\$/d; s|^|$1/|" "$TMP/lsf"
}

remote_has() { # remote_has DIR NAME — exact file present? (rc 3 = dir not found = absent)
  local rc=0
  rclone lsf --files-only "$REMOTE/$1" >"$TMP/has" 2>"$TMP/has.err" || rc=$?
  if [ "$rc" -eq 3 ]; then return 1; fi
  if [ "$rc" -ne 0 ]; then cat "$TMP/has.err" >&2; echo "cannot list $1" >&2; exit 1; fi
  grep -qxF "$2" "$TMP/has"
}

check_live_index() { # the bucket must still hold exactly the InRelease the plan was made from (R3, R5)
  local expect live
  expect=$(jq -r '.state.inrelease_sha256 // empty' "$PLAN")
  if [ -z "$expect" ]; then
    if remote_has "dists/$SUITE" InRelease || remote_has state retirements.json; then
      echo "BOOTSTRAP plan but the bucket already holds a repository: refusing to overwrite" >&2
      exit 1
    fi
    return 0
  fi
  rclone cat "$REMOTE/dists/$SUITE/InRelease" >"$TMP/live-InRelease"
  live=$(sha256sum <"$TMP/live-InRelease" | cut -d' ' -f1)
  if [ "$live" != "$expect" ]; then
    echo "live InRelease in the bucket differs from the one the plan read (stale public view?): aborting" >&2
    exit 1
  fi
}

import_key() { # decode + import the signing subkey, then drop it from the environment
  if [ -z "${APT_SIGNING_KEY_B64:-}" ]; then echo "APT_SIGNING_KEY_B64 is not set" >&2; exit 1; fi
  GH=$(mktemp -d)
  chmod 700 "$GH"
  if [ -f "$APT_SIGNING_KEY_B64" ]; then # GitLab File variable: remove the runner copy too (R6)
    base64 -d <"$APT_SIGNING_KEY_B64" >"$GH/key.gpg"
    rm -f "$APT_SIGNING_KEY_B64"
  else
    printf '%s' "$APT_SIGNING_KEY_B64" | base64 -d >"$GH/key.gpg"
  fi
  unset APT_SIGNING_KEY_B64
  gpg --homedir "$GH" --batch --quiet --import "$GH/key.gpg" 2>/dev/null
  rm -f "$GH/key.gpg"
  # model A (ADR-004): the primary secret must be absent (gpg marks it "#"); refuse otherwise (R7)
  if gpg --homedir "$GH" --batch --with-colons --list-secret-keys |
    awk -F: '$1 == "sec" && $15 != "#" {bad=1} END {exit !bad}'; then
    echo "signing key contains the PRIMARY secret key; export only subkeys (gpg --export-secret-subkeys)" >&2
    exit 1
  fi
}

sign_release() { # InRelease + Release.gpg, then self-verify against the PUBLISHED key with sqv and gpgv
  local d=$1
  gpg --homedir "$GH" --batch --yes --pinentry-mode loopback --digest-algo SHA512 \
    --clearsign -o "$d/InRelease" "$d/Release"
  gpg --homedir "$GH" --batch --yes --pinentry-mode loopback --digest-algo SHA512 \
    --armor --detach-sign -o "$d/Release.gpg" "$d/Release"
  gpgconf --homedir "$GH" --kill all >/dev/null 2>&1 || true
  rm -rf "$GH"
  GH=""
  sqv --keyring "$KEYRING" --cleartext --output "$TMP/Release.check" "$d/InRelease" >/dev/null
  # the cleartext framework drops the final newline: compare modulo trailing newlines
  [ "$(cat "$TMP/Release.check")" = "$(cat "$d/Release")" ] || { echo "InRelease content != Release" >&2; return 1; }
  sqv --keyring "$KEYRING" --signature-file "$d/Release.gpg" "$d/Release" >/dev/null
  mkdir -m 700 "$TMP/gpgv"
  gpg --homedir "$TMP/gpgv" --batch --quiet --dearmor <"$KEYRING" >"$TMP/keyring.gpg"
  gpgv --keyring "$TMP/keyring.gpg" "$d/InRelease" 2>/dev/null
  gpgv --keyring "$TMP/keyring.gpg" "$d/Release.gpg" "$d/Release" 2>/dev/null
  echo "signatures verified with sqv and gpgv against $KEYRING" >&2
}

delete_due() { # D7 + D8
  local state=$1
  while read -r key; do
    [ -n "$key" ] && delete_key "$key"
  done <"$state/due.txt"
  stop_after D7
  step "D8 state/retirements.json (after deletions)"
  put "$state/retirements-post.json" state/retirements.json "$NOCACHE"
}

errors=$(jq '[.tools[] | select(.status != "ok")] | length' "$PLAN")
STATE="$OUT/state"

check_live_index
if [ "$MODE" = "publish" ]; then
  import_key
  step "list remote prefixes (orphan detection, I1)"
  { list_prefix "pool/$COMP"; list_prefix "dists/$SUITE/$COMP"; } >"$OUT/listing.txt"
  rm -rf "$OUT/existing"
  mkdir -p "$OUT/existing"
  jq -r '.tools[] | select(.status == "ok") | .debs[].filename' "$OUT/build.json" | while read -r key; do
    if grep -qxF "$key" "$OUT/listing.txt"; then
      rclone copyto "$REMOTE/$key" "$OUT/existing/$key"
    fi
  done
  step "index"
  "${UPD[@]}" index --plan "$PLAN" --build "$OUT/build.json" --pool "$OUT" --existing "$OUT/existing" --out "$OUT/repo"
  errors=$(jq '.errors | length' "$OUT/repo/index.json")
  if [ "$(jq -r .changed "$OUT/repo/index.json")" = "true" ]; then
    DISTS="$OUT/repo/dists/$SUITE"
    step "sign"
    sign_release "$DISTS"
    "${UPD[@]}" reconcile --plan "$PLAN" --repo "$OUT/repo" --listing "$OUT/listing.txt" --out "$STATE"
    step "D1 pool (new objects only)"
    put "$KEYRING" duo-apt.asc "$NOCACHE"
    jq -r '.uploads[]' "$OUT/repo/index.json" | while read -r key; do
      put "$OUT/$key" "$key" "$IMMUTABLE"
    done
    stop_after D1
    step "D2 state/retirements.json (before index)"
    put "$STATE/retirements-pre.json" state/retirements.json "$NOCACHE"
    stop_after D2
    step "D3 by-hash"
    for f in "$DISTS/$COMP"/binary-*/by-hash/SHA256/*; do
      key=${f#"$OUT/repo/"}
      grep -qxF "$key" "$OUT/listing.txt" || put "$f" "$key" "$IMMUTABLE"
    done
    stop_after D3
    step "D4 Packages"
    for f in "$DISTS/$COMP"/binary-*/Packages*; do
      put "$f" "${f#"$OUT/repo/"}" "$SHORT"
    done
    stop_after D4
    step "D5 Release, Release.gpg"
    put "$DISTS/Release" "dists/$SUITE/Release" "$SHORT"
    put "$DISTS/Release.gpg" "dists/$SUITE/Release.gpg" "$SHORT"
    stop_after D5
    step "D6 InRelease (last)"
    put "$DISTS/InRelease" "dists/$SUITE/InRelease" "$SHORT"
    stop_after D6
    step "D7 delete retired objects past grace"
    delete_due "$STATE"
  else
    step "index unchanged (all changes failed): no re-sign, deletions only"
    MODE=delete-only
  fi
fi

if [ "$MODE" = "delete-only" ]; then
  unset APT_SIGNING_KEY_B64
  "${UPD[@]}" reconcile --plan "$PLAN" --out "$STATE"
  if [ -s "$STATE/due.txt" ]; then
    step "D7 delete retired objects past grace (no index change)"
    delete_due "$STATE"
  else
    echo "nothing to delete" >&2
  fi
fi

if [ "$errors" -gt 0 ]; then
  echo "published, but $errors tool(s) failed — see log (exit 3)" >&2
  exit 3
fi
echo "publish complete" >&2
