#!/bin/sh
# Packs the ZIP people download once: the files for their computer, out of a release's image, so
# they always fit it (Dockerfile, /app/install).
#
#   ./scripts/release-zip.sh ghcr.io/mocatex/trace:0.2.0 dist     -> dist/TRACE-0.2.0.zip
#
# Used by .github/workflows/release.yml and scripts/try-release.sh.
set -eu

image=$1
mkdir -p "$2"
target=$(cd "$2" && pwd)/TRACE-${image##*:}.zip

files=$(mktemp -d)
trap 'rm -rf "$files"' EXIT
container=$(docker create "$image")
docker cp "$container:/app/install" "$files/TRACE" >/dev/null
docker rm "$container" >/dev/null
rm -f "$target"
(cd "$files" && zip -qr "$target" TRACE)
echo "$target"
