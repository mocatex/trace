#!/bin/sh
# Updates a released TRACE to the version "Update now" asked for, on macOS and Linux (on Windows:
# update.ps1). Started by the trace://update link (link.sh).
#
# 1. Downloads the new version's image. If that fails, nothing has changed.
# 2. Takes the new files for this folder out of the image: compose.yaml, the start files and
#    launcher/. Your settings in .env stay.
# 3. Starts it (start.sh). TRACE copies its database before it changes anything in it.
set -eu

here=$(cd "$(dirname "$0")" && pwd)
cd "$here/.."
. "$here/common.sh"

# All in one function, and the end in the same line as its call: the shell reads a script while it
# runs, and this file is replaced on the way.
main() {
    data=$(data_path .env)
    data=${data:-$HOME/TRACE-data}
    request=$data/internal/wanted-version
    [ -f "$request" ] || fail "TRACE hasn't asked for an update." "TRACE hat keine Aktualisierung verlangt."
    version=$(head -n 1 "$request")
    printf '%s\n' "$version" | grep -Eqx '[0-9]+\.[0-9]+\.[0-9]+(-rc\.[0-9]+)?' ||
        fail "This isn't a version of TRACE: $version" "Das ist keine Version von TRACE: $version"

    old=$(docker compose config --images)
    new=${old%:*}:$version
    if ! docker image inspect "$new" >/dev/null 2>&1; then
        say "Downloading TRACE $version ..." "TRACE $version wird heruntergeladen ..."
        docker pull "$new" ||
            fail "The download failed (see above). Nothing has changed: try again later." \
                "Das Herunterladen hat nicht geklappt (siehe oben). Es hat sich nichts geändert: Versuch es später nochmals."
    fi

    files=$(mktemp -d)
    container=$(docker create "$new")
    docker cp "$container:/app/install/." "$files" >/dev/null
    docker rm "$container" >/dev/null
    [ -f "$files/compose.yaml" ] || fail "The new version is incomplete. Nothing has changed." \
        "Die neue Version ist unvollständig. Es hat sich nichts geändert."
    cp -R "$files/." .
    rm -rf "$files"
    rm -f "$request"

    say "Starting TRACE $version ..." "TRACE $version wird gestartet ..."
    TRACE_NO_BROWSER=yes sh launcher/start.sh
    if [ "$old" != "$new" ]; then
        docker image rm "$old" >/dev/null 2>&1 || true # frees its space, unless it's still used
    fi
}

main; exit
