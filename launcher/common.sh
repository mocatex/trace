# Used by start.sh, update.sh and setup-link.sh; not a program of its own.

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
