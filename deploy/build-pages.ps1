# Build UI for GitHub Pages (/kaznacheystvo-lite/) into repo docs/
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$ui = Join-Path $root "ui"
$docs = Join-Path $root "docs"

# CF is primary; keep LHR only as optional fallback if Lenovo still publishes one
$cfgPath = Join-Path $ui "public\api-config.json"
$fallback = $null
try {
  $url = (ssh -o ConnectTimeout=6 -i "$env:USERPROFILE\.ssh\id_samostroy_lenovo" sa@192.168.1.39 "tr -d '[:space:]' < ~/.config/kaznacheystvo-lite/public_api_url" 2>$null)
  if ($url -match '^https://.*lhr\.life') { $fallback = $url }
} catch {
  Write-Host "WARN: could not read Lenovo LHR fallback URL"
}
$cfg = [ordered]@{
  note = "Primary CF tunnel; LHR is optional fallback only. LAN UI uses nginx same-origin."
  apiBase = "https://api-kazna.vzapare.ru"
  preferredApiBase = "https://api-kazna.vzapare.ru"
}
if ($fallback) { $cfg.fallbackApiBase = $fallback }
($cfg | ConvertTo-Json) | Set-Content -Path $cfgPath -Encoding utf8
Write-Host "api-config.json -> $($cfg.apiBase) (fallback=$fallback)"

Push-Location $ui
try {
  if (-not (Test-Path "node_modules")) { npm install }
  $env:VITE_BASE = "/kaznacheystvo-lite/"
  $env:VITE_API_BASE = "https://api-kazna.vzapare.ru"
  npm run build
} finally {
  Pop-Location
}

$dist = Join-Path $ui "dist"
if (-not (Test-Path $dist)) { throw "ui/dist missing" }

# Preserve markdown docs
$keep = @("v1-scope.md", "BT_STATUS.md")
$preserved = @{}
foreach ($name in $keep) {
  $p = Join-Path $docs $name
  if (Test-Path $p) {
    $preserved[$name] = [System.IO.File]::ReadAllText($p, [System.Text.UTF8Encoding]::new($false))
  }
}

New-Item -ItemType Directory -Force -Path $docs | Out-Null
Get-ChildItem $docs -Force | Where-Object { $_.Name -notin $keep } | Remove-Item -Recurse -Force
Copy-Item -Path (Join-Path $dist "*") -Destination $docs -Recurse -Force
Copy-Item (Join-Path $docs "index.html") (Join-Path $docs "404.html") -Force

$utf8 = [System.Text.UTF8Encoding]::new($false)
foreach ($k in $preserved.Keys) {
  [System.IO.File]::WriteAllText((Join-Path $docs $k), $preserved[$k], $utf8)
}


# Rewrite large assets to jsDelivr so Amnezia/CF truncation does not blank SPA
$cdn = "https://cdn.jsdelivr.net/gh/puholet-sketch/kaznacheystvo-lite@main/docs"
foreach ($name in @("index.html", "404.html")) {
  $p = Join-Path $docs $name
  if (-not (Test-Path $p)) { continue }
  $html = [IO.File]::ReadAllText($p)
  $html = [regex]::Replace($html, 'src="(/assets/[^"]+)"', "src=`"$cdn`$1`"")
  $html = [regex]::Replace($html, 'href="(/assets/[^"]+)"', "href=`"$cdn`$1`"")
  if ($html -notmatch 'canonical') {
    $html = $html -replace '<title>', "<link rel=`"canonical`" href=`"https://kazna.vzapare.ru/`" />`n    <title>"
  }
  [IO.File]::WriteAllText($p, $html)
}
Write-Host "Rewrote asset URLs to jsDelivr CDN"
Write-Host "Built Pages assets into $docs"
