#!/usr/bin/env bash
# Public HTTPS for Казначейство API via localhost.run → :3010 (when CF named tunnel is down).
set -euo pipefail
mkdir -p "$HOME/.config/kaznacheystvo-lite" "$HOME/.config/systemd/user" "$HOME/.ssh"
KEY="$HOME/.ssh/id_ed25519_kazna_lhr"
URLF="$HOME/.config/kaznacheystvo-lite/public_api_url"
UNIT="$HOME/.config/systemd/user/kazna-lhr.service"

if [[ ! -f "$KEY" ]]; then
  ssh-keygen -t ed25519 -N '' -f "$KEY" -C 'kazna-lhr'
fi

systemctl --user stop kazna-pinggy.service 2>/dev/null || true

cat > "$UNIT" <<EOF
[Unit]
Description=Kazna Lite localhost.run tunnel to :3010
After=network-online.target
Wants=network-online.target

[Service]
ExecStart=/usr/bin/ssh -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -o ExitOnForwardFailure=yes -i $KEY -R 80:127.0.0.1:3010 ssh.localhost.run
Restart=on-failure
RestartSec=15

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user enable --now kazna-lhr.service
sleep 14
systemctl --user --no-pager -l status kazna-lhr.service | head -20 || true
echo '--- urls ---'
URL=$(journalctl --user -u kazna-lhr.service -n 100 --no-pager | grep -Eo 'https://[a-zA-Z0-9.-]+\.(lhr\.life|app\.lhr\.life)' | tail -1 || true)
echo "found=${URL:-none}"
if [[ -n "${URL:-}" ]]; then
  printf '%s\n' "$URL" > "$URLF"
  echo "saved $URLF"
  curl -sS -m 20 "$URL/health" || true
  echo
fi
