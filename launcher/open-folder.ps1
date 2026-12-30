# Opens TRACE's data folder, or the scans of an exam in it, in Explorer. The same as
# open-folder.sh (see there): only trace://open, trace://open/<key> and
# trace://open/<key>/scans/<exam code> are accepted.
param([string]$Link)

Add-Type -AssemblyName System.Windows.Forms
function Stop-WithMessage([string]$Text) {
    [void][System.Windows.Forms.MessageBox]::Show($Text, "TRACE")
    exit 1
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
