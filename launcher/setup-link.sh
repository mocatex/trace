#!/bin/sh
# Lets TRACE's page open its data folder on this computer ("Show in Finder") and, in a released
# version, update TRACE ("Update now") and move the folder. On macOS and Linux; on Windows: setup-link.ps1.
#
#   ./launcher/setup-link.sh             the folder of real exams: TRACE_DATA_PATH in .env, or
#                                        ~/TRACE-data
#   ./launcher/setup-link.sh data-dev    another folder, e.g. for development
#
# It installs a small helper for trace:// links in your user account (no admin rights, nothing
# runs in the background), and tells TRACE where the folder is (launcher.json in it). Run it
# again after moving the folder. The start scripts do it at every start.
set -eu

here=$(cd "$(dirname "$0")" && pwd)
. "$here/common.sh"

data=${1:-}
[ -n "$data" ] || data=$(data_path "$here/../.env")
data=${data:-$HOME/TRACE-data}
mkdir -p "$data"
data=$(cd "$data" && pwd)

if $mac; then
    system=mac
    helper="$HOME/Library/Application Support/TRACE"
else
    system=linux
    helper="${XDG_DATA_HOME:-$HOME/.local/share}/trace"
fi
mkdir -p "$helper/folders" "$helper/installs"
rm -f "$helper/open-folder.sh" # its name before
cat "$here/link.sh" >"$helper/link.sh"
key=$(printf '%s' "$data" | cksum | cut -d " " -f 1)
printf '%s\n' "$data" >"$helper/folders/$key"
printf '%s\n' "$data" >"$helper/folders/last"
can_update=false
rm -f "$helper/installs/$key"
if [ ! -f "$here/../Dockerfile" ]; then # a release, not the project's own folder
    can_update=true
    (cd "$here/.." && pwd) >"$helper/installs/$key"
fi

if [ "$system" = mac ]; then
    app="$helper/TRACE.app"
    rm -rf "$app"
    osacompile -o "$app" "$here/trace-link.applescript"
    plist="$app/Contents/Info.plist"
    /usr/libexec/PlistBuddy \
        -c "Add :CFBundleIdentifier string local.trace.link" \
        -c "Add :LSUIElement bool true" \
        -c "Add :CFBundleURLTypes array" \
        -c "Add :CFBundleURLTypes:0 dict" \
        -c "Add :CFBundleURLTypes:0:CFBundleURLName string TRACE" \
        -c "Add :CFBundleURLTypes:0:CFBundleURLSchemes array" \
        -c "Add :CFBundleURLTypes:0:CFBundleURLSchemes:0 string trace" "$plist"
    codesign --force --sign - "$app" 2>/dev/null # the changed Info.plist broke its signature
    register=/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister
    "${TRACE_LSREGISTER:-$register}" -f "$app"
else
    apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
    mkdir -p "$apps"
    cat >"$apps/trace-link.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=TRACE
Exec=/bin/sh "$helper/link.sh" %u
MimeType=x-scheme-handler/trace;
NoDisplay=true
DESKTOP
    xdg-mime default trace-link.desktop x-scheme-handler/trace
fi

escaped=$(printf '%s' "$data" | sed 's/\\/\\\\/g; s/"/\\"/g')
printf '{"system": "%s", "path": "%s", "key": "%s", "can_update": %s}\n' \
    "$system" "$escaped" "$key" "$can_update" >"$data/launcher.json"
echo "TRACE can open this folder now: $data"
