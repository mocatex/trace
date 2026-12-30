# Updates a released TRACE to the version "Update now" asked for, on Windows. The same steps as
# update.sh (see there). PowerShell has read this file to the end before it's replaced.
Set-Location -LiteralPath (Join-Path $PSScriptRoot "..")
. (Join-Path $PSScriptRoot "common.ps1")

$data = Get-EnvValue "TRACE_DATA_PATH"
if (-not $data) { $data = Join-Path $env:USERPROFILE "TRACE-data" }
$request = Join-Path $data "internal\wanted-version"
if (-not (Test-Path -LiteralPath $request -PathType Leaf)) {
    Fail "TRACE hasn't asked for an update." "TRACE hat keine Aktualisierung verlangt."
}
$version = Get-Content -LiteralPath $request -TotalCount 1
if ($version -cnotmatch '\A[0-9]+\.[0-9]+\.[0-9]+(-rc\.[0-9]+)?\z') {
    Fail "This isn't a version of TRACE: $version" "Das ist keine Version von TRACE: $version"
}

$old = docker compose config --images
$new = ($old -replace ':[^:/]+$', '') + ":$version"
if (-not (Test-Image $new)) {
    Say "Downloading TRACE $version ..." "TRACE $version wird heruntergeladen ..."
    docker pull $new
    if ($LASTEXITCODE -ne 0) {
        Fail "The download failed (see above). Nothing has changed: try again later." `
            "Das Herunterladen hat nicht geklappt (siehe oben). Es hat sich nichts geändert: Versuch es später nochmals."
    }
}

$files = Join-Path ([System.IO.Path]::GetTempPath()) ([System.IO.Path]::GetRandomFileName())
[void](New-Item -ItemType Directory -Path $files)
$container = docker create $new
docker cp "${container}:/app/install/." $files | Out-Null
docker rm $container | Out-Null
if (-not (Test-Path -LiteralPath (Join-Path $files "compose.yaml"))) {
    Fail "The new version is incomplete. Nothing has changed." `
        "Die neue Version ist unvollständig. Es hat sich nichts geändert."
}
Copy-Item -Path (Join-Path $files "*") -Destination (Get-Location).ProviderPath -Recurse -Force
Remove-Item -LiteralPath $files -Recurse -Force
Remove-Item -LiteralPath $request -Force

Say "Starting TRACE $version ..." "TRACE $version wird gestartet ..."
$env:TRACE_NO_BROWSER = "yes"
powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "start.ps1")
if ($LASTEXITCODE -eq 0 -and $old -ne $new) {
    docker image rm $old *> $null # frees its space, unless it's still used
}
