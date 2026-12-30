# Used by start.ps1 and update.ps1; not a program of its own. Expects TRACE's folder as the
# current one. Saved as UTF-8 with a BOM: without it, Windows PowerShell misreads the umlauts.

# A setting from .env, or $null if it isn't set there.
function Get-EnvValue([string]$Name) {
    if (-not (Test-Path -LiteralPath ".env")) { return $null }
    $line = Get-Content -LiteralPath ".env" -Encoding UTF8 |
        Where-Object { $_ -match "^$Name=" } | Select-Object -Last 1
    if (-not $line) { return $null }
    ($line -replace "^$Name=", '').Trim() -replace '^([''"])(.*)\1$', '$2'
}

$german = (Get-UICulture).TwoLetterISOLanguageName -eq "de"
function Text([string]$English, [string]$German_) { if ($german) { $German_ } else { $English } }
function Say([string]$English, [string]$German_) { Write-Host ""; Write-Host (Text $English $German_) }
function Fail([string]$English, [string]$German_) { Say $English $German_; exit 1 }
function Test-Image([string]$Image) { docker image inspect $Image *> $null; $LASTEXITCODE -eq 0 }
