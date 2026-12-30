# Used by start.sh, update.sh, move.sh and setup-link.sh; not a program of its own.

# env_value <name> <.env file>: a setting's value, or nothing if it isn't set there.
env_value() {
    [ -f "$2" ] || return 0
    sed -n "s/^$1=//p" "$2" | tail -n 1 | tr -d '\r' |
        sed "s/^'\(.*\)'\$/\1/; s/^\"\(.*\)\"\$/\1/"
}

# data_path <.env file>: the folder of real exams, or nothing if it isn't chosen yet.
data_path() {
    found=$(env_value TRACE_DATA_PATH "$1")
    case $found in
        "~") found=$HOME ;;
        "~/"*) found=$HOME/${found#"~/"} ;;
    esac
    printf '%s' "$found"
}

# save_data_path <folder>: writes it into .env; the other settings stay.
save_data_path() {
    case $1 in
        *"'"*) quote='"' ;;
        *) quote="'" ;;
    esac
    settings=$(grep -v '^TRACE_DATA_PATH=' .env 2>/dev/null || true)
    printf "%s${settings:+\\n}TRACE_DATA_PATH=%s%s%s\n" "$settings" "$quote" "$1" "$quote" >.env
}

# Exams belong on this computer only, and a syncing program can damage the database.
in_cloud() {
    case $1 in
        *"/Mobile Documents"* | */CloudStorage* | *OneDrive* | *Dropbox* | *"Google Drive"* | *iCloud*) return 0 ;;
    esac
    $mac || return 1
    # iCloud can sync Desktop and Documents, which their paths don't show.
    case $1/ in
        "$HOME/Desktop/"*) setting=FXICloudDriveDesktop ;;
        "$HOME/Documents/"*) setting=FXICloudDriveDocuments ;;
        *) return 1 ;;
    esac
    [ "$(defaults read com.apple.finder "$setting" 2>/dev/null)" = 1 ]
}

# has_files <folder>: hidden files count too, except the one Finder makes by itself.
has_files() {
    ls -A "$1" | grep -qvx "\.DS_Store"
}

# own_folder <chosen folder>: the one to use. Not between other files: a folder that has some
# gets one of TRACE's own in it.
own_folder() {
    if [ -d "$1" ] && [ ! -f "$1/db.sqlite" ] && has_files "$1"; then
        printf '%s' "$1/TRACE-data"
    else
        printf '%s' "$1"
    fi
}

mac=false
[ "$(uname)" = Darwin ] && mac=true
language=${LANG:-}
$mac && language=$(defaults read -g AppleLocale 2>/dev/null || true)

# text <English> <German>
text() {
    case $language in
        de*) printf '%s' "$2" ;;
        *) printf '%s' "$1" ;;
    esac
}
say() {
    printf '\n%s\n' "$(text "$1" "$2")"
}
fail() {
    say "$1" "$2" >&2
    exit 1
}

# choose_folder <question>: prints the chosen folder, or nothing when cancelled.
choose_folder() {
    if $mac; then
        answer=$(osascript -e 'on run argv' -e 'POSIX path of (choose folder with prompt (item 1 of argv))' \
            -e 'end run' "$1") || true
    else
        printf '\n%s ' "$1" >&2
        read -r answer || true
        case $answer in
            "~/"*) answer=$HOME/${answer#"~/"} ;;
            "" | /*) ;;
            *) answer=$HOME/$answer ;;
        esac
    fi
    printf '%s' "${answer%/}"
}
