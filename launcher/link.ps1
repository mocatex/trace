# Opens TRACE's data folder, or the scans of an exam in it, in Explorer; or updates TRACE. The
# same as link.sh (see there): only trace://open, trace://open/<key>,
# trace://open/<key>/scans/<exam code> and trace://update/<key> are accepted.
param([string]$Link)

Add-Type -AssemblyName System.Windows.Forms
function Stop-WithMessage([string]$Text) {
    [void][System.Windows.Forms.MessageBox]::Show($Text, "TRACE")
    exit 1
}

if ($Link -cmatch '\Atrace://update/([0-9a-f]+)/?\z') {
    $key = $Matches[1]
    $install = Join-Path (Join-Path $PSScriptRoot "installs") $key
    if (-not (Test-Path -LiteralPath $install -PathType Leaf)) {
        Stop-WithMessage "This TRACE can't be updated this way. Start it again with start.bat."
    }
    $data = Get-Content -LiteralPath (Join-Path (Join-Path $PSScriptRoot "folders") $key) -Encoding UTF8 -TotalCount 1
    if (-not (Test-Path -LiteralPath (Join-Path $data "internal\wanted-version") -PathType Leaf)) {
        Stop-WithMessage "TRACE hasn't asked for an update."
    }
    $folder = Get-Content -LiteralPath $install -Encoding UTF8 -TotalCount 1
    $script = Join-Path $folder "launcher\update.ps1"
    # In a window of its own, which stays open: the download shows how far it is.
    Start-Process -FilePath "powershell.exe" -ArgumentList "-NoProfile -ExecutionPolicy Bypass -NoExit -File `"$script`""
    exit
}
if ($Link -cnotmatch '\Atrace://open(/([0-9a-f]+)(/scans/([0-9A-Za-z-]+))?)?/?\z') {
    Stop-WithMessage "This isn't a link of TRACE."
}
$key = if ($Matches[2]) { $Matches[2] } else { "last" }
$exam = $Matches[4]
$known = Join-Path (Join-Path $PSScriptRoot "folders") $key
if (-not (Test-Path -LiteralPath $known -PathType Leaf)) {
    Stop-WithMessage "TRACE's data folder isn't set up on this computer. Start TRACE again with start.bat."
}
$data = Get-Content -LiteralPath $known -Encoding UTF8 -TotalCount 1
if (-not (Test-Path -LiteralPath $data -PathType Container)) {
    Stop-WithMessage "TRACE's data folder wasn't found: $data"
}
$folder = $data
if ($exam) {
    $scans = Join-Path (Join-Path $data "scans") $exam
    if (Test-Path -LiteralPath $scans -PathType Container) { $folder = $scans }
}
Invoke-Item -LiteralPath $folder
