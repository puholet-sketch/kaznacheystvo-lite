# Build UI for GitHub Pages (/kaznacheystvo-lite/) into repo docs/
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$ui = Join-Path $root "ui"
$docs = Join-Path $root "docs"

# Sync live public API URL from Lenovo if reachable
try {
  $url = (ssh -o ConnectTimeout=6 -i "$env:USERPROFILE\.ssh\id_samostroy_lenovo" sa@192.168.1.39 "tr -d '[:space:]' < ~/.config/kaznacheystvo-lite/public_api_url" 2>$null)
  if ($url -match '^https://') {
    $cfgPath = Join-Path $ui "public\api-config.json"
    $cfg = @{
      apiBase = $url
      preferredApiBase = "https://api-kazna.vzapare.ru"
      note = "apiBase from Lenovo LHR; preferredApiBase is CF tunnel hostname."
    } | ConvertTo-Json
    Set-Content -Path $cfgPath -Value $cfg -Encoding utf8
    Write-Host "api-config.json -> $url"
  }
} catch {
  Write-Host "WARN: could not sync Lenovo public_api_url; using existing api-config.json"
}

Push-Location $ui
try {
  if (-not (Test-Path "node_modules")) { npm install }
  $env:VITE_BASE = "/kaznacheystvo-lite/"
  # empty = rely on api-config.json (avoids baking a rotating LHR host into JS)
  $env:VITE_API_BASE = ""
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

Write-Host "Built Pages assets into $docs"
