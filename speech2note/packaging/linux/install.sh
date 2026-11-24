#!/usr/bin/env sh
# Installs a launcher for the Speech2Note desktop app into ~/.local/share/applications.
# Usage: packaging/linux/install.sh [/path/to/speech2note-gui]
# Without an argument it uses `speech2note-gui` found on PATH (e.g. from a venv).
set -eu

here="$(cd "$(dirname "$0")" && pwd)"
exec_path="${1:-$(command -v speech2note-gui || true)}"
if [ -z "$exec_path" ]; then
    echo "speech2note-gui not found; pass its full path as the first argument." >&2
    exit 1
fi
target="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$target"
sed "s|@EXEC@|$exec_path|" "$here/speech2note.desktop" > "$target/speech2note.desktop"
echo "Installed launcher: $target/speech2note.desktop"
