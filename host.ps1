# Paimon's Planner: the friends' site, hosted from this PC.
#
# Runs a separate copy of the app in "hosted" mode (its own database, a private key per
# visitor, rate limits) on 127.0.0.1:8001, and a free Cloudflare quick tunnel that gives it
# a public https:// link. Your own copy (start.cmd on port 8000) and its data stay private.
# Close this window (or press Ctrl+C) to take the site offline.

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$env:PATH = "C:\Program Files\nodejs;$env:PATH"
$port = 8001

function Find-Tool($name, $extra) {
    $cmd = Get-Command $name -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    foreach ($path in $extra) { if (Test-Path $path) { return $path } }
    return $null
}

$uv = Find-Tool 'uv' @()
$cloudflared = Find-Tool 'cloudflared' @(
    "${env:ProgramFiles}\cloudflared\cloudflared.exe",
    "${env:ProgramFiles(x86)}\cloudflared\cloudflared.exe",
    "$env:LOCALAPPDATA\Microsoft\WinGet\Links\cloudflared.exe"
)
if (-not $uv) { Write-Host "uv isn't installed. See README.md." -ForegroundColor Red; exit 1 }
if (-not $cloudflared) {
    Write-Host "Cloudflare's tunnel tool (cloudflared) isn't installed. Install it once with:" -ForegroundColor Yellow
    Write-Host "    winget install --id Cloudflare.cloudflared" -ForegroundColor Cyan
    Write-Host "then run host.cmd again."
    exit 1
}

Write-Host "Building the website..."
Push-Location "$root\frontend"
if (-not (Test-Path node_modules)) { npm install | Out-Null }
npm run build | Out-Null
if ($LASTEXITCODE -ne 0) { Pop-Location; Write-Host "Build failed." -ForegroundColor Red; exit 1 }
Pop-Location

$var = "$root\backend\var"
New-Item -ItemType Directory -Force $var | Out-Null
$env:PP_MODE = 'hosted'
$env:PP_DB_PATH = "$var\hosted.db"
$env:PP_GAMEDATA_DIR = "$var\gamedata-hosted"
$env:PP_CLIENT_IP_HEADER = 'cf-connecting-ip'  # the tunnel tells us each visitor's address
$env:PP_CORS_ORIGINS = ' '      # none needed: the site and its API share one address

$appLog = "$var\hosted-app.log"
$tunnelLog = "$var\hosted-tunnel.log"

# The app runs under this window's watch: if it stops (a crash, or an update that restarts
# it), it's started again while the tunnel, and so the friends' link, stays the same.
function Start-App {
    foreach ($log in @($appLog, "$appLog.out")) {
        if (Test-Path $log) { Move-Item -Force $log "$log.prev" }
    }
    $p = Start-Process -FilePath $uv -WorkingDirectory "$root\backend" -WindowStyle Hidden -PassThru `
        -ArgumentList 'run', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', "$port" `
        -RedirectStandardOutput "$appLog.out" -RedirectStandardError $appLog
    foreach ($i in 1..60) {
        Start-Sleep -Milliseconds 500
        if ($p.HasExited) { return $null }
        try {
            Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:$port/api/meta" -TimeoutSec 2 | Out-Null
            return $p
        } catch { }
    }
    return $null
}

$app = $null
$tunnel = $null
try {
    Write-Host "Starting the app..."
    $app = Start-App
    if (-not $app) {
        Write-Host "The app didn't start. Details: $appLog" -ForegroundColor Red
        exit 1
    }

    Write-Host "Opening the tunnel..."
    $tunnel = Start-Process -FilePath $cloudflared -WindowStyle Hidden -PassThru `
        -ArgumentList 'tunnel', '--no-autoupdate', '--url', "http://127.0.0.1:$port" `
        -RedirectStandardError $tunnelLog -RedirectStandardOutput "$tunnelLog.out"
    $url = $null
    foreach ($i in 1..60) {
        Start-Sleep -Milliseconds 500
        if (Test-Path $tunnelLog) {
            $m = Select-String -Path $tunnelLog -Pattern 'https://[a-z0-9-]+\.trycloudflare\.com' | Select-Object -First 1
            if ($m) { $url = $m.Matches[0].Value; break }
        }
        if ($tunnel.HasExited) { break }
    }
    if (-not $url) {
        Write-Host "The tunnel didn't start. Details: $tunnelLog" -ForegroundColor Red
        exit 1
    }

    try { Set-Clipboard -Value $url } catch { }
    Write-Host ""
    Write-Host "  Paimon's Planner is online for your friends:" -ForegroundColor Green
    Write-Host "    $url" -ForegroundColor Cyan
    Write-Host "  (copied to your clipboard)"
    Write-Host ""
    Write-Host "  - Keep this window open; closing it takes the site offline."
    Write-Host "  - The link changes each time you run host.cmd (updates to the app don't change it)."
    Write-Host "  - Friends' reports: cd backend; uv run python scripts/feedback.py"
    Write-Host ""
    $failures = 0
    while (-not $tunnel.HasExited) {
        Start-Sleep -Seconds 2
        if ($app.HasExited) {
            Write-Host "$(Get-Date -Format HH:mm:ss)  App stopped; starting it again (same link)..." -ForegroundColor Yellow
            $next = Start-App
            if ($next) {
                $app = $next
                $failures = 0
                Write-Host "$(Get-Date -Format HH:mm:ss)  Back online." -ForegroundColor Green
            } else {
                $failures += 1
                if ($failures -ge 3) {
                    Write-Host "The app keeps failing to start. Details: $appLog" -ForegroundColor Red
                    break
                }
            }
        }
    }
    if ($tunnel.HasExited) { Write-Host "The tunnel stopped. Details: $tunnelLog" -ForegroundColor Red }
}
finally {
    foreach ($p in @($tunnel, $app)) {
        if ($p -and -not $p.HasExited) { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue }
    }
    # uv starts Python as a child; stop whatever still serves the port.
    Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
        ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
}
