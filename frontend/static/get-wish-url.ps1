# Paimon's Planner: find your Genshin Impact wish-history link on this PC.
#
# What it does (read-only):
#   1. Reads the game's log to find where Genshin Impact is installed.
#   2. Reads the game's web cache for the most recent wish-history link.
#   3. Copies that link to your clipboard.
# It doesn't change any files and doesn't send anything anywhere.
#
# Usage (PowerShell):  irm <this site>/get-wish-url.ps1 | iex

function Get-PaimonsPlannerWishUrl {
    $ErrorActionPreference = 'Stop'

    function Say([string]$text, [string]$color = 'Gray') { Write-Host $text -ForegroundColor $color }

    function Read-Shared([string]$path) {
        # The game keeps its files open; read them without locking.
        $stream = [System.IO.File]::Open($path, 'Open', 'Read', 'ReadWrite')
        try {
            $reader = New-Object System.IO.StreamReader($stream, [System.Text.Encoding]::UTF8)
            return $reader.ReadToEnd()
        } finally {
            $stream.Dispose()
        }
    }

    $cnFolder = -join [char[]](0x539F, 0x795E)  # the Chinese client's folder name
    $logs = @(
        (Join-Path $env:USERPROFILE 'AppData\LocalLow\miHoYo\Genshin Impact\output_log.txt'),
        (Join-Path $env:USERPROFILE "AppData\LocalLow\miHoYo\$cnFolder\output_log.txt")
    ) | Where-Object { Test-Path -LiteralPath $_ } |
        Sort-Object { (Get-Item -LiteralPath $_).LastWriteTime } -Descending

    if (-not $logs) {
        Say "Couldn't find Genshin Impact's log file." 'Red'
        Say 'Start the game once on this PC, open Wish > History, then run this again.'
        return
    }

    $dataDir = $null
    foreach ($log in $logs) {
        $match = [regex]::Match((Read-Shared $log), '.:/.+(GenshinImpact_Data|YuanShen_Data)')
        if ($match.Success) { $dataDir = $match.Value; break }
    }
    if (-not $dataDir) {
        Say "Couldn't find the game folder in the log." 'Red'
        Say 'Start the game, open Wish > History, wait for it to load, then run this again.'
        return
    }

    $cacheRoot = Join-Path $dataDir 'webCaches'
    $candidates = @()
    if (Test-Path -LiteralPath $cacheRoot) {
        $candidates += Get-ChildItem -LiteralPath $cacheRoot -Directory |
            ForEach-Object { Join-Path $_.FullName 'Cache\Cache_Data\data_2' }
        $candidates += Join-Path $cacheRoot 'Cache\Cache_Data\data_2'
    }
    $cacheFile = $candidates | Where-Object { Test-Path -LiteralPath $_ } |
        Sort-Object { (Get-Item -LiteralPath $_).LastWriteTime } -Descending |
        Select-Object -First 1

    if (-not $cacheFile) {
        Say "Couldn't find the game's web cache." 'Red'
        Say 'Open Wish > History in the game, wait for it to load, then run this again.'
        return
    }

    $temp = Join-Path $env:TEMP ("pp_wish_cache_" + [guid]::NewGuid().ToString('N'))
    Copy-Item -LiteralPath $cacheFile -Destination $temp
    try {
        $text = [System.IO.File]::ReadAllText($temp, [System.Text.Encoding]::UTF8)
    } finally {
        Remove-Item -LiteralPath $temp -Force -ErrorAction SilentlyContinue
    }

    $link = $null
    $parts = $text -split '1/0/'
    for ($i = $parts.Length - 1; $i -ge 0 -and -not $link; $i--) {
        $found = [regex]::Matches($parts[$i], 'https://[^\s\x00]+?game_biz=hk4e_(global|cn)')
        for ($j = $found.Count - 1; $j -ge 0; $j--) {
            if ($found[$j].Value -match 'authkey=') { $link = $found[$j].Value; break }
        }
    }

    if (-not $link) {
        Say "Couldn't find a wish-history link." 'Red'
        Say 'In the game, open Wish > History and wait for the list to load, then run this again.'
        return
    }

    $age = (Get-Date) - (Get-Item -LiteralPath $cacheFile).LastWriteTime
    Set-Clipboard -Value $link
    Say ''
    Say 'Found your wish-history link and copied it to the clipboard.' 'Green'
    Say "Go back to Paimon's Planner and paste it (Ctrl+V)."
    if ($age.TotalHours -gt 20) {
        Say ''
        Say 'Heads-up: this link may have expired (they last about a day).' 'Yellow'
        Say 'If the import fails, open Wish > History in the game again and rerun this.' 'Yellow'
    }
}

Get-PaimonsPlannerWishUrl
