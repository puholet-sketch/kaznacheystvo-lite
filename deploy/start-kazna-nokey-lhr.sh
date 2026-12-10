#!/usr/bin/env bash
set -euo pipefail
mkdir -p "$HOME/.config/kaznacheystvo-lite" "$HOME/.config/systemd/user"
UNIT="$HOME/.config/systemd/user/kazna-lhr.service"
URLF="$HOME/.config/kaznacheystvo-lite/public_api_url"

cat > "$UNIT" <<'EOF'
[Unit]
Description=Kazna Lite localhost.run tunnel to :3010 (nokey)
After=network-online.target
Wants=network-online.target

[Service]
ExecStart=/usr/bin/ssh -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -o ExitOnForwardFailure=yes -R 80:127.0.0.1:3010 nokey@localhost.run
Restart=on-failure
RestartSec=15

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user restart kazna-lhr.service
sleep 18
URL=$(journalctl --user -u kazna-lhr.service -n 100 --no-pager | grep -Eo 'https://[a-zA-Z0-9.-]+\.(lhr\.life|app\.lhr\.life)' | tail -1 || true)
echo "URL=${URL:-none}"
if [[ -n "${URL:-}" ]]; then
  printf '%s\n' "$URL" > "$URLF"
  curl -sS -m 25 "$URL/health" || true
  echo
fi
systemctl --user is-active kazna-lhr.service
systemctl --user restart samostroy-tunnel.service || true
