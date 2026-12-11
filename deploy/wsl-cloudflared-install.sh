#!/usr/bin/env bash
# Durable cloudflared connector inside WSL (ASUS). Origins = Lenovo LAN.
set -euo pipefail
BIN=/usr/local/bin/cloudflared
ENVF=/etc/cloudflared.env
UNIT=/etc/systemd/system/cloudflared-kazna.service

if [[ ! -x "$BIN" ]]; then
  echo "missing $BIN" >&2
  exit 1
fi
if [[ ! -f "$ENVF" ]]; then
  echo "missing $ENVF (TUNNEL_TOKEN=...)" >&2
  exit 1
fi

cat > "$UNIT" <<'EOF'
[Unit]
Description=Kazna Cloudflare tunnel (WSL connector → Lenovo LAN origins)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
EnvironmentFile=/etc/cloudflared.env
ExecStart=/usr/local/bin/cloudflared tunnel --no-autoupdate --protocol http2 --edge-ip-version 4 --retries 30 run --token ${TUNNEL_TOKEN}
Restart=always
RestartSec=5
LimitNOFILE=1048576

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable --now cloudflared-kazna.service
sleep 3
systemctl is-active cloudflared-kazna.service
journalctl -u cloudflared-kazna.service -n 20 --no-pager | grep -E 'Registered|ERR |Starting|Version' || true
