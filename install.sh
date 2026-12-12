#!/bin/sh
# MetaClean installer — https://github.com/bangdodonbotak-art/metaclean
#
# Installs the `metaclean` command (single-file Python, stdlib only for the
# CLI) into ~/.local/bin. No sudo, no dependencies, idempotent: re-running
# simply updates to the latest version.
#
#   curl -fsSL https://raw.githubusercontent.com/bangdodonbotak-art/metaclean/main/install.sh | sh
#
# NOTE: the one-liner above works once the repository is public. While the
# repo is private, clone it and run `./install.sh` from inside the clone —
# the script then installs the local metaclean.py instead of downloading.
#
# Override the install location with METACLEAN_INSTALL_DIR=/some/dir.

set -eu

REPO_RAW="https://raw.githubusercontent.com/bangdodonbotak-art/metaclean/main"
INSTALL_DIR="${METACLEAN_INSTALL_DIR:-$HOME/.local/bin}"
TARGET="$INSTALL_DIR/metaclean"

# --- prerequisites -----------------------------------------------------------
if ! command -v python3 >/dev/null 2>&1; then
    echo "error: python3 not found. Install Python 3 first (https://www.python.org/downloads/)." >&2
    exit 1
fi

mkdir -p "$INSTALL_DIR"

# --- obtain metaclean.py -----------------------------------------------------
# Local mode: running from inside a clone (script dir or cwd has metaclean.py).
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" 2>/dev/null && pwd || echo "")
LOCAL_SRC=""
if [ -n "$SCRIPT_DIR" ] && [ -f "$SCRIPT_DIR/metaclean.py" ]; then
    LOCAL_SRC="$SCRIPT_DIR/metaclean.py"
elif [ -f "./metaclean.py" ]; then
    LOCAL_SRC="./metaclean.py"
fi

TMP_FILE=$(mktemp "${TMPDIR:-/tmp}/metaclean.XXXXXX")
trap 'rm -f "$TMP_FILE"' EXIT INT TERM

if [ -n "$LOCAL_SRC" ]; then
    echo "Installing MetaClean from local file: $LOCAL_SRC"
    cp "$LOCAL_SRC" "$TMP_FILE"
else
    echo "Downloading MetaClean from $REPO_RAW/metaclean.py ..."
    if command -v curl >/dev/null 2>&1; then
        curl -fsSL "$REPO_RAW/metaclean.py" -o "$TMP_FILE"
    elif command -v wget >/dev/null 2>&1; then
        wget -qO "$TMP_FILE" "$REPO_RAW/metaclean.py"
    else
        echo "error: need curl or wget to download MetaClean." >&2
        exit 1
    fi
fi

# Sanity check: refuse to install something that isn't MetaClean.
if ! grep -q "MetaClean" "$TMP_FILE" || ! head -1 "$TMP_FILE" | grep -q "python3"; then
    echo "error: downloaded file does not look like metaclean.py — aborting." >&2
    exit 1
fi

# --- install -----------------------------------------------------------------
mv "$TMP_FILE" "$TARGET"
trap - EXIT INT TERM
chmod +x "$TARGET"

VERSION=$("$TARGET" --version 2>/dev/null || echo "metaclean (version check failed)")
echo "✓ Installed: $TARGET"
echo "  $VERSION"

# --- PATH check --------------------------------------------------------------
case ":$PATH:" in
    *":$INSTALL_DIR:"*)
        echo ""
        echo "Try it:"
        echo "  metaclean scan photo.jpg video.mp4"
        echo "  metaclean clean photo.jpg"
        echo "  metaclean            # desktop GUI (needs Tkinter + display)"
        ;;
    *)
        echo ""
        echo "⚠ $INSTALL_DIR is not in your PATH yet. Add it:"
        echo ""
        echo "  echo 'export PATH=\"$INSTALL_DIR:\$PATH\"' >> ~/.bashrc   # bash"
        echo "  echo 'export PATH=\"$INSTALL_DIR:\$PATH\"' >> ~/.zshrc    # zsh"
        echo ""
        echo "Then restart your terminal (or run: export PATH=\"$INSTALL_DIR:\$PATH\")"
        echo "and try:  metaclean --help"
        ;;
esac
