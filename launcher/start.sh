#!/bin/sh
# Starts TRACE for real exams, on macOS (start.command) and Linux (start.sh). On Windows:
# start.ps1. It can run again at any time: a TRACE that runs already just opens in the browser.
#
# 1. Docker: starts Docker Desktop if needed.
# 2. The data folder: asked for once, then kept in .env as TRACE_DATA_PATH.
# 3. The link that opens the data folder from TRACE's page (setup-link.sh).
# 4. TRACE itself: downloaded if it isn't there yet, or built where its code is (the project
#    folder); then opened in the browser. update.sh sets TRACE_NO_BROWSER, as a page is open.
set -eu

here=$(cd "$(dirname "$0")" && pwd)
cd "$here/.."
. "$here/common.sh"

port=$(env_value TRACE_PORT .env)
address=http://localhost:${port:-8723}

# ---- 1. Docker ----

if ! command -v docker >/dev/null 2>&1; then
    fail "TRACE needs Docker Desktop. Install it from https://www.docker.com/products/docker-desktop/ and start TRACE again." \
        "TRACE braucht Docker Desktop. Installiere es von https://www.docker.com/products/docker-desktop/ und starte TRACE dann nochmals."
fi
if ! docker info >/dev/null 2>&1; then
    say "Starting Docker ..." "Docker wird gestartet ..."
    if $mac; then open -a Docker || true; fi
    tries=0
    until docker info >/dev/null 2>&1; do
        tries=$((tries + 1))
        [ "$tries" -lt 60 ] || fail "Docker isn't running. Start Docker, wait until it's ready, and start TRACE again." \
            "Docker läuft nicht. Starte Docker, warte, bis es bereit ist, und starte TRACE dann nochmals."
        sleep 3
    done
fi

# ---- 2. The data folder ----

# Exams belong on this computer only, and a syncing program can damage the database.
in_cloud() {
    case $1 in
        *"/Mobile Documents"* | */CloudStorage* | *OneDrive* | *Dropbox* | *"Google Drive"* | *iCloud*) return 0 ;;
        *) return 1 ;;
    esac
}

# Prints the chosen folder, or nothing for the default one. Fails when the choice is cancelled.
ask() {
    question=$(text "Where should TRACE keep your exams (scans, grades, reports)? Suggested: the folder TRACE-data in your home folder." \
        "Wo soll TRACE deine Prüfungen ablegen (Scans, Bewertungen, Berichte)? Vorschlag: der Ordner TRACE-data in deinem Benutzerordner.")
    if $mac; then
        other=$(text "Choose another folder" "Anderen Ordner wählen")
        button=$(osascript -e 'on run argv' \
            -e 'button returned of (display dialog (item 1 of argv) buttons {item 2 of argv, item 3 of argv} default button 2 with title "TRACE")' \
            -e 'end run' "$question" "$other" "$(text "Use TRACE-data" "TRACE-data verwenden")") || return 1
        [ "$button" = "$other" ] || return 0
        osascript -e 'on run argv' -e 'POSIX path of (choose folder with prompt (item 1 of argv))' \
            -e 'end run' "$question" || return 1
    else
        printf '\n%s\n%s ' "$question" "$(text "Press Enter for it, or type another folder:" "Enter für den Vorschlag, oder gib einen anderen Ordner ein:")" >&2
        read -r answer || return 1
        case $answer in
            "~/"*) answer=$HOME/${answer#"~/"} ;;
            "" | /*) ;;
            *) answer=$HOME/$answer ;;
        esac
        printf '%s' "$answer"
    fi
}

data=$(data_path .env)
if [ -z "$data" ] && [ -d "$HOME/TRACE-data" ]; then
    data=$HOME/TRACE-data # used before without choosing
elif [ -z "$data" ]; then
    while :; do
        data=$(ask) || fail "No folder chosen, so TRACE wasn't started." "Kein Ordner gewählt, TRACE wurde nicht gestartet."
        data=${data%/}
        data=${data:-$HOME/TRACE-data}
        in_cloud "$data" || break
        say "This folder is synced to the cloud. Exams must stay on this computer: choose another one." \
            "Dieser Ordner wird mit der Cloud synchronisiert. Prüfungen müssen auf diesem Computer bleiben: Wähle einen anderen."
        if $mac; then
            osascript -e 'on run argv' -e 'display alert "TRACE" message (item 1 of argv)' -e 'end run' \
                "$(text "This folder is synced to the cloud. Exams must stay on this computer: choose another one." "Dieser Ordner wird mit der Cloud synchronisiert. Prüfungen müssen auf diesem Computer bleiben: Wähle einen anderen.")" >/dev/null || true
        fi
    done
    # Not between other files: a folder that has some gets one of TRACE's own in it.
    if [ -d "$data" ] && [ ! -f "$data/db.sqlite" ] && [ -n "$(ls "$data")" ]; then
        data=$data/TRACE-data
    fi
    case $data in
        *"'"*) quote='"' ;;
        *) quote="'" ;;
    esac
    printf '\nTRACE_DATA_PATH=%s%s%s\n' "$quote" "$data" "$quote" >>.env
fi

# ---- 3. The link to the data folder ----

mkdir -p "$data"
sh "$here/setup-link.sh" "$data" >/dev/null 2>&1 ||
    say "\"Show in Finder\" couldn't be set up; everything else works." \
        "\"Im Finder zeigen\" konnte nicht eingerichtet werden; alles andere funktioniert."

# ---- 4. TRACE ----

image=$(docker compose config --images)
if [ -f Dockerfile ]; then
    if ! docker image inspect "$image" >/dev/null 2>&1; then
        say "TRACE is being built. The first time, that takes several minutes ..." \
            "TRACE wird gebaut. Beim ersten Mal dauert das einige Minuten ..."
    fi
    if ! docker compose build; then
        docker image inspect "$image" >/dev/null 2>&1 ||
            fail "TRACE couldn't be built (see above). Are you connected to the internet?" \
                "TRACE konnte nicht gebaut werden (siehe oben). Bist du mit dem Internet verbunden?"
        say "The build failed (see above), so the version built last starts." \
            "Das hat nicht geklappt (siehe oben), darum startet die zuletzt gebaute Version."
    fi
elif ! docker image inspect "$image" >/dev/null 2>&1; then
    say "TRACE is being downloaded. That takes a few minutes ..." \
        "TRACE wird heruntergeladen. Das dauert ein paar Minuten ..."
    docker pull "$image" ||
        fail "TRACE couldn't be downloaded (see above). Are you connected to the internet?" \
            "TRACE konnte nicht heruntergeladen werden (siehe oben). Bist du mit dem Internet verbunden?"
fi
# An update can bring another port: then the page that waits for it stays at the old address.
before=$(docker compose port trace 8000 2>/dev/null || true)
if [ -n "$before" ] && [ "${before##*:}" != "${address##*:}" ]; then
    TRACE_NO_BROWSER=
    say "TRACE has a new address: $address" "TRACE hat eine neue Adresse: $address"
fi
docker compose up -d --no-build ||
    fail "TRACE couldn't be started (see above)." "TRACE konnte nicht gestartet werden (siehe oben)."

tries=0
until curl -fs "$address/api/health" >/dev/null 2>&1; do
    tries=$((tries + 1))
    [ "$tries" -lt 60 ] || fail "TRACE doesn't answer. Its log: docker compose logs" \
        "TRACE antwortet nicht. Sein Protokoll: docker compose logs"
    sleep 2
done

if [ -z "${TRACE_NO_BROWSER:-}" ]; then
    if $mac; then open "$address"; else xdg-open "$address" >/dev/null 2>&1 || true; fi
fi
say "TRACE is running: $address  You can close this window." \
    "TRACE läuft: $address  Du kannst dieses Fenster schliessen."
