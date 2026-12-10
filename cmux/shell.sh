# Loaded by interactive zsh/bash terminals. Plain commands elsewhere are untouched.
if [ -n "${CMUX_WORKSPACE_ID:-}" ] && [ -n "${CMUX_SURFACE_ID:-}" ] &&
   [ -t 0 ] && [ -t 1 ] && [ -t 2 ]; then
    if command -v codex >/dev/null 2>&1; then
        function codex {
            "$HOME/.local/share/codex-gemini-config/cmux/codex-cmux" "$@"
        }
    fi
    if command -v agy >/dev/null 2>&1; then
        function agy {
            "$HOME/.local/share/codex-gemini-config/cmux/agy-cmux" "$@"
        }
    fi
    if command -v claude >/dev/null 2>&1; then
        function claude {
            "$HOME/.local/share/codex-gemini-config/cmux/claude-cmux" "$@"
        }
    fi
fi
