# Синхронизация КазначействоЛайт → Lenovo ~/kaznacheystvo-lite
# Ключ: %USERPROFILE%\.ssh\id_samostroy_lenovo

param(
  [string]$HostName = "192.168.1.39",
  [string]$User = "sa",
  [string]$RemoteDir = "kaznacheystvo-lite"
)

$ErrorActionPreference = "Stop"
$Key = Join-Path $env:USERPROFILE ".ssh\id_samostroy_lenovo"
$Root = Split-Path $PSScriptRoot -Parent
$tmp = Join-Path $env:TEMP "kazna-lite-sync.tgz"

if (-not (Test-Path $Key)) {
  throw "SSH key not found: $Key"
}

$sshOpts = @(
  "-i", $Key,
  "-o", "BatchMode=yes",
  "-o", "IdentitiesOnly=yes",
  "-o", "ConnectTimeout=12"
)

Write-Host "→ mkdir ~/$RemoteDir on $User@$HostName"
& ssh @sshOpts "$User@$HostName" "mkdir -p ~/$RemoteDir"

Write-Host "→ packing $Root ..."
Push-Location $Root
try {
  if (-not (Get-Command tar -ErrorAction SilentlyContinue)) {
    throw "tar not found"
  }
  & tar -czf $tmp --exclude=.git --exclude=__pycache__ --exclude=.env --exclude=data/uploads --exclude=ui/node_modules --exclude=ui/dist --exclude=.ai .
  & scp @sshOpts $tmp "${User}@${HostName}:~/kazna-lite-sync.tgz"
  & ssh @sshOpts "$User@$HostName" "mkdir -p ~/$RemoteDir && tar -xzf ~/kazna-lite-sync.tgz -C ~/$RemoteDir && rm -f ~/kazna-lite-sync.tgz && if [ ! -f ~/$RemoteDir/.env ]; then cp ~/$RemoteDir/.env.example ~/$RemoteDir/.env; fi && echo SYNC_OK"
} finally {
  Pop-Location
  if (Test-Path $tmp) { Remove-Item $tmp -Force -ErrorAction SilentlyContinue }
}

Write-Host "Done. On Lenovo: cd ~/$RemoteDir && docker compose up -d --build"
