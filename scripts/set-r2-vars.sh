#!/usr/bin/env bash
# Prompts for the R2 S3 credentials (no echo) and stores them as Protected+Masked+Hidden
# GitLab CI variables (creates or overwrites). Values are never printed.
# Usage: scripts/set-r2-vars.sh [KEY ...]   (default: both keys). Press Enter on a prompt to skip it.
# R2 token values: Access Key ID = 32 chars, Secret Access Key = 64 chars.
set -uo pipefail
REPO=duochou042004/duo-apt-server
PID=89913922
declare -A WANT=([RCLONE_CONFIG_R2_ACCESS_KEY_ID]=32 [RCLONE_CONFIG_R2_SECRET_ACCESS_KEY]=64)
KEYS=("$@"); [ ${#KEYS[@]} -gt 0 ] || KEYS=(RCLONE_CONFIG_R2_ACCESS_KEY_ID RCLONE_CONFIG_R2_SECRET_ACCESS_KEY)
existing=$(glab api "projects/$PID/variables" | jq -r '.[].key')
for KEY in "${KEYS[@]}"; do
  want=${WANT[$KEY]:-0}
  read -rs -p "Paste $KEY (expect $want chars), Enter to skip: " V; echo
  if [ -z "$V" ]; then echo "  skipped"; continue; fi
  if [ "$want" -gt 0 ] && [ "${#V}" -ne "$want" ]; then
    echo "  got ${#V} chars, expected $want - NOT saved (check the copied value)"; unset V; continue
  fi
  if grep -qx "$KEY" <<<"$existing"; then
    printf %s "$V" | glab variable update "$KEY" --protected --masked -R "$REPO" >/dev/null && ok=1 || ok=0
  else
    printf %s "$V" | glab variable set "$KEY" --protected --masked --hidden -R "$REPO" >/dev/null && ok=1 || ok=0
  fi
  if [ "$ok" = 1 ]; then echo "  $KEY saved (length ${#V})"; else echo "  $KEY FAILED (see error above)"; fi
  unset V
done
echo "Variables now on the project:"
glab api "projects/$PID/variables" | jq -r '.[]|"\(.key) protected=\(.protected) masked=\(.masked) hidden=\(.hidden)"'
