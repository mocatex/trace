#!/bin/sh
# Tries a release on this computer, without GitHub: the same image and ZIP, installed next to your
# real TRACE (its own container, port 8002, data and login). Nothing is published.
#
#   ./scripts/try-release.sh           builds version 0.0.1 and an update to it, and unpacks 0.0.1
#   ./scripts/try-release.sh clean     removes everything it made, with the data you entered there
#
# The update, 0.0.2, is the same TRACE. As its news it shows the newest section of CHANGELOG.md,
# so you also see how your text will look.
set -eu
cd "$(dirname "$0")/.."

image=ghcr.io/mocatex/trace
folder=$PWD/dist/TRACE

clean() {
    if [ -f "$folder/compose.yaml" ]; then
        (cd "$folder" && docker compose down --volumes)
    fi
    docker image rm "$image:0.0.1" "$image:0.0.2" >/dev/null 2>&1 || true
    rm -rf dist
}

clean
if [ "${1:-}" = clean ]; then
    echo "Removed."
    exit
fi

echo "Building 0.0.1 ..."
docker build --quiet --build-arg TRACE_VERSION=0.0.1 --tag "$image:0.0.1" .

echo "Building 0.0.2 from it ..."
update=$PWD/dist/update
mkdir -p "$update"
# The newest section of the changelog: from the first "## " to the next.
awk '/^## /{ n++; next } n == 1' CHANGELOG.md >"$update/notes.md"
{ printf '# Changelog\n\n## 0.0.2\n'; cat "$update/notes.md"; } >"$update/CHANGELOG.md"
docker build --quiet --tag "$image:0.0.2" --file - "$update" <<DOCKERFILE
FROM $image:0.0.1
ENV TRACE_VERSION=0.0.2
COPY --chown=trace:trace CHANGELOG.md /app/
RUN sed -i "s/:0\.0\.1\$/:0.0.2/" /app/install/compose.yaml
DOCKERFILE

zip=$(./scripts/release-zip.sh "$image:0.0.1" dist)
unzip -q "$zip" -d dist

# Its own name, port and data; and instead of GitHub a file that lists 0.0.2.
mkdir -p dist/TRACE-data
cat >"$folder/.env" <<ENV
TRACE_GRADER_BACKEND=cli
TRACE_NAME=trace-test
TRACE_PORT=8002
TRACE_DATA_PATH='$PWD/dist/TRACE-data'
TRACE_UPDATES_URL=file:///app/data/releases.json
ENV
uv run --project backend python - "$update/notes.md" >dist/TRACE-data/releases.json <<'PYTHON'
import json, pathlib, sys

print(json.dumps([{"tag_name": "v0.0.2", "body": pathlib.Path(sys.argv[1]).read_text()}]))
PYTHON

cat <<DONE

Ready: version 0.0.1, as someone gets it from the ZIP.
  1. Start it:   open dist/TRACE/start.command     -> http://localhost:8002
  2. Update it:  in TRACE at the bottom left, "Update to 0.0.2"
  3. Remove it:  ./scripts/try-release.sh clean
DONE
