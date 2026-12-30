#!/bin/sh
# Opens TRACE's data folder, or the scans of an exam in it, in Finder or the file manager; or
# updates TRACE. TRACE's page asks for it with a link, as it can't do that itself:
#   trace://open/123                          the data folder with the key 123
#   trace://open/123/scans/M319-INF23A-01     the scans of an exam in it
#   trace://open                              the data folder set up last
#   trace://update/123                        the TRACE with this data folder (update.sh)
# Any web page can use such a link, so nothing else is accepted: no other folder, no paths. An
# update only starts if TRACE itself has just asked for it, and TRACE says which version.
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

# In a window of its own, where the download shows how far it is.
update() {
    [ -f "$here/installs/$1" ] || refuse "This TRACE can't be updated this way. Start it again with its start file."
    [ -f "$(cat "$here/folders/$1")/internal/wanted-version" ] || refuse "TRACE hasn't asked for an update."
    cp "$here/installs/$1" "$here/updating"
    cat >"$here/update.command" <<'SCRIPT'
#!/bin/sh
exec sh "$(cat "$(dirname "$0")/updating")/launcher/update.sh"
SCRIPT
    chmod +x "$here/update.command"
    if [ "$(uname)" = Darwin ]; then
        open -a Terminal "$here/update.command"
        return
    fi
    for terminal in xdg-terminal-exec x-terminal-emulator gnome-terminal konsole xterm; do
        command -v "$terminal" >/dev/null 2>&1 || continue
        case $terminal in
            xdg-terminal-exec) "$terminal" "$here/update.command" ;;
            gnome-terminal) "$terminal" -- "$here/update.command" ;;
            *) "$terminal" -e "$here/update.command" ;;
        esac
        return
    done
    "$here/update.command" >"$here/update.log" 2>&1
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
        update "$key"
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
