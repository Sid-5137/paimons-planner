# Opens the Admin page of the planner on your server. The Admin address is never public: this
# connects to the server over SSH (with your key) and brings its private port to this PC.
#   powershell -ExecutionPolicy Bypass -File deploy\server\admin.ps1 -Server <ip> -Key <path to the SSH key>
param(
    [Parameter(Mandatory = $true)][string]$Server,
    [Parameter(Mandatory = $true)][string]$Key,
    [string]$User = 'ubuntu',
    [int]$LocalPort = 8800 # not 8000, so it works even while start.cmd / host.cmd run
)
$ErrorActionPreference = 'Stop'
if (-not (Test-Path $Key)) {
    Write-Host "SSH key not found: $Key" -ForegroundColor Red
    exit 1
}

$tunnel = Start-Process -FilePath ssh -PassThru -WindowStyle Hidden -ArgumentList @(
    '-N', '-o', 'ExitOnForwardFailure=yes', '-o', 'ServerAliveInterval=30',
    '-o', 'StrictHostKeyChecking=accept-new',
    '-i', $Key, '-L', "${LocalPort}:127.0.0.1:8000", "$User@$Server"
)
try {
    $ready = $false
    foreach ($i in 1..40) {
        Start-Sleep -Milliseconds 500
        if ($tunnel.HasExited) { break }
        try {
            Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:$LocalPort/api/meta" -TimeoutSec 2 | Out-Null
            $ready = $true
            break
        } catch { }
    }
    if (-not $ready) {
        Write-Host "Couldn't reach the server's Admin page. Is the server running?" -ForegroundColor Red
        exit 1
    }
    Start-Process "http://localhost:$LocalPort/admin"
    Write-Host ""
    Write-Host "  Admin page open at http://localhost:$LocalPort/admin" -ForegroundColor Green
    Write-Host "  (a private tunnel to $Server; nobody else can use it)"
    Write-Host ""
    Read-Host "  Press Enter to close the tunnel"
}
finally {
    if (-not $tunnel.HasExited) { Stop-Process -Id $tunnel.Id -Force -ErrorAction SilentlyContinue }
}
