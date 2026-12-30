# Used by start.sh and setup-link.sh: `data_path <.env file>` prints the folder of real exams,
# TRACE_DATA_PATH from .env, or nothing if it isn't set there.
data_path() {
    [ -f "$1" ] || return 0
    found=$(sed -n 's/^TRACE_DATA_PATH=//p' "$1" | tail -n 1 | tr -d '\r' |
        sed "s/^'\(.*\)'\$/\1/; s/^\"\(.*\)\"\$/\1/")
    case $found in
        "~") found=$HOME ;;
        "~/"*) found=$HOME/${found#"~/"} ;;
    esac
    printf '%s' "$found"
}
