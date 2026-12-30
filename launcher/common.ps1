# Used by start.ps1, update.ps1 and move.ps1; not a program of its own. Expects TRACE's folder as the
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

$default = Join-Path $env:USERPROFILE "TRACE-data"

# Writes the data folder into .env; the other settings stay.
function Save-DataPath([string]$Folder) {
    $lines = @()
    if (Test-Path -LiteralPath ".env") {
        $lines = @(Get-Content -LiteralPath ".env" -Encoding UTF8 | Where-Object { $_ -notmatch '^TRACE_DATA_PATH=' })
    }
    # In single quotes, as a backslash means something else in double ones.
    $lines += "TRACE_DATA_PATH='$Folder'"
    $utf8 = New-Object System.Text.UTF8Encoding($false) # without a BOM
    [System.IO.File]::WriteAllText((Join-Path (Get-Location).ProviderPath ".env"), (($lines -join "`n") + "`n"), $utf8)
}

# Exams belong on this computer only, and a syncing program can damage the database.
function Test-Cloud([string]$Folder) { $Folder -match 'OneDrive|Dropbox|Google Drive|iCloud' }

# The folder to use for a chosen one. Not between other files: a folder that has some gets one
# of TRACE's own in it. Hidden files count too.
function Get-OwnFolder([string]$Folder) {
    if ((Test-Path -LiteralPath $Folder) -and -not (Test-Path -LiteralPath (Join-Path $Folder "db.sqlite")) -and
        (Get-ChildItem -LiteralPath $Folder -Force | Select-Object -First 1)) {
        return Join-Path $Folder "TRACE-data"
    }
    $Folder
}

# The chosen folder, or $null when cancelled. Needs System.Windows.Forms.
function Select-Folder([string]$Question) {
    $dialog = New-Object System.Windows.Forms.FolderBrowserDialog
    $dialog.Description = $Question
    if ($dialog.ShowDialog() -eq "OK") { $dialog.SelectedPath }
}
