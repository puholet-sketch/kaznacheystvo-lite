#!/usr/bin/env bash
set -euo pipefail
ACCOUNT=0d00d169f3cd37ff6d03bfd6e2803b05
CF=$(cat "$HOME/.config/kaznacheystvo/cf_api_token")
T=$(cat "$HOME/.config/kaznacheystvo/tunnel_id")
AUTH=(-H "Authorization: Bearer $CF" -H "Content-Type: application/json")

echo "tunnel_id=$T"
echo "=== list tunnels ==="
curl -sS "${AUTH[@]}" "https://api.cloudflare.com/client/v4/accounts/$ACCOUNT/cfd_tunnel" \
  | python3 -c 'import sys,json; r=json.load(sys.stdin);
print("success", r.get("success"), "errors", r.get("errors"));
[print(t["name"], t["id"], t.get("status"), "conns", len(t.get("connections") or [])) for t in (r.get("result") or [])]'

echo "=== put ingress ==="
BODY='{"config":{"ingress":[{"hostname":"api.vzapare.ru","service":"http://127.0.0.1:8787"},{"hostname":"api-titan.vzapare.ru","service":"http://127.0.0.1:3001"},{"hostname":"api-kazna.vzapare.ru","service":"http://127.0.0.1:3010"},{"hostname":"kazna.vzapare.ru","service":"http://127.0.0.1:3011"},{"service":"http_status:404"}],"warp-routing":{"enabled":false}}}'
curl -sS -X PUT "${AUTH[@]}" \
  "https://api.cloudflare.com/client/v4/accounts/$ACCOUNT/cfd_tunnel/$T/configurations" \
  -d "$BODY" | python3 -c 'import sys,json; r=json.load(sys.stdin); print("cfg", r.get("success"), r.get("errors")); print(r.get("result",{}).get("config",{}).get("ingress"))'

ZONE=$(curl -sS "${AUTH[@]}" "https://api.cloudflare.com/client/v4/zones?name=vzapare.ru" | python3 -c 'import sys,json; print(json.load(sys.stdin)["result"][0]["id"])')
echo "zone=$ZONE"
for name in kazna api-kazna api api-titan; do
  host="${name}.vzapare.ru"
  if [[ "$name" == "api" ]]; then host="api.vzapare.ru"; fi
  existing=$(curl -sS "${AUTH[@]}" "https://api.cloudflare.com/client/v4/zones/$ZONE/dns_records?name=$host" \
    | python3 -c 'import sys,json; r=json.load(sys.stdin); print((r.get("result") or [{}])[0].get("id",""))')
  payload=$(python3 - <<PY
import json
print(json.dumps({"type":"CNAME","name":"$name" if "$name"!="api" else "api","content":"$T.cfargotunnel.com","ttl":1,"proxied":True}))
PY
)
  if [[ -n "$existing" ]]; then
    curl -sS -X PUT "${AUTH[@]}" "https://api.cloudflare.com/client/v4/zones/$ZONE/dns_records/$existing" -d "$payload" \
      | python3 -c 'import sys,json; r=json.load(sys.stdin); print("dns upd", r.get("success"), (r.get("result") or {}).get("name"), (r.get("result") or {}).get("content"))'
  else
    curl -sS -X POST "${AUTH[@]}" "https://api.cloudflare.com/client/v4/zones/$ZONE/dns_records" -d "$payload" \
      | python3 -c 'import sys,json; r=json.load(sys.stdin); print("dns add", r.get("success"), r.get("errors"), (r.get("result") or {}).get("name"))'
  fi
done

# refresh token for connector
TOK=$(curl -sS "${AUTH[@]}" "https://api.cloudflare.com/client/v4/accounts/$ACCOUNT/cfd_tunnel/$T/token" \
  | python3 -c 'import sys,json; r=json.load(sys.stdin); print(r.get("result") or "")')
if [[ ${#TOK} -gt 40 ]]; then
  umask 077
  printf 'TUNNEL_TOKEN=%s\n' "$TOK" > "$HOME/.config/samostroy/cloudflared.env"
  printf 'TUNNEL_TOKEN=%s\n' "$TOK" > "$HOME/.config/kaznacheystvo/cloudflared.env" 2>/dev/null || true
  echo "token refreshed len=${#TOK}"
else
  echo "token refresh failed"
fi

# ensure unit uses token env
cat > "$HOME/.config/systemd/user/samostroy-tunnel.service" <<'EOF'
[Unit]
Description=Kazna/Samostroy cloudflared named tunnel (kazna-public)
After=network-online.target
Wants=network-online.target

[Service]
EnvironmentFile=%h/.config/samostroy/cloudflared.env
ExecStart=/bin/bash -lc '/usr/local/bin/cloudflared tunnel --no-autoupdate --protocol http2 --edge-ip-version 4 run --token "$TUNNEL_TOKEN"'
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
EOF

# prefer local binary if present
if [[ -x "$HOME/.local/bin/cloudflared" ]]; then
  sed -i 's|/usr/local/bin/cloudflared|/home/sa/.local/bin/cloudflared|' "$HOME/.config/systemd/user/samostroy-tunnel.service"
fi

systemctl --user daemon-reload
systemctl --user enable --now samostroy-tunnel.service
systemctl --user restart samostroy-tunnel.service
sleep 12
systemctl --user is-active samostroy-tunnel.service || true
journalctl --user -u samostroy-tunnel.service -n 25 --no-pager | grep -vE 'eyJ|--token ' | tail -25

echo "=== status after restart ==="
curl -sS "${AUTH[@]}" "https://api.cloudflare.com/client/v4/accounts/$ACCOUNT/cfd_tunnel/$T" \
  | python3 -c 'import sys,json; t=json.load(sys.stdin).get("result") or {}; print(t.get("name"), t.get("status"), "conns", len(t.get("connections") or []));
[print(c.get("id"), c.get("colo_name")) for c in (t.get("connections") or [])]'

echo "=== local health ==="
curl -sf -m 5 http://127.0.0.1:3010/health | head -c 200; echo
curl -sf -m 5 http://127.0.0.1:8787/health 2>/dev/null | head -c 120; echo || true
curl -sf -m 5 http://127.0.0.1:3001/health 2>/dev/null | head -c 120; echo || true
