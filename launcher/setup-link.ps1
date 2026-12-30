# Lets TRACE's page open its data folder on this computer ("Show in Explorer") and, in a released
# version, update TRACE ("Update now") and move the folder, on Windows. The same as setup-link.sh (see there).
#
#   powershell -ExecutionPolicy Bypass -File launcher\setup-link.ps1 [folder]
param([string]$Data)
$ErrorActionPreference = "Stop"

$envFile = Join-Path $PSScriptRoot "..\.env"
if (-not $Data -and (Test-Path -LiteralPath $envFile)) {
    $line = Get-Content -LiteralPath $envFile -Encoding UTF8 |
        Where-Object { $_ -match '^TRACE_DATA_PATH=' } | Select-Object -Last 1
    if ($line) { $Data = ($line -replace '^TRACE_DATA_PATH=', '').Trim() -replace '^([''"])(.*)\1$', '$2' }
}
if (-not $Data) { $Data = Join-Path $env:USERPROFILE "TRACE-data" }
$Data = $Data -replace '^~(?=[\\/]|$)', $env:USERPROFILE.Replace('$', '$$')
$Data = (New-Item -ItemType Directory -Force -Path $Data).FullName

$helper = Join-Path $env:LOCALAPPDATA "TRACE"
$folders = Join-Path $helper "folders"
$installs = Join-Path $helper "installs"
[void](New-Item -ItemType Directory -Force -Path $folders, $installs)
Remove-Item -LiteralPath (Join-Path $helper "open-folder.ps1") -ErrorAction SilentlyContinue # its name before
$script = Join-Path $helper "link.ps1"
Copy-Item -LiteralPath (Join-Path $PSScriptRoot "link.ps1") -Destination $script -Force
$utf8 = New-Object System.Text.UTF8Encoding($false) # without a BOM
$md5 = [System.Security.Cryptography.MD5]::Create().ComputeHash($utf8.GetBytes($Data))
$folderKey = ([System.BitConverter]::ToString($md5) -replace '-', '').Substring(0, 10).ToLowerInvariant()
foreach ($name in $folderKey, "last") {
    [System.IO.File]::WriteAllText((Join-Path $folders $name), "$Data`n", $utf8)
}
$project = Split-Path -Parent $PSScriptRoot
$install = Join-Path $installs $folderKey
$canUpdate = -not (Test-Path -LiteralPath (Join-Path $project "Dockerfile")) # a release
if ($canUpdate) { [System.IO.File]::WriteAllText($install, "$project`n", $utf8) }
else { Remove-Item -LiteralPath $install -ErrorAction SilentlyContinue }

# For this user only: no admin rights needed.
$key = "HKCU:\Software\Classes\trace"
[void](New-Item -Path "$key\shell\open\command" -Force)
Set-ItemProperty -Path $key -Name "(Default)" -Value "URL:TRACE"
Set-ItemProperty -Path $key -Name "URL Protocol" -Value ""
Set-ItemProperty -Path "$key\shell\open\command" -Name "(Default)" -Value `
    "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$script`" `"%1`""

$json = @{ system = "windows"; path = $Data; key = $folderKey; can_update = $canUpdate } | ConvertTo-Json -Compress
[System.IO.File]::WriteAllText((Join-Path $Data "launcher.json"), "$json`n", $utf8)
Write-Output "TRACE can open this folder now: $Data"
