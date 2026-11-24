#!/usr/bin/env sh
# Packs the PyInstaller one-folder build (models included) with the launcher installer into a .tar.gz.
# Usage (from speech2note/): packaging/linux/make_tarball.sh [version]   -> dist/Speech2Note-<version>-linux-x86_64.tar.gz
set -eu

here="$(cd "$(dirname "$0")" && pwd)"
root="$(cd "$here/../.." && pwd)"
version="${1:-dev}"
name="Speech2Note-$version-linux-$(uname -m)"
stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT

mkdir -p "$stage/$name"
cp -a "$root/dist/speech2note-gui/." "$stage/$name/app"
cp "$here/install.sh" "$here/speech2note.desktop" "$root/packaging/THIRD_PARTY_NOTICES.md" "$stage/$name/"
cat > "$stage/$name/README.txt" <<'TXT'
Speech2Note (offline, Whisper small and speaker models included)
Run:      ./app/speech2note-gui
Launcher: ./install.sh "$(pwd)/app/speech2note-gui"   (adds it to the applications menu)
TXT
tar -C "$stage" -czf "$root/dist/$name.tar.gz" "$name"
echo "Created dist/$name.tar.gz"
