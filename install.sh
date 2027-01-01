#!/usr/bin/env bash
# Installer for towel (formerly llm-agent-framework).
#
# Uses the local checkout in place when run from one, otherwise clones to
# $TOWEL_HOME (default ~/.towel), and installs the `towel` shell function in
# your zsh/bash rc file. Replaces both legacy `# >>> llm-agent-framework >>>`
# and existing `# >>> towel >>>` managed blocks.
#
# Usage:
#   ./install.sh
#   TOWEL_REPO_URL=<url> bash install.sh
set -euo pipefail

INSTALL_DIR="${TOWEL_HOME:-$HOME/.towel}"
REPO_URL="${TOWEL_REPO_URL:-}"

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ -f "$script_dir/towel.py" ]; then
    INSTALL_DIR="$script_dir"
elif [ -f "$INSTALL_DIR/towel.py" ]; then
    :
elif [ -n "$REPO_URL" ]; then
    git clone "$REPO_URL" "$INSTALL_DIR"
else
    echo "error: towel.py not found." >&2
    echo "Run install.sh from a checkout, or set TOWEL_REPO_URL to clone one." >&2
    exit 1
fi

case "${SHELL##*/}" in
    zsh) rc_file="${ZDOTDIR:-$HOME}/.zshrc" ;;
    *)   rc_file="$HOME/.bashrc" ;;
esac
rc_file="${TOWEL_RC_FILE:-$rc_file}"

strip_block() {
    local file="$1" b="$2" e="$3"
    if grep -qF "$b" "$file"; then
        local tmp
        tmp="$(mktemp)"
        awk -v b="$b" -v e="$e" '
            $0 == b {skip=1; next}
            $0 == e {skip=0; next}
            !skip
        ' "$file" >"$tmp"
        mv "$tmp" "$file"
    fi
}

touch "$rc_file"
strip_block "$rc_file" "# >>> llm-agent-framework >>>" "# <<< llm-agent-framework <<<"
strip_block "$rc_file" "# >>> towel >>>" "# <<< towel <<<"

block="# >>> towel >>>
export TOWEL_HOME=\"$INSTALL_DIR\"
towel() {
    if git -C \"\$TOWEL_HOME\" remote get-url origin >/dev/null 2>&1; then
        git -C \"\$TOWEL_HOME\" pull --ff-only --quiet \\
            || echo \"towel: git pull failed, using local copy\" >&2
    fi
    python3 \"\$TOWEL_HOME/towel.py\" \"\$@\"
}
# <<< towel <<<"

printf '\n%s\n' "$block" >>"$rc_file"

echo "installed: towel -> $INSTALL_DIR/towel.py"
echo "rc file:   $rc_file"
echo "Open a new shell or run: source $rc_file"
echo "Then run \`towel\` in your project root."
