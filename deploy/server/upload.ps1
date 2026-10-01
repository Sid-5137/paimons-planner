# Put the planner on your server (AWS Lightsail, Oracle Cloud or any Ubuntu VPS), or update it there.
#   powershell -ExecutionPolicy Bypass -File deploy\server\upload.ps1 -Server 1.2.3.4 -Key C:\path\to\ssh-key.key
# Sends the committed code (not your database), then runs setup.sh on the server. Running it
# again later updates the app; the server's data and settings stay.
param(
    [Parameter(Mandatory = $true)][string]$Server,
    [Parameter(Mandatory = $true)][string]$Key,
    [string]$User = 'ubuntu'
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)

if (git -C $root status --porcelain --untracked-files=no) {
    Write-Host "Note: you have changes that aren't committed; only committed code is sent." -ForegroundColor Yellow
}
# OpenSSH refuses private keys that other Windows users could read.
icacls $Key /inheritance:r /grant:r "$($env:USERNAME):R" | Out-Null

$archive = Join-Path $env:TEMP 'paimons-planner.tar.gz'
git -C $root archive --format=tar.gz -o $archive HEAD
Write-Host "Uploading to $Server..."
scp -i $Key -o StrictHostKeyChecking=accept-new $archive "${User}@${Server}:paimons-planner.tar.gz"
ssh -t -i $Key "${User}@${Server}" 'mkdir -p paimons-planner && tar -xzf paimons-planner.tar.gz -C paimons-planner && bash paimons-planner/deploy/server/setup.sh'
