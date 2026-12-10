#!/usr/bin/env bash
# Install kazna LHR watchdog as systemd --user timer (every 5 min).
# Safe: only kazna-lhr + public_api_url / optional Pages api-config; no samostroy/titan.
set -euo pipefail

ROOT="${KAZNA_ROOT:-$HOME/kaznacheystvo-lite}"
SCRIPT="$ROOT/deploy/watchdog-kazna-lhr.sh"
UNIT_DIR="$HOME/.config/systemd/user"
SERVICE="kazna-lhr-watchdog.service"
TIMER="kazna-lhr-watchdog.timer"

mkdir -p "$UNIT_DIR" "$HOME/.config/kaznacheystvo-lite"
if [[ ! -f "$SCRIPT" ]]; then
  echo "missing $SCRIPT — sync repo to Lenovo first" >&2
  exit 1
fi
chmod +x "$SCRIPT"

cat >"$UNIT_DIR/$SERVICE" <<EOF
[Unit]
Description=Kazna LHR watchdog (API :3010 + public URL / api-config)
After=network-online.target

[Service]
Type=oneshot
ExecStart=/bin/bash $SCRIPT
EOF

cat >"$UNIT_DIR/$TIMER" <<EOF
[Unit]
Description=Run Kazna LHR watchdog every 5 minutes

[Timer]
OnBootSec=2min
OnUnitActiveSec=5min
Unit=$SERVICE
Persistent=true

[Install]
WantedBy=timers.target
EOF

systemctl --user daemon-reload
systemctl --user enable --now "$TIMER"
systemctl --user start "$SERVICE" || true
echo "timer:  systemctl --user status $TIMER"
echo "log:    ~/kazna-lhr-watchdog.log"
echo "LAN UI: http://192.168.1.39:3011 (reliable when LHR/Pages lag)"
systemctl --user --no-pager -l status "$TIMER" | head -18 || true
