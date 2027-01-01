#!/usr/bin/env python3
"""Windows release builder for Quire Studio (public edition only).

Produces QuireStudio-Windows-<arch>.zip containing the standalone onedir bundle
plus QuireStudioWidget.exe, tracker.py, dicts, assets, and bundled pypandoc.
Never bundles QuirePersonal, personal_overlay.json, sardinia_map, or plasmoid.
"""

import datetime
import fnmatch
import json
import os
import platform
import shutil
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXCLUDED_MODULES = (
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtPdf",
    "PySide6.QtVirtualKeyboard",
    "sardinia_map",
)


def archive_name(arch="x86_64"):
    return f"QuireStudio-Windows-{arch}.zip"


def detect_windows_arch(machine=None):
    raw = (machine or platform.machine() or "").strip().lower()
    if raw in ("x86_64", "amd64"):
        return "x86_64"
    if raw in ("aarch64", "arm64"):
        return "arm64"
    return raw or "x86_64"


def build_pyinstaller_cmd(pyinstaller_exe, en_gz_path, icon_path, path_sep=None):
    sep = path_sep if path_sep is not None else os.pathsep
    cmd = [
        pyinstaller_exe,
        "--noconfirm",
        "--onedir",
        "--windowed",
        "--name",
        "QuireStudio",
        "--icon",
        str(icon_path),
        "--add-data",
        f"dicts{sep}dicts",
        "--add-data",
        f"assets{sep}assets",
        "--add-data",
        f"build_info.json{sep}.",
        "--add-data",
        f"edition_config.json{sep}.",
        "--add-data",
        f"CHANGELOG.md{sep}.",
        "--add-data",
        f"{en_gz_path}{sep}spellchecker/resources",
    ]
    for mod in EXCLUDED_MODULES:
        cmd.extend(["--exclude-module", mod])
    cmd.extend(["--collect-all", "pypandoc", "--collect-all", "pypandoc_binary", "main.py"])
    return cmd


def build_widget_pyinstaller_cmd(pyinstaller_exe, icon_path):
    cmd = [
        pyinstaller_exe,
        "--noconfirm",
        "--onedir",
        "--windowed",
        "--name",
        "QuireStudioWidget",
        "--icon",
        str(icon_path),
    ]
    for mod in EXCLUDED_MODULES:
        cmd.extend(["--exclude-module", mod])
    cmd.append("widget.py")
    return cmd


def _prune_qt_bundle(dist_dir):
    qt_dir = os.path.join(dist_dir, "_internal", "PySide6", "Qt")
    bin_dir = os.path.join(qt_dir, "bin")
    dll_patterns = (
        "Qt6Quick*.dll",
        "Qt6Qml*.dll",
        "Qt6Pdf*.dll",
        "Qt6VirtualKeyboard*.dll",
    )
    if os.path.isdir(bin_dir):
        for fn in os.listdir(bin_dir):
            if any(fnmatch.fnmatch(fn, pat) for pat in dll_patterns):
                try:
                    os.remove(os.path.join(bin_dir, fn))
                except OSError:
                    pass
    plugins_dir = os.path.join(qt_dir, "plugins")
    for sub in ("qmltooling", "virtualkeyboard", "networkinformation", "tls", "sqldrivers"):
        target = os.path.join(plugins_dir, sub)
        if os.path.isdir(target):
            shutil.rmtree(target, ignore_errors=True)
    tr_dir = os.path.join(qt_dir, "translations")
    if os.path.isdir(tr_dir):
        for fn in os.listdir(tr_dir):
            if fn.endswith(".qm") and "_en" not in fn:
                try:
                    os.remove(os.path.join(tr_dir, fn))
                except OSError:
                    pass


def _strip_personal_files(dist_dir):
    internal = os.path.join(dist_dir, "_internal")
    for target_dir in (dist_dir, internal):
        if not os.path.isdir(target_dir):
            continue
        for fn in os.listdir(target_dir):
            if fn == "personal_overlay.json" or fn.startswith("sardinia_map") or fn == "quire.plasmoid":
                fp = os.path.join(target_dir, fn)
                if os.path.isdir(fp):
                    shutil.rmtree(fp, ignore_errors=True)
                else:
                    os.remove(fp)


def _zip_dist(dist_dir, out_zip):
    parent = os.path.dirname(os.path.abspath(dist_dir))
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for dp, _dns, fns in os.walk(dist_dir):
            for fn in sorted(fns):
                fp = os.path.join(dp, fn)
                arc = os.path.relpath(fp, parent)
                zf.write(fp, arc)


def main():
    os.chdir(ROOT)
    version = open(os.path.join(ROOT, "VERSION"), "r", encoding="utf-8").read().strip()
    with open(os.path.join(ROOT, "build_info.json"), "w", encoding="utf-8") as f:
        json.dump(
            {"version": version, "build_date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M")},
            f,
            indent=2,
        )
    with open(os.path.join(ROOT, "edition_config.json"), "w", encoding="utf-8") as f:
        json.dump({"edition": "public"}, f, indent=2)

    icon_path = os.path.join(ROOT, "assets", "quire-studio.ico")
    if not os.path.isfile(icon_path):
        subprocess.check_call([sys.executable, "-B", os.path.join(ROOT, "scripts", "generate_icons.py")])

    import spellchecker
    en_gz_path = os.path.join(os.path.dirname(spellchecker.__file__), "resources", "en.json.gz")
    if not os.path.isfile(en_gz_path):
        raise FileNotFoundError(f"Missing spellchecker resource: {en_gz_path}")

    pyinstaller_exe = shutil.which("pyinstaller") or os.path.join(
        os.path.dirname(sys.executable),
        "pyinstaller.exe" if sys.platform.startswith("win") else "pyinstaller",
    )

    subprocess.check_call(build_pyinstaller_cmd(pyinstaller_exe, en_gz_path, icon_path))
    subprocess.check_call(build_widget_pyinstaller_cmd(pyinstaller_exe, icon_path))

    app_dist = os.path.join(ROOT, "dist", "QuireStudio")
    wid_dist = os.path.join(ROOT, "dist", "QuireStudioWidget")
    wid_internal = os.path.join(wid_dist, "_internal")
    if os.path.isdir(wid_internal):
        shutil.copytree(wid_internal, os.path.join(app_dist, "_internal"), dirs_exist_ok=True)
    wid_exe_name = "QuireStudioWidget.exe" if sys.platform.startswith("win") else "QuireStudioWidget"
    wid_exe_src = os.path.join(wid_dist, wid_exe_name)
    if os.path.isfile(wid_exe_src):
        shutil.copy2(wid_exe_src, os.path.join(app_dist, wid_exe_name))
    # tracker.py plus the modules it imports, so it can be run on its own
    for name in ("tracker.py", "edition.py", "formatting.py", "focus_state.py"):
        shutil.copy2(os.path.join(ROOT, name), os.path.join(app_dist, name))
    shutil.rmtree(wid_dist, ignore_errors=True)

    _strip_personal_files(app_dist)
    _prune_qt_bundle(app_dist)

    app_exe = os.path.join(
        app_dist,
        "QuireStudio.exe" if sys.platform.startswith("win") else "QuireStudio",
    )
    smoke_env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    subprocess.check_call([app_exe, "--smoke-test"], env=smoke_env)

    out_zip = os.path.join(ROOT, archive_name(detect_windows_arch()))
    if os.path.exists(out_zip):
        os.remove(out_zip)
    _zip_dist(app_dist, out_zip)
    size_mb = os.path.getsize(out_zip) / (1024 * 1024)
    print(f"Built {size_mb:.1f} MB -> {out_zip}")


if __name__ == "__main__":
    main()
