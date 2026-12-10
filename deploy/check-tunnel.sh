#!/usr/bin/env bash
set -euo pipefail
echo ACTIVE=$(systemctl --user is-active samostroy-tunnel.service || true)
journalctl --user -u samostroy-tunnel.service --since "2 min ago" --no-pager \
  | grep -iE "Registered|ERR|deadline|Lost|Serve tunnel|connIndex" \
  | grep -vE "eyJ|--token" | tail -40 || true
echo ====
curl -sf http://127.0.0.1:20241/metrics 2>/dev/null | grep cloudflared_tunnel_ha_connections || echo no-metrics
echo ====
for h in api-kazna.vzapare.ru api.vzapare.ru; do
  code=$(curl -sS -m 15 -o /tmp/cfh.txt -w "%{http_code}" "https://$h/health" || true)
  echo "$h -> $code $(head -c 120 /tmp/cfh.txt | tr '\n' ' ')"
done
