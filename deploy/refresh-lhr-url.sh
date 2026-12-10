#!/usr/bin/env bash
set -euo pipefail
systemctl --user restart kazna-lhr.service
sleep 22
journalctl --user -u kazna-lhr.service -n 40 --no-pager | grep -E 'lhr\.life|tunneled|no tunnel|denied|connection id' || true
URL=$(journalctl --user -u kazna-lhr.service -n 40 --no-pager | grep -Eo 'https://[a-z0-9]+\.(app\.)?lhr\.life' | tail -1 || true)
echo "URL=${URL:-none}"
if [[ -n "${URL:-}" ]]; then
  printf '%s\n' "$URL" > "$HOME/.config/kaznacheystvo-lite/public_api_url"
  curl -sS -m 25 "$URL/health" || true
  echo
fi
systemctl --user is-active kazna-lhr.service
