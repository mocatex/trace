#!/bin/sh
# Opens TRACE's data folder, or the scans of an exam in it, in Finder or the file manager.
# TRACE's page asks for it with a link, as it can't open folders itself:
#   trace://open/123                          the data folder with the key 123
#   trace://open/123/scans/M319-INF23A-01     the scans of an exam in it
#   trace://open                              the data folder set up last
# Any web page can use such a link, so nothing else is accepted: no other folder, no paths.
# setup-link.sh copies this script; folders/<key> next to it holds the path of each data folder.

refuse() {
    echo "$1" >&2
    exit 1
}

check_key() {
    case $key in
        '' | *[!0-9a-f]*) refuse "This isn't a link of TRACE." ;;
    esac
}

here=$(dirname "$0")
link=${1#trace://}
link=${link%/}
exam=
case $link in
    open) key=last ;;
    open/*/scans/*)
        key=${link#open/}
        key=${key%%/*}
        check_key
        exam=${link#"open/$key/scans/"}
        case $exam in
            '' | *[!0-9A-Za-z-]*) refuse "This isn't a link of TRACE." ;;
        esac
        ;;
    open/*)
        key=${link#open/}
        check_key
        ;;
    *) refuse "This isn't a link of TRACE." ;;
esac
[ -f "$here/folders/$key" ] || refuse "TRACE's data folder isn't set up on this computer. Start TRACE again with its start script."

data=$(cat "$here/folders/$key")
[ -d "$data" ] || refuse "TRACE's data folder wasn't found: $data"
folder=$data
if [ -n "$exam" ] && [ -d "$data/scans/$exam" ]; then # otherwise an exam without scans
    folder=$data/scans/$exam
fi

if [ "$(uname)" = Darwin ]; then
    open "$folder"
else
    xdg-open "$folder"
fi
