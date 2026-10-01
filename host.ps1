# Paimon's Planner: one app for you and your friends, hosted from this PC.
#
# Starts the planner once, with two addresses on one database:
#   http://localhost:8000  yours, exactly like start.cmd (no key, your own data)
#   127.0.0.1:8001         the friends' site (a private key per visitor, rate limits), which a
#                          free Cloudflare quick tunnel puts online at a public https:// link.
# Close this window (or press Ctrl+C) to take the site offline.

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$env:PATH = "C:\Program Files\nodejs;$env:PATH"
$ownerPort = 8000
$publicPort = 8001

function Find-Tool($name, $extra) {
    $cmd = Get-Command $name -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    foreach ($path in $extra) { if (Test-Path $path) { return $path } }
    return $null
}

function Test-Listening($port) {
    return [bool](Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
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
foreach ($port in @($ownerPort, $publicPort)) {
    if (Test-Listening $port) {
        Write-Host "Something is already using port $port." -ForegroundColor Yellow
        Write-Host "If start.cmd (or an older host.cmd) is open, close that window first:"
        Write-Host "host.cmd now serves you at http://localhost:$ownerPort as well."
        exit 1
    }
}

Write-Host "Building the website..."
Push-Location "$root\frontend"
if (-not (Test-Path node_modules)) { npm install | Out-Null }
npm run build | Out-Null
if ($LASTEXITCODE -ne 0) { Pop-Location; Write-Host "Build failed." -ForegroundColor Red; exit 1 }
Pop-Location

$var = "$root\backend\var"
New-Item -ItemType Directory -Force $var | Out-Null
$env:PP_MODE = 'hosted'                         # anything not on your address is the public site
$env:PP_CLIENT_IP_HEADER = 'cf-connecting-ip'   # the tunnel tells us each visitor's address
$env:PP_CORS_ORIGINS = ' '                      # none needed: pages and API share an address

$appLog = "$var\app.log"
$tunnelLog = "$var\tunnel.log"
$urlFile = "$var\public-url.txt"                # lets your Data page show the friends' link
Remove-Item $urlFile -ErrorAction SilentlyContinue

# The app runs under this window's watch: if it stops (a crash, or an update that restarts
# it), it's started again while the tunnel, and so the friends' link, stays the same.
function Start-App {
    foreach ($log in @($appLog, "$appLog.out")) {
        if (Test-Path $log) { Move-Item -Force $log "$log.prev" }
    }
    $p = Start-Process -FilePath $uv -WorkingDirectory "$root\backend" -WindowStyle Hidden -PassThru `
        -ArgumentList 'run', 'python', '-m', 'app.serve', '--owner-port', "$ownerPort", '--public-port', "$publicPort" `
        -RedirectStandardOutput "$appLog.out" -RedirectStandardError $appLog
    foreach ($i in 1..90) {
        Start-Sleep -Milliseconds 500
        if ($p.HasExited) { return $null }
        try {
            Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:$publicPort/api/meta" -TimeoutSec 2 | Out-Null
            return $p
        } catch { }
    }
    return $null
}

function Stop-Port($port) {
    # uv starts Python as a child; stop whatever still serves the port.
    Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
        ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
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
        -ArgumentList 'tunnel', '--no-autoupdate', '--url', "http://127.0.0.1:$publicPort" `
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
    Set-Content -Path $urlFile -Value $url -Encoding ascii

    try { Set-Clipboard -Value $url } catch { }
    Write-Host ""
    Write-Host "  Paimon's Planner is online." -ForegroundColor Green
    Write-Host "    Friends:  $url" -ForegroundColor Cyan
    Write-Host "              (copied to your clipboard)"
    Write-Host "    You:      http://localhost:$ownerPort" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "  - Keep this window open; closing it takes the site offline."
    Write-Host "  - The friends' link changes each time you run host.cmd (app updates don't change it)."
    Write-Host "  - Your phone: Data page -> 'Open on your phone'."
    Write-Host "  - Friends' reports: cd backend; uv run python scripts/feedback.py"
    Write-Host ""
    Start-Process "http://localhost:$ownerPort"
    $failures = 0
    while (-not $tunnel.HasExited) {
        Start-Sleep -Seconds 2
        if ($app.HasExited) {
            Write-Host "$(Get-Date -Format HH:mm:ss)  App stopped; starting it again (same link)..." -ForegroundColor Yellow
            Stop-Port $ownerPort
            Stop-Port $publicPort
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
    Remove-Item $urlFile -ErrorAction SilentlyContinue
    foreach ($p in @($tunnel, $app)) {
        if ($p -and -not $p.HasExited) { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue }
    }
    Stop-Port $ownerPort
    Stop-Port $publicPort
}
