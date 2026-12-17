#!/usr/bin/env bash
# Disable Cloudflare zone IPv6 Compatibility via API (Dashboard toggle is UI-locked on Free).
# Needs token with Zone → Zone Settings → Edit (and Zone → Zone → Read).
# Usage on Lenovo:
#   CF_API_TOKEN='…' bash deploy/disable-zone-ipv6.sh
#   # or: install -m 600 token ~/.config/kaznacheystvo/cf_api_token_settings
set -euo pipefail

ZONE_NAME="${CF_ZONE_NAME:-vzapare.ru}"
TOKEN_FILE_SETTINGS="${CF_TOKEN_FILE_SETTINGS:-$HOME/.config/kaznacheystvo/cf_api_token_settings}"
TOKEN_FILE_FALLBACK="${CF_TOKEN_FILE:-$HOME/.config/kaznacheystvo/cf_api_token}"

if [[ -n "${CF_API_TOKEN:-}" ]]; then
  TOKEN="$CF_API_TOKEN"
elif [[ -f "$TOKEN_FILE_SETTINGS" ]]; then
  TOKEN="$(tr -d '[:space:]' <"$TOKEN_FILE_SETTINGS")"
elif [[ -f "$TOKEN_FILE_FALLBACK" ]]; then
  TOKEN="$(tr -d '[:space:]' <"$TOKEN_FILE_FALLBACK")"
else
  echo "No CF API token. Set CF_API_TOKEN or create $TOKEN_FILE_SETTINGS" >&2
  exit 1
fi

auth=(-H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json")

ZONE_JSON="$(curl -sS "${auth[@]}" "https://api.cloudflare.com/client/v4/zones?name=${ZONE_NAME}")"
ZONE_ID="$(printf '%s' "$ZONE_JSON" | python3 -c 'import json,sys; d=json.load(sys.stdin); r=d.get("result") or []; print(r[0]["id"] if d.get("success") and r else "")')"
if [[ -z "$ZONE_ID" ]]; then
  echo "Cannot resolve zone $ZONE_NAME (need Zone.Zone Read). Response:" >&2
  printf '%s' "$ZONE_JSON" | python3 -m json.tool >&2 || printf '%s\n' "$ZONE_JSON" >&2
  exit 2
fi

echo "Zone $ZONE_NAME id=$ZONE_ID"
echo "Reading settings/ipv6…"
GET="$(curl -sS "${auth[@]}" "https://api.cloudflare.com/client/v4/zones/${ZONE_ID}/settings/ipv6")"
printf '%s' "$GET" | python3 -c 'import json,sys
d=json.load(sys.stdin)
if not d.get("success"):
  print("GET ipv6 failed:", d.get("errors"), file=sys.stderr)
  sys.exit(3)
r=d["result"]
print("  value=%s editable=%s" % (r.get("value"), r.get("editable")))
'

echo "PATCH settings/ipv6 → off…"
PATCH="$(curl -sS -X PATCH "${auth[@]}" \
  --data '{"value":"off"}' \
  "https://api.cloudflare.com/client/v4/zones/${ZONE_ID}/settings/ipv6")"
printf '%s' "$PATCH" | python3 -c 'import json,sys
d=json.load(sys.stdin)
if not d.get("success"):
  errs=d.get("errors") or []
  print("PATCH failed:", errs, file=sys.stderr)
  codes=set(e.get("code") for e in errs)
  if 9109 in codes or 10000 in codes:
    print("Token lacks Zone Settings Edit. Create token: Zone.Zone Settings:Edit + Zone.Zone:Read, zone vzapare.ru.", file=sys.stderr)
  print("If error mentions Enterprise/plan: CF blocked customize on Free — then use RU VPS A-only (see PUBLIC_DEPLOY.md).", file=sys.stderr)
  sys.exit(4)
r=d["result"]
print("  OK value=%s" % r.get("value"))
'

echo "Waiting 15s for edge DNS…"
sleep 15
echo "AAAA api-kazna.${ZONE_NAME} @1.1.1.1:"
AAAA="$(dig +short AAAA "api-kazna.${ZONE_NAME}" @1.1.1.1 || true)"
if [[ -z "$AAAA" ]]; then
  echo "  (empty) — success, clients will use A/IPv4 only"
else
  echo "$AAAA"
  echo "Still non-empty — wait 1–5 min for cache, or PATCH was ignored." >&2
  exit 5
fi
