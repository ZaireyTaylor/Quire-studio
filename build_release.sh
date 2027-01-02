#!/usr/bin/env bash
set -e
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

# Normalize host Linux architecture (x86_64 / aarch64)
RAW_ARCH="$(uname -m)"
case "$RAW_ARCH" in
  amd64|x86_64) HOST_ARCH="x86_64" ;;
  arm64|aarch64) HOST_ARCH="aarch64" ;;
  *) HOST_ARCH="$RAW_ARCH" ;;
esac

# Stamp build version/date from VERSION into build_info.json, plasmoid metadata, plugin manifest & default personal edition_config.json
"$DIR/.venv/bin/python" -c '
import datetime, json, os
with open("VERSION", "r", encoding="utf-8") as vf:
    ver = vf.read().strip()
info = {"version": ver, "build_date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M")}
with open("build_info.json", "w", encoding="utf-8") as f:
    json.dump(info, f, indent=2)
with open("edition_config.json", "w", encoding="utf-8") as f:
    json.dump({"edition": "personal"}, f, indent=2)
meta_p = os.path.join("plasmoid_build", "metadata.json")
if os.path.isfile(meta_p):
    with open(meta_p, "r", encoding="utf-8") as f:
        meta = json.load(f)
    meta.setdefault("KPlugin", {})["Version"] = ver
    with open(meta_p, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=4)
        f.write("\n")
plug_p = os.path.join(".agents", "plugins", "quire", "plugin.json")
if os.path.isfile(plug_p):
    with open(plug_p, "r", encoding="utf-8") as f:
        plug = json.load(f)
    plug["version"] = ver
    with open(plug_p, "w", encoding="utf-8") as f:
        json.dump(plug, f, indent=2)
        f.write("\n")
'

# Rebuild KDE Plasma 6 plasmoid from source (using Python zipfile for portability)
"$DIR/.venv/bin/python" -c '
import os, zipfile
src = "plasmoid_build"
with zipfile.ZipFile("quire.plasmoid", "w", zipfile.ZIP_DEFLATED) as z:
    for dp, _, fns in os.walk(src):
        for fn in sorted(fns):
            fp = os.path.join(dp, fn)
            z.write(fp, os.path.relpath(fp, src))
'

# Bundle only en.json.gz from spellchecker instead of all 12 language packs
EN_GZ="$("$DIR/.venv/bin/python" -c 'import os, spellchecker; print(os.path.join(os.path.dirname(spellchecker.__file__), "resources", "en.json.gz"))')"

EXTRA_OVERLAY=()
if [ -f "personal_overlay.json" ]; then
  EXTRA_OVERLAY=(--add-data "personal_overlay.json:.")
fi

APP_ARGS=(
  --noconfirm --onedir --windowed
  --add-data "dicts:dicts"
  --add-data "assets:assets"
  --add-data "build_info.json:."
  --add-data "edition_config.json:."
  --add-data "CHANGELOG.md:."
  --add-data "$EN_GZ:spellchecker/resources"
  --exclude-module PySide6.QtQml
  --exclude-module PySide6.QtQuick
  --exclude-module PySide6.QtPdf
  --exclude-module PySide6.QtVirtualKeyboard
  --collect-all pypandoc
)
"$DIR/.venv/bin/pyinstaller" "${APP_ARGS[@]}" "${EXTRA_OVERLAY[@]}" --name QuirePersonal main.py

# The public executable is built separately: modules are compiled into the executable
# itself, so private ones can't be removed from a copy of the personal build.
"$DIR/.venv/bin/pyinstaller" "${APP_ARGS[@]}" --exclude-module sardinia_map \
  --distpath build/public_dist --name QuireStudio main.py

"$DIR/.venv/bin/pyinstaller" --noconfirm --onedir --windowed \
  --name QuirePersonalWidget \
  --exclude-module PySide6.QtNetwork \
  --exclude-module PySide6.QtQml \
  --exclude-module PySide6.QtQuick \
  --exclude-module PySide6.QtPdf \
  --exclude-module PySide6.QtVirtualKeyboard \
  widget.py

cp -r dist/QuirePersonalWidget/_internal/* dist/QuirePersonal/_internal/
cp dist/QuirePersonalWidget/QuirePersonalWidget dist/QuirePersonal/
# tracker.py runs under the system Python for the Plasma widget, so ship what it imports
cp tracker.py edition.py formatting.py focus_state.py quire.plasmoid dist/QuirePersonal/
cp dist/QuirePersonal/_internal/edition_config.json dist/QuirePersonal/
rm -rf dist/QuirePersonalWidget

# Zero-risk Qt pruning: remove unused QML/Quick/Pdf/VirtualKeyboard libs (keep QtNetwork for single-instance QLocalServer), unused plugins, and non-English translations
QT_DIR="dist/QuirePersonal/_internal/PySide6/Qt"
rm -f "$QT_DIR"/lib/libQt6Quick*.so* "$QT_DIR"/lib/libQt6Qml*.so* \
      "$QT_DIR"/lib/libQt6Pdf*.so* \
      "$QT_DIR"/lib/libQt6VirtualKeyboard*.so*
rm -rf "$QT_DIR"/plugins/egldeviceintegrations "$QT_DIR"/plugins/qmltooling \
       "$QT_DIR"/plugins/virtualkeyboard "$QT_DIR"/plugins/networkinformation \
       "$QT_DIR"/plugins/tls "$QT_DIR"/plugins/sqldrivers
if [ -d "$QT_DIR/translations" ]; then
  find "$QT_DIR/translations" -type f -name '*.qm' ! -name '*_en*.qm' -delete
fi
find dist/QuirePersonal/_internal -maxdepth 1 -xtype l -delete

cat << 'MENU' > dist/QuirePersonal/install_menu.sh
#!/usr/bin/env bash
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
mkdir -p "$HOME/.local/share/applications" "$HOME/.config/autostart" "$HOME/.local/share/icons/hicolor/scalable/apps" "$HOME/.local/bin"
printf '%s' "$APP_DIR" > "$HOME/.config/quire_path"
ln -sf "$APP_DIR/QuirePersonal" "$HOME/.local/bin/quire-personal"
if [ -f "$APP_DIR/_internal/assets/quire.svg" ]; then
  cp "$APP_DIR/_internal/assets/quire.svg" "$HOME/.local/share/icons/hicolor/scalable/apps/quire.svg"
fi

cat > "$HOME/.local/share/applications/quire.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Quire Personal
GenericName=Novel Writing Studio
Comment=Distraction-free novel editor with Arc tracking and word goals
Exec=$HOME/.local/bin/quire-personal
Icon=quire
Terminal=false
Categories=Office;WordProcessor;
StartupWMClass=QuirePersonal
DESKTOP

rm -f "$HOME/.config/autostart/quire-widget.desktop" "$HOME/.config/autostart/quire-studio-widget.desktop" "$HOME/.config/autostart/quire-public-widget.desktop" "$HOME/.config/autostart/scriptorium-widget.desktop" "$HOME/.config/autostart/scriptorium-public-widget.desktop"
rm -f "$HOME/.local/share/applications/scriptorium.desktop" "$HOME/.local/share/applications/scriptorium-widget.desktop"
if command -v kpackagetool6 >/dev/null 2>&1 && [[ "${XDG_CURRENT_DESKTOP:-}" == *KDE* ]]; then
  kpackagetool6 -t Plasma/Applet -r org.scriptorium.stats 2>/dev/null || true
  kpackagetool6 -t Plasma/Applet -u "$APP_DIR/quire.plasmoid" 2>/dev/null || kpackagetool6 -t Plasma/Applet -i "$APP_DIR/quire.plasmoid"
  echo "Installed Quire Personal + KDE Plasma Desktop Widget!"
else
  cat > "$HOME/.local/share/applications/quire-widget.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Quire Personal Stats Widget
GenericName=Writing Goal Widget
Comment=Live desktop progress widget for Quire Personal
Exec=$APP_DIR/QuirePersonalWidget
Icon=quire
Terminal=false
Categories=Office;Utility;
DESKTOP
  echo "Installed Quire Personal + Desktop Stats Widget (launch from Applications menu)!"
fi
update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true
gtk-update-icon-cache -q -t "$HOME/.local/share/icons/hicolor" 2>/dev/null || true
if command -v kbuildsycoca6 >/dev/null 2>&1; then
  kbuildsycoca6 --noincremental >/dev/null 2>&1 || true
fi
MENU

chmod +x dist/QuirePersonal/install_menu.sh
tar -czf "QuirePersonal-Linux-${HOST_ARCH}.tar.gz" -C dist QuirePersonal
echo "Built $(du -h "QuirePersonal-Linux-${HOST_ARCH}.tar.gz" | cut -f1) -> $DIR/QuirePersonal-Linux-${HOST_ARCH}.tar.gz"

# Build unpersonalized Quire Studio edition in parallel from the same bundle
rm -rf dist/QuireStudio
cp -a dist/QuirePersonal dist/QuireStudio
rm -f dist/QuireStudio/QuirePersonal dist/QuireStudio/quire.plasmoid dist/QuireStudio/_internal/personal_overlay.json dist/QuireStudio/_internal/sardinia_map*
printf '{\n  "edition": "public"\n}\n' > dist/QuireStudio/_internal/edition_config.json
cp dist/QuireStudio/_internal/edition_config.json dist/QuireStudio/
cp build/public_dist/QuireStudio/QuireStudio dist/QuireStudio/QuireStudio
mv dist/QuireStudio/QuirePersonalWidget dist/QuireStudio/QuireStudioWidget

cat << 'PUBMENU' > dist/QuireStudio/install_menu.sh
#!/usr/bin/env bash
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
mkdir -p "$HOME/.local/share/applications" "$HOME/.config/autostart" "$HOME/.local/share/icons/hicolor/scalable/apps" "$HOME/.local/bin"
printf '%s' "$APP_DIR" > "$HOME/.config/quire-studio_path"
ln -sf "$APP_DIR/QuireStudio" "$HOME/.local/bin/quire-studio"
if [ -f "$APP_DIR/_internal/assets/quire-studio.svg" ]; then
  cp "$APP_DIR/_internal/assets/quire-studio.svg" "$HOME/.local/share/icons/hicolor/scalable/apps/quire-studio.svg"
elif [ -f "$APP_DIR/_internal/assets/quire.svg" ]; then
  cp "$APP_DIR/_internal/assets/quire.svg" "$HOME/.local/share/icons/hicolor/scalable/apps/quire-studio.svg"
fi

cat > "$HOME/.local/share/applications/quire-studio.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Quire Studio
GenericName=Writing Studio
Comment=Distraction-free writing studio for novels, coursework, campaigns, and journaling
Exec=$HOME/.local/bin/quire-studio
Icon=quire-studio
Terminal=false
Categories=Office;WordProcessor;
StartupWMClass=QuireStudio
DESKTOP

rm -f "$HOME/.config/autostart/quire-studio-widget.desktop" "$HOME/.config/autostart/quire-public-widget.desktop" "$HOME/.config/autostart/scriptorium-public-widget.desktop"
rm -f "$HOME/.local/share/applications/scriptorium-public.desktop" "$HOME/.local/share/applications/scriptorium-public-widget.desktop" "$HOME/.local/share/applications/quire-public.desktop" "$HOME/.local/share/applications/quire-public-widget.desktop"
if command -v kpackagetool6 >/dev/null 2>&1 && [[ "${XDG_CURRENT_DESKTOP:-}" == *KDE* ]]; then
  echo "Installed Quire Studio!"
else
  cat > "$HOME/.local/share/applications/quire-studio-widget.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Quire Studio Stats Widget
GenericName=Writing Goal Widget
Comment=Live desktop progress widget for Quire Studio
Exec=$APP_DIR/QuireStudioWidget
Icon=quire-studio
Terminal=false
Categories=Office;Utility;
DESKTOP
  echo "Installed Quire Studio + desktop stats widget!"
fi
update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true
gtk-update-icon-cache -q -t "$HOME/.local/share/icons/hicolor" 2>/dev/null || true
if command -v kbuildsycoca6 >/dev/null 2>&1; then
  kbuildsycoca6 --noincremental >/dev/null 2>&1 || true
fi
PUBMENU

chmod +x dist/QuireStudio/install_menu.sh
"$DIR/.venv/bin/python" -B scripts/release_check.py --bundle dist/QuireStudio
QT_QPA_PLATFORM=offscreen ./dist/QuirePersonal/QuirePersonal --smoke-test
QT_QPA_PLATFORM=offscreen ./dist/QuireStudio/QuireStudio --smoke-test
tar -czf "QuireStudio-Linux-${HOST_ARCH}.tar.gz" -C dist QuireStudio
echo "Built $(du -h "QuireStudio-Linux-${HOST_ARCH}.tar.gz" | cut -f1) -> $DIR/QuireStudio-Linux-${HOST_ARCH}.tar.gz"

_build_appimage() {
  local dist_dir="$1" bin_name="$2" app_label="$3" icon_name="$4" out_appimage="$5"
  local tool="${APPIMAGETOOL:-$(command -v appimagetool || true)}"
  if [ -z "$tool" ]; then
    return 1
  fi
  local appdir
  appdir="$(mktemp -d "${TMPDIR:-/tmp}/appdir.XXXXXX")"
  cp -a "$dist_dir/." "$appdir/"
  cat > "$appdir/AppRun" <<APPRUN
#!/usr/bin/env bash
HERE="\$(dirname "\$(readlink -f "\$0")")"
exec "\$HERE/$bin_name" "\$@"
APPRUN
  chmod +x "$appdir/AppRun"
  if [ -f "$dist_dir/_internal/assets/${icon_name}.svg" ]; then
    cp "$dist_dir/_internal/assets/${icon_name}.svg" "$appdir/${icon_name}.svg"
  elif [ -f "$dist_dir/_internal/assets/quire.svg" ]; then
    cp "$dist_dir/_internal/assets/quire.svg" "$appdir/${icon_name}.svg"
  fi
  cat > "$appdir/${bin_name}.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=$app_label
GenericName=Writing Studio
Comment=Offline Markdown writing studio
Exec=$bin_name
Icon=$icon_name
Terminal=false
Categories=Office;WordProcessor;
StartupWMClass=$bin_name
DESKTOP
  # appimagetool wants a PNG .DirIcon and AppStream metadata matching the component ID and desktop file
  QT_QPA_PLATFORM=offscreen "$DIR/.venv/bin/python" -B scripts/appimage_metadata.py \
    "$appdir" "$bin_name" "$app_label" "$appdir/${icon_name}.svg"
  ARCH="$HOST_ARCH" "$tool" "$appdir" "$out_appimage"
  rm -rf "$appdir"
  chmod +x "$out_appimage"
  echo "Built $(du -h "$out_appimage" | cut -f1) -> $DIR/$out_appimage"
}

if [ -n "${APPIMAGETOOL:-$(command -v appimagetool || true)}" ]; then
  _build_appimage "dist/QuirePersonal" "QuirePersonal" "Quire Personal" "quire" "QuirePersonal-Linux-${HOST_ARCH}.AppImage"
  _build_appimage "dist/QuireStudio" "QuireStudio" "Quire Studio" "quire-studio" "QuireStudio-Linux-${HOST_ARCH}.AppImage"
else
  echo "Note: appimagetool not found on PATH; skipping .AppImage generation (tar.gz archives are ready)."
fi
HOST_GLIBC="$(ldd --version 2>/dev/null | head -n 1 | grep -oE '[0-9]+\.[0-9]+$' || true)"
if [ -n "$HOST_GLIBC" ]; then
  echo "Built against host glibc ${HOST_GLIBC}. For universal older-distro releases (Ubuntu/Debian/Mint), tag v* to build via GitHub Actions (glibc 2.35, x86_64 + aarch64) or run archive/build_universal_linux.sh."
fi
