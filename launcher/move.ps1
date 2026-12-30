# Moves the data folder of a released TRACE to another place, on Windows. The same steps as
# move.sh (see there).
# Saved as UTF-8 with a BOM: without it, Windows PowerShell misreads the umlauts.
Set-Location -LiteralPath (Join-Path $PSScriptRoot "..")
. (Join-Path $PSScriptRoot "common.ps1")
Add-Type -AssemblyName System.Windows.Forms

function Start-Trace {
    powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "start.ps1") | Out-Host
    $LASTEXITCODE -eq 0
}
function Exit-Unchanged([string]$English, [string]$German_) {
    Fail "$English Nothing has changed." "$German_ Es hat sich nichts geändert."
}
function Test-Agreed([string]$Question) {
    [System.Windows.Forms.MessageBox]::Show($Question, "TRACE", "YesNo", "Question", "Button2") -eq "Yes"
}
# Every file with its size and checksum, to compare two folders.
function Get-Contents([string]$Folder) {
    Get-ChildItem -LiteralPath $Folder -Recurse -File -Force -ErrorAction Stop | ForEach-Object {
        $_.FullName.Substring($Folder.Length) + "|" + (Get-FileHash -LiteralPath $_.FullName -ErrorAction Stop).Hash
    } | Sort-Object
}

docker info *> $null
if ($LASTEXITCODE -ne 0) { Fail "Docker isn't running. Start TRACE first." "Docker läuft nicht. Starte zuerst TRACE." }
$old = Get-EnvValue "TRACE_DATA_PATH"
if (-not $old) { $old = $default }
$old = $old.TrimEnd('\')

# ---- 1. The new folder ----

$chosen = Select-Folder (Text "Where should your exams go?" "Wohin sollen deine Prüfungen?")
if (-not $chosen) { Exit-Unchanged "No folder chosen." "Kein Ordner gewählt." }
$new = (Get-OwnFolder $chosen).TrimEnd('\')
if (Test-Cloud $new) {
    Exit-Unchanged "This folder is synced to the cloud, but exams must stay on this computer." `
        "Dieser Ordner wird mit der Cloud synchronisiert, Prüfungen müssen aber auf diesem Computer bleiben."
}
if ($new -eq $old) { Exit-Unchanged "Your exams are already there: $old" "Deine Prüfungen sind schon dort: $old" }
if ("$new\".StartsWith("$old\", [System.StringComparison]::OrdinalIgnoreCase)) {
    Exit-Unchanged "The new folder can't be inside the old one." "Der neue Ordner kann nicht im alten liegen."
}

$copy = -not (Test-Path -LiteralPath (Join-Path $new "db.sqlite"))
if ($copy) {
    if (-not (Test-Path -LiteralPath $old)) {
        Exit-Unchanged "TRACE's data folder wasn't found: $old" "Der Datenordner von TRACE wurde nicht gefunden: $old"
    }
    if ((Test-Path -LiteralPath $new) -and (Get-ChildItem -LiteralPath $new -Force | Select-Object -First 1)) {
        Exit-Unchanged "There are other files in this folder: $new" "In diesem Ordner sind andere Dateien: $new"
    }
    $question = Text "Move all exams? TRACE stops meanwhile and then starts again.`n`nFrom: $old`nTo: $new" `
        "Alle Prüfungen verschieben? TRACE stoppt währenddessen und startet danach wieder.`n`nVon: $old`nNach: $new"
}
else {
    $question = Text "There is TRACE data in this folder already. Should TRACE use it? Nothing is copied, and the exams in the old folder stay there.`n`nNew: $new`nOld: $old" `
        "In diesem Ordner sind schon Daten von TRACE. Soll TRACE sie verwenden? Es wird nichts kopiert, und die Prüfungen im alten Ordner bleiben dort.`n`nNeu: $new`nAlt: $old"
}
if (-not (Test-Agreed $question)) { Exit-Unchanged "Cancelled." "Abgebrochen." }

# ---- 2. The copy ----

Say "Stopping TRACE ..." "TRACE wird gestoppt ..."
docker compose stop
if ($copy) {
    Say "Copying your exams ..." "Deine Prüfungen werden kopiert ..."
    try {
        [void](New-Item -ItemType Directory -Force -Path $new -ErrorAction Stop)
        Get-ChildItem -LiteralPath $old -Force -ErrorAction Stop |
            Copy-Item -Destination $new -Recurse -Force -ErrorAction Stop
        $same = ((Get-Contents $old) -join "`n") -ceq ((Get-Contents $new) -join "`n")
    }
    catch { $same = $false; Write-Host $_ }
    if (-not $same) {
        Remove-Item -LiteralPath $new -Recurse -Force -ErrorAction SilentlyContinue # it was empty before
        docker compose start
        Fail "Copying didn't work, so your exams stay where they were: $old. Is there enough space?" `
            "Das Kopieren hat nicht geklappt, darum bleiben deine Prüfungen, wo sie waren: $old. Hat es genug Platz?"
    }
}

# ---- 3. TRACE with the new folder ----

Save-DataPath $new
if (-not (Start-Trace)) {
    Save-DataPath $old
    if ((Start-Trace) -and $copy) {
        # Or it would be taken for the current data later.
        Remove-Item -LiteralPath $new -Recurse -Force -ErrorAction SilentlyContinue
    }
    Fail "TRACE couldn't start with the new folder, so it uses the old one again: $old" `
        "TRACE konnte mit dem neuen Ordner nicht starten und verwendet wieder den alten: $old"
}
Say "Your exams are in: $new" "Deine Prüfungen sind in: $new"

$inside = "$((Get-Location).ProviderPath)\".StartsWith("$old\", [System.StringComparison]::OrdinalIgnoreCase) # TRACE itself
if ($copy -and -not $inside -and (Test-Agreed (Text "Everything was copied and checked. Delete the old folder for good? It has the same exams in it.`n`n$old" `
        "Alles wurde kopiert und geprüft. Den alten Ordner endgültig löschen? Er enthält dieselben Prüfungen.`n`n$old"))) {
    Remove-Item -LiteralPath $old -Recurse -Force
    Say "The old folder is deleted." "Der alte Ordner ist gelöscht."
}
