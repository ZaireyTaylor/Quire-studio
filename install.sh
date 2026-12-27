#!/usr/bin/env bash
set -e
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
rm -rf "$DIR/.venv"
if ! python3 -m venv "$DIR/.venv"; then
  echo "Error: python3-venv is missing or failed. On Debian/Ubuntu run: sudo apt install python3-venv" >&2
  exit 1
fi
"$DIR/.venv/bin/pip" install --upgrade pip -r "$DIR/requirements.txt"
mkdir -p "$HOME/.local/share/applications" "$HOME/.local/share/icons/hicolor/scalable/apps"
cp "$DIR/assets/quire.svg" "$HOME/.local/share/icons/hicolor/scalable/apps/quire.svg"
cat > "$HOME/.local/share/applications/quire.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Quire Personal
GenericName=Novel Writing Studio
Comment=Distraction-free novel editor with Arc tracking and word goals
Exec=$DIR/launch.sh
Icon=quire
Terminal=false
Categories=Office;WordProcessor;
StartupWMClass=QuirePersonal
EOF
update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true
gtk-update-icon-cache -q -t "$HOME/.local/share/icons/hicolor" 2>/dev/null || true
echo "Done! Quire Personal is ready in your app menu."
