# Disable Cloudflare zone IPv6 Compatibility via API (Dashboard toggle locked on Free).
# Requires token: Zone.Zone Settings Edit + Zone.Zone Read on vzapare.ru.
#   $env:CF_API_TOKEN = '<token>'; .\deploy\Disable-ZoneIpv6.ps1
# Or put token in %USERPROFILE%\.config\kaznacheystvo\cf_api_token_settings
$ErrorActionPreference = "Stop"
$zoneName = if ($env:CF_ZONE_NAME) { $env:CF_ZONE_NAME } else { "vzapare.ru" }
$tokenPath = Join-Path $env:USERPROFILE ".config\kaznacheystvo\cf_api_token_settings"
$fallback = Join-Path $env:USERPROFILE ".config\kaznacheystvo\cf_api_token"

$token = $env:CF_API_TOKEN
if (-not $token -and (Test-Path $tokenPath)) { $token = (Get-Content $tokenPath -Raw).Trim() }
if (-not $token -and (Test-Path $fallback)) { $token = (Get-Content $fallback -Raw).Trim() }
if (-not $token) { throw "Set CF_API_TOKEN or create $tokenPath" }

$headers = @{ Authorization = "Bearer $token"; "Content-Type" = "application/json" }
$zones = Invoke-RestMethod -Headers $headers -Uri "https://api.cloudflare.com/client/v4/zones?name=$zoneName"
if (-not $zones.success -or -not $zones.result) {
  throw "Cannot resolve zone $zoneName (need Zone.Zone Read): $($zones.errors | ConvertTo-Json -Compress)"
}
$zoneId = $zones.result[0].id
Write-Host "Zone $zoneName id=$zoneId"

$get = Invoke-RestMethod -Headers $headers -Uri "https://api.cloudflare.com/client/v4/zones/$zoneId/settings/ipv6"
if (-not $get.success) { throw "GET ipv6 failed: $($get.errors | ConvertTo-Json -Compress)" }
Write-Host "  value=$($get.result.value) editable=$($get.result.editable)"

$patch = Invoke-RestMethod -Method Patch -Headers $headers `
  -Uri "https://api.cloudflare.com/client/v4/zones/$zoneId/settings/ipv6" `
  -Body '{"value":"off"}'
if (-not $patch.success) {
  $err = $patch.errors | ConvertTo-Json -Compress
  Write-Host "PATCH failed: $err"
  Write-Host "Need Zone.Zone Settings:Edit. If plan/Enterprise error → RU VPS A-only (PUBLIC_DEPLOY.md)."
  throw "PATCH ipv6 failed"
}
Write-Host "  OK value=$($patch.result.value)"
Write-Host "Waiting 15s…"
Start-Sleep -Seconds 15
$aaaa = Resolve-DnsName "api-kazna.$zoneName" -Type AAAA -Server 1.1.1.1 -ErrorAction SilentlyContinue |
  Where-Object { $_.Type -eq "AAAA" }
if (-not $aaaa) {
  Write-Host "AAAA empty — success (IPv4-only for proxied hostnames)."
} else {
  $aaaa | ForEach-Object { Write-Host $_.IPAddress }
  throw "AAAA still present — wait for cache or PATCH ignored"
}
