#!/bin/sh
# Moves the data folder of a released TRACE to another place, on macOS and Linux (on Windows:
# move.ps1). Started by the trace://move link (link.sh), from Settings > General.
#
# 1. Asks for the new folder. One that has TRACE's data already (moved by hand, or a copy) is
#    used as it is.
# 2. Stops TRACE, copies everything and compares both folders. If that fails, TRACE starts again
#    with the old one.
# 3. Starts TRACE with the new folder, and asks whether to delete the old one.
set -eu

here=$(cd "$(dirname "$0")" && pwd)
cd "$here/.."
. "$here/common.sh"

# The chosen folder, or nothing when cancelled.
choose_folder() {
    question=$(text "Where should your exams go?" "Wohin sollen deine Prüfungen?")
    if $mac; then
        osascript -e 'on run argv' -e 'POSIX path of (choose folder with prompt (item 1 of argv))' \
            -e 'end run' "$question" || true
    else
        printf '\n%s ' "$question" >&2
        read -r answer || true
        case $answer in
            "~/"*) answer=$HOME/${answer#"~/"} ;;
            "" | /*) ;;
            *) answer=$HOME/$answer ;;
        esac
        printf '%s' "$answer"
    fi
}

# agrees <question> <button for yes> <button for no>: whether the answer is yes; no is suggested.
agrees() {
    if $mac; then
        button=$(osascript -e 'on run argv' \
            -e 'button returned of (display dialog (item 1 of argv) buttons {item 2 of argv, item 3 of argv} default button 2 with title "TRACE")' \
            -e 'end run' "$1" "$2" "$3") || return 1
        [ "$button" = "$2" ]
    else
        printf '\n%s\n%s ' "$1" "$(text "Type yes for \"$2\", or press Enter for \"$3\":" "Tippe ja für \"$2\", oder drücke Enter für \"$3\":")" >&2
        read -r answer || return 1
        case $answer in
            y | yes | j | ja) return 0 ;;
            *) return 1 ;;
        esac
    fi
}

unchanged() {
    [ -z "${created:-}" ] || rmdir "$new" 2>/dev/null || true
    fail "$1 Nothing has changed." "$2 Es hat sich nichts geändert."
}

docker info >/dev/null 2>&1 || fail "Docker isn't running. Start TRACE first." "Docker läuft nicht. Starte zuerst TRACE."
old=$(data_path .env)
old=${old:-$HOME/TRACE-data}

# ---- 1. The new folder ----

new=$(choose_folder)
new=${new%/}
[ -n "$new" ] || unchanged "No folder chosen." "Kein Ordner gewählt."
in_cloud "$new" && unchanged "This folder is synced to the cloud, but exams must stay on this computer." \
    "Dieser Ordner wird mit der Cloud synchronisiert, Prüfungen müssen aber auf diesem Computer bleiben."
new=$(own_folder "$new")
created=
if [ ! -d "$new" ]; then
    mkdir -p "$new" || unchanged "The folder couldn't be created: $new" "Der Ordner konnte nicht erstellt werden: $new"
    created=yes
fi
new=$(cd "$new" && pwd -P)

if [ -d "$old" ]; then
    old=$(cd "$old" && pwd -P)
    [ "$new" != "$old" ] || unchanged "Your exams are already there: $old" "Deine Prüfungen sind schon dort: $old"
    case $new/ in
        "$old"/*) unchanged "The new folder can't be inside the old one." "Der neue Ordner kann nicht im alten liegen." ;;
    esac
fi

copy=true
if [ -f "$new/db.sqlite" ]; then
    copy=false
    agrees "$(text "There is TRACE data in this folder already. Should TRACE use it? Nothing is copied, and the exams in the old folder stay there.

New: $new
Old: $old" "In diesem Ordner sind schon Daten von TRACE. Soll TRACE sie verwenden? Es wird nichts kopiert, und die Prüfungen im alten Ordner bleiben dort.

Neu: $new
Alt: $old")" "$(text "Use it" "Verwenden")" "$(text Cancel Abbrechen)" || unchanged "Cancelled." "Abgebrochen."
else
    [ -d "$old" ] || unchanged "TRACE's data folder wasn't found: $old" "Der Datenordner von TRACE wurde nicht gefunden: $old"
    [ -z "$(ls "$new")" ] || unchanged "There are other files in this folder: $new" "In diesem Ordner sind andere Dateien: $new"
    agrees "$(text "Move all exams? TRACE stops meanwhile and then starts again.

From: $old
To: $new" "Alle Prüfungen verschieben? TRACE stoppt währenddessen und startet danach wieder.

Von: $old
Nach: $new")" "$(text Move Verschieben)" "$(text Cancel Abbrechen)" || unchanged "Cancelled." "Abgebrochen."
fi

# ---- 2. The copy ----

say "Stopping TRACE ..." "TRACE wird gestoppt ..."
docker compose stop
if $copy; then
    say "Copying your exams ..." "Deine Prüfungen werden kopiert ..."
    # Finder writes a .DS_Store whenever a folder is looked at.
    if ! cp -Rp "$old/." "$new/" || ! diff -r -x .DS_Store "$old" "$new" >/dev/null; then
        rm -rf "$new" # it was empty before
        docker compose start
        fail "Copying didn't work, so your exams stay where they were: $old. Is there enough space?" \
            "Das Kopieren hat nicht geklappt, darum bleiben deine Prüfungen, wo sie waren: $old. Hat es genug Platz?"
    fi
fi

# ---- 3. TRACE with the new folder ----

save_data_path "$new"
if ! sh launcher/start.sh; then
    save_data_path "$old"
    sh launcher/start.sh || true
    fail "TRACE couldn't start with the new folder, so it uses the old one again: $old" \
        "TRACE konnte mit dem neuen Ordner nicht starten und verwendet wieder den alten: $old"
fi
say "Your exams are in: $new" "Deine Prüfungen sind in: $new"

case $(pwd -P)/ in
    "$old"/*) copy=false ;; # TRACE itself is in the old folder
esac
if $copy && agrees "$(text "Everything was copied and checked. Delete the old folder for good? It has the same exams in it.

$old" "Alles wurde kopiert und geprüft. Den alten Ordner endgültig löschen? Er enthält dieselben Prüfungen.

$old")" "$(text "Delete it" "Löschen")" "$(text "Keep it" "Behalten")"; then
    rm -rf "$old"
    say "The old folder is deleted." "Der alte Ordner ist gelöscht."
fi
