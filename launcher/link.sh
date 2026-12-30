#!/bin/sh
# Opens TRACE's data folder, or the scans of an exam in it, in Finder or the file manager; updates
# TRACE; or moves its data folder. TRACE's page asks for it with a link, as it can't do that itself:
#   trace://open/123                          the data folder with the key 123
#   trace://open/123/scans/M319-INF23A-01     the scans of an exam in it
#   trace://open                              the data folder set up last
#   trace://update/123                        the TRACE with this data folder (update.sh)
#   trace://move/123                          the same, to move its data folder (move.sh)
# Any web page can use such a link, so nothing else is accepted: no other folder, no paths. An
# update only starts if TRACE itself has just asked for it, and TRACE says which version. Moving
# asks for the new folder first, on the computer.
# setup-link.sh copies this script. Next to it, folders/<key> holds the path of each data folder,
# installs/<key> the folder TRACE is started from.

refuse() {
    echo "$1" >&2
    exit 1
}

check_key() {
    case $key in
        '' | *[!0-9a-f]*) refuse "This isn't a link of TRACE." ;;
    esac
}

# in_window <update or move>: runs that script of the TRACE with $key in a window of its own,
# which shows how far it is.
in_window() {
    [ -f "$here/installs/$key" ] || refuse "This TRACE isn't set up for that. Start it again with its start file."
    window=$here/$1.command
    cp "$here/installs/$key" "$here/$1-in"
    cat >"$window" <<SCRIPT
#!/bin/sh
exec sh "\$(cat "\$(dirname "\$0")/$1-in")/launcher/$1.sh"
SCRIPT
    chmod +x "$window"
    if [ "$(uname)" = Darwin ]; then
        open -a Terminal "$window"
        return
    fi
    for terminal in xdg-terminal-exec x-terminal-emulator gnome-terminal konsole xterm; do
        command -v "$terminal" >/dev/null 2>&1 || continue
        case $terminal in
            xdg-terminal-exec) "$terminal" "$window" ;;
            gnome-terminal) "$terminal" -- "$window" ;;
            *) "$terminal" -e "$window" ;;
        esac
        return
    done
    "$window" >"$here/$1.log" 2>&1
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
    update/*)
        key=${link#update/}
        check_key
        [ -f "$here/folders/$key" ] && [ -f "$(cat "$here/folders/$key")/internal/wanted-version" ] ||
            refuse "TRACE hasn't asked for an update."
        in_window update
        exit
        ;;
    move/*)
        key=${link#move/}
        check_key
        in_window move
        exit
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
