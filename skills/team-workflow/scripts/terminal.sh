# Keep the interactive Codex command attached to its originating Terminal window.
if [ "${TERM_PROGRAM:-}" = Apple_Terminal ] && [ -t 0 ] &&
   [ -z "${CMUX_WORKSPACE_ID:-}${CMUX_SURFACE_ID:-}${ORCA_TERMINAL_HANDLE:-}${ORCA_AGENT_SESSION_ID:-}" ] &&
   ! alias codex >/dev/null 2>&1 && ! typeset -f codex >/dev/null 2>&1; then
    function codex {
        local arg
        for arg in "$@"; do
            case "$arg" in
                --no-daemon) command codex "$@"; return $? ;;
                --) break ;;
            esac
        done
        if command codex --help 2>/dev/null | grep -q -- '--no-daemon'; then
            command codex --no-daemon "$@"
        else
            command codex "$@"
        fi
    }
fi
