# Starts TRACE for real exams on Windows (start.bat). The same steps as start.sh (see there).
# Saved as UTF-8 with a BOM: without it, Windows PowerShell misreads the umlauts.
# Errors of programs are checked with $LASTEXITCODE; "Stop" would end on any warning of theirs.
$here = $PSScriptRoot
Set-Location -LiteralPath (Join-Path $here "..")
. (Join-Path $here "common.ps1")
Remove-Item -LiteralPath "Anleitung.txt" -ErrorAction SilentlyContinue # START-HERE.txt until 0.1.1
Add-Type -AssemblyName System.Windows.Forms

$port = Get-EnvValue "TRACE_PORT"
if (-not $port) { $port = "8723" }
$address = "http://localhost:$port"
function Test-Docker { docker info *> $null; $LASTEXITCODE -eq 0 }

# ---- 1. Docker ----

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Fail "TRACE needs Docker Desktop. Install it from https://www.docker.com/products/docker-desktop/ and start TRACE again." `
        "TRACE braucht Docker Desktop. Installiere es von https://www.docker.com/products/docker-desktop/ und starte TRACE dann nochmals."
}
if (-not (Test-Docker)) {
    Say "Starting Docker ..." "Docker wird gestartet ..."
    $desktop = Join-Path $env:ProgramFiles "Docker\Docker\Docker Desktop.exe"
    if (Test-Path -LiteralPath $desktop) { Start-Process -FilePath $desktop }
    $tries = 0
    while (-not (Test-Docker)) {
        $tries++
        if ($tries -ge 60) {
            Fail "Docker isn't running. Start Docker Desktop, wait until it's ready, and start TRACE again." `
                "Docker läuft nicht. Starte Docker Desktop, warte, bis es bereit ist, und starte TRACE dann nochmals."
        }
        Start-Sleep -Seconds 3
    }
}

# ---- 2. The data folder ----

$data = Get-EnvValue "TRACE_DATA_PATH"
if ($data -and -not (Test-Path -LiteralPath $data)) { # never start with an empty one instead
    $found = Select-Folder (Text "Your exams weren't found: $data. If you moved the folder, choose it:" `
        "Deine Prüfungen wurden nicht gefunden: $data. Falls du den Ordner verschoben hast, wähle ihn:")
    if (-not $found -or -not (Test-Path -LiteralPath (Join-Path $found "db.sqlite"))) {
        Fail "TRACE wasn't started, as your exams weren't found: $data. Connect their drive or put the folder back, then start TRACE again." `
            "TRACE wurde nicht gestartet, weil deine Prüfungen nicht gefunden wurden: $data. Schliesse ihr Laufwerk an oder lege den Ordner zurück und starte TRACE dann nochmals."
    }
    if (Test-Cloud $found) {
        Fail "This folder is synced to the cloud, but exams must stay on this computer. Move it to another place, then start TRACE again." `
            "Dieser Ordner wird mit der Cloud synchronisiert, Prüfungen müssen aber auf diesem Computer bleiben. Verschiebe ihn an einen anderen Ort und starte TRACE dann nochmals."
    }
    $data = $found
    Save-DataPath $data
}
if (-not $data -and (Test-Path -LiteralPath $default)) { $data = $default }
if (-not $data) {
    $question = Text "Where should TRACE keep your exams (scans, grades, reports)?`n`nYes: in the folder TRACE-data in your user folder (suggested)`nNo: choose another folder" `
        "Wo soll TRACE deine Prüfungen ablegen (Scans, Bewertungen, Berichte)?`n`nJa: im Ordner TRACE-data in deinem Benutzerordner (Vorschlag)`nNein: anderen Ordner wählen"
    while (-not $data) {
        $answer = [System.Windows.Forms.MessageBox]::Show($question, "TRACE", "YesNoCancel", "Question")
        if ($answer -eq "Yes") { $data = $default }
        elseif ($answer -eq "No") {
            $data = Select-Folder (Text "The folder for your exams" "Der Ordner für deine Prüfungen")
            if (-not $data) { continue }
        }
        else { Fail "No folder chosen, so TRACE wasn't started." "Kein Ordner gewählt, TRACE wurde nicht gestartet." }
        if (Test-Cloud $data) {
            [void][System.Windows.Forms.MessageBox]::Show((Text "This folder is synced to the cloud. Exams must stay on this computer: choose another one." `
                "Dieser Ordner wird mit der Cloud synchronisiert. Prüfungen müssen auf diesem Computer bleiben: Wähle einen anderen."), "TRACE")
            $data = $null
        }
    }
    $data = Get-OwnFolder $data
    Save-DataPath $data
}

# ---- 3. The link to the data folder ----

[void](New-Item -ItemType Directory -Force -Path $data)
try { & (Join-Path $PSScriptRoot "setup-link.ps1") $data | Out-Null }
catch {
    Say "`"Show in Explorer`" couldn't be set up; everything else works." `
        "`"Im Explorer zeigen`" konnte nicht eingerichtet werden; alles andere funktioniert."
}

# ---- 4. TRACE ----

$image = docker compose config --images
if (Test-Path -LiteralPath "Dockerfile") {
    if (-not (Test-Image $image)) {
        Say "TRACE is being built. The first time, that takes several minutes ..." `
            "TRACE wird gebaut. Beim ersten Mal dauert das einige Minuten ..."
    }
    docker compose build
    if ($LASTEXITCODE -ne 0) {
        if (-not (Test-Image $image)) {
            Fail "TRACE couldn't be built (see above). Are you connected to the internet?" `
                "TRACE konnte nicht gebaut werden (siehe oben). Bist du mit dem Internet verbunden?"
        }
        Say "The build failed (see above), so the version built last starts." `
            "Das hat nicht geklappt (siehe oben), darum startet die zuletzt gebaute Version."
    }
}
elseif (-not (Test-Image $image)) {
    Say "TRACE is being downloaded. That takes a few minutes ..." `
        "TRACE wird heruntergeladen. Das dauert ein paar Minuten ..."
    docker pull $image
    if ($LASTEXITCODE -ne 0) {
        Fail "TRACE couldn't be downloaded (see above). Are you connected to the internet?" `
            "TRACE konnte nicht heruntergeladen werden (siehe oben). Bist du mit dem Internet verbunden?"
    }
}
# An update can bring another port: then the page that waits for it stays at the old address.
$before = docker compose port trace 8000 2> $null
if ($before -and ($before -replace '^.*:', '') -ne $port) {
    $env:TRACE_NO_BROWSER = $null
    Say "TRACE has a new address: $address" "TRACE hat eine neue Adresse: $address"
}
docker compose up -d --no-build
if ($LASTEXITCODE -ne 0) { Fail "TRACE couldn't be started (see above)." "TRACE konnte nicht gestartet werden (siehe oben)." }

$tries = 0
while ($true) {
    try { [void](Invoke-WebRequest -Uri "$address/api/health" -UseBasicParsing -TimeoutSec 5); break } catch { $tries++ }
    if ($tries -ge 60) { Fail "TRACE doesn't answer. Its log: docker compose logs" "TRACE antwortet nicht. Sein Protokoll: docker compose logs" }
    Start-Sleep -Seconds 2
}
if (-not $env:TRACE_NO_BROWSER) { Start-Process $address }
Say "TRACE is running: $address  You can close this window." "TRACE läuft: $address  Du kannst dieses Fenster schliessen."
