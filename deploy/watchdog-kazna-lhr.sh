#!/usr/bin/env bash
# Keep kazna LHR (:3010) alive; rewrite public_api_url; optionally patch Pages api-config.json.
# Does NOT touch samostroy/titan units or ports.
set -euo pipefail

STATE_DIR="${KAZNA_STATE_DIR:-$HOME/.config/kaznacheystvo-lite}"
URL_FILE="$STATE_DIR/public_api_url"
LOG_FILE="${KAZNA_WATCHDOG_LOG:-$HOME/kazna-lhr-watchdog.log}"
REPO="${KAZNA_GITHUB_REPO:-puholet-sketch/kaznacheystvo-lite}"
CFG_PATH="docs/api-config.json"
LOCAL_HEALTH="http://127.0.0.1:3010/health"
THRASH_FILE="$STATE_DIR/lhr_last_restart"
MIN_RESTART_SEC="${KAZNA_LHR_MIN_RESTART_SEC:-180}"

mkdir -p "$STATE_DIR"
log() { printf '%s %s\n' "$(date -Is)" "$*" | tee -a "$LOG_FILE"; }

load_token() {
  TOKEN=""
  for f in "$STATE_DIR/github.env" "$HOME/.config/samostroy/github.env"; do
    if [[ -f "$f" ]]; then
      # shellcheck disable=SC1090
      set -a
      # shellcheck disable=SC1091
      source "$f"
      set +a
      TOKEN="${GITHUB_TOKEN:-${GH_TOKEN:-}}"
      [[ -n "$TOKEN" ]] && return 0
    fi
  done
  return 1
}

scrape_url() {
  journalctl --user -u kazna-lhr.service -n 80 --no-pager 2>/dev/null \
    | grep -Eo 'https://[a-zA-Z0-9.-]+\.(app\.)?lhr\.life' \
    | grep -v admin \
    | tail -1 || true
}

read_saved_url() {
  [[ -f "$URL_FILE" ]] || { echo ""; return; }
  tr -d '[:space:]' <"$URL_FILE"
}

publish_api_config() {
  local url="$1"
  load_token || {
    log "WARN no GITHUB_TOKEN — Pages not updated; ASUS: pwsh deploy/build-pages.ps1 (LAN http://192.168.1.39:3011 is reliable)"
    return 2
  }

  local api="https://api.github.com/repos/${REPO}/contents/${CFG_PATH}"
  local meta
  meta="$(curl -sfS --max-time 30 \
    -H "Authorization: Bearer ${TOKEN}" \
    -H "Accept: application/vnd.github+json" \
    -H "X-GitHub-Api-Version: 2022-11-28" \
    "$api")" || {
    log "WARN cannot read $CFG_PATH from GitHub"
    return 1
  }

  KAZNA_PUBLISH_URL="$url" KAZNA_PUBLISH_META="$meta" python3 - <<'PY' >/tmp/kazna-api-config-put.json
import base64, json, os
url = os.environ["KAZNA_PUBLISH_URL"].rstrip("/")
meta = json.loads(os.environ["KAZNA_PUBLISH_META"])
cfg = {
  "apiBase": "https://api-kazna.vzapare.ru",
  "preferredApiBase": "https://api-kazna.vzapare.ru",
  "fallbackApiBase": url,
  "note": "Primary CF; LHR optional fallback only. LAN: http://192.168.1.39:3011",
}
raw = (json.dumps(cfg, ensure_ascii=False, indent=2) + "\n").encode()
print(json.dumps({
  "message": "chore: refresh LHR fallbackApiBase (CF remains primary)",
  "content": base64.b64encode(raw).decode(),
  "sha": meta["sha"],
  "branch": "main",
}))
PY

  curl -sfS --max-time 30 \
    -X PUT \
    -H "Authorization: Bearer ${TOKEN}" \
    -H "Accept: application/vnd.github+json" \
    -H "X-GitHub-Api-Version: 2022-11-28" \
    -H "Content-Type: application/json" \
    "$api" \
    --data-binary @/tmp/kazna-api-config-put.json >/dev/null
  rm -f /tmp/kazna-api-config-put.json
  log "published $CFG_PATH → $url"
}

health_ok() {
  local target="$1"
  curl -sfS --max-time 12 "$target" >/dev/null 2>&1
}

maybe_restart_lhr() {
  local now last
  now="$(date +%s)"
  if [[ -f "$THRASH_FILE" ]]; then
    last="$(tr -d '[:space:]' <"$THRASH_FILE" || echo 0)"
    if (( now - last < MIN_RESTART_SEC )); then
      log "skip restart (anti-thrash ${MIN_RESTART_SEC}s)"
      return 1
    fi
  fi
  echo "$now" >"$THRASH_FILE"
  log "restarting kazna-lhr.service"
  systemctl --user restart kazna-lhr.service
  sleep 22
}

main() {
  if ! health_ok "$LOCAL_HEALTH"; then
    log "ERROR local :3010 unhealthy — not touching tunnels (fix docker)"
    exit 1
  fi

  local url new_url
  url="$(read_saved_url)"
  if [[ -n "$url" ]] && health_ok "${url}/health"; then
    # also pick up silent hostname rotate from journal
    new_url="$(scrape_url)"
    if [[ -n "$new_url" && "$new_url" != "$url" ]]; then
      log "LHR hostname rotated: $url → $new_url"
      printf '%s\n' "$new_url" >"$URL_FILE"
      publish_api_config "$new_url" || true
    else
      log "ok $url"
    fi
    exit 0
  fi

  log "public URL down (${url:-none}); rotating LHR"
  maybe_restart_lhr || exit 0
  new_url="$(scrape_url)"
  if [[ -z "$new_url" ]]; then
    log "ERROR no LHR URL after restart"
    exit 1
  fi
  printf '%s\n' "$new_url" >"$URL_FILE"
  if health_ok "${new_url}/health"; then
    log "new URL healthy: $new_url"
    publish_api_config "$new_url" || true
  else
    log "ERROR new URL unhealthy: $new_url"
    exit 1
  fi
}

main "$@"
