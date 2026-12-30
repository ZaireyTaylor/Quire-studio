#!/usr/bin/env python3
"""macOS release builder for Quire Studio (public edition only).

Produces QuireStudio-macOS-<arch>.zip containing QuireStudio.app with bundled
dicts, assets, spellchecker en.json.gz, and pypandoc_binary.
Never bundles QuirePersonal, personal_overlay.json, sardinia_map, or plasmoid.
"""

import datetime
import json
import os
import platform
import plistlib
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUNDLE_ID = "io.github.zaireytaylor.quirestudio"
EXCLUDED_MODULES = (
    "PySide6.QtNetwork",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtPdf",
    "PySide6.QtVirtualKeyboard",
    "sardinia_map",
)


def archive_name(arch="arm64"):
    return f"QuireStudio-macOS-{arch}.zip"


def detect_macos_arch(machine=None):
    raw = (machine or platform.machine() or "").strip().lower()
    if raw in ("arm64", "aarch64"):
        return "arm64"
    if raw in ("x86_64", "amd64"):
        return "x86_64"
    return raw or "arm64"


def build_pyinstaller_cmd(pyinstaller_exe, en_gz_path, icon_path, path_sep=None):
    sep = path_sep if path_sep is not None else ":"
    cmd = [
        pyinstaller_exe,
        "--noconfirm",
        "--onedir",
        "--windowed",
        "--name",
        "QuireStudio",
        "--icon",
        str(icon_path),
        "--osx-bundle-identifier",
        BUNDLE_ID,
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


def _update_info_plist(app_bundle, version):
    plist_path = os.path.join(app_bundle, "Contents", "Info.plist")
    if not os.path.isfile(plist_path):
        return
    with open(plist_path, "rb") as f:
        plist = plistlib.load(f)
    plist["CFBundleShortVersionString"] = version
    plist["CFBundleVersion"] = version
    plist["NSHighResolutionCapable"] = True
    with open(plist_path, "wb") as f:
        plistlib.dump(plist, f)


def _strip_personal_files(app_bundle):
    for dp, dns, fns in os.walk(app_bundle):
        for name in list(dns) + list(fns):
            if name == "personal_overlay.json" or name.startswith("sardinia_map") or name == "quire.plasmoid":
                fp = os.path.join(dp, name)
                if os.path.isdir(fp):
                    shutil.rmtree(fp, ignore_errors=True)
                    if name in dns:
                        dns.remove(name)
                else:
                    os.remove(fp)


def _prune_qt_plugins_and_translations(app_bundle):
    # Do not prune Qt*.framework binaries on macOS (Mach-O load commands / codesign safety)
    qt_root = os.path.join(app_bundle, "Contents", "Frameworks", "PySide6", "Qt")
    plugins_dir = os.path.join(qt_root, "plugins")
    for sub in ("qmltooling", "virtualkeyboard", "networkinformation", "tls", "sqldrivers"):
        target = os.path.join(plugins_dir, sub)
        if os.path.isdir(target):
            shutil.rmtree(target, ignore_errors=True)
    tr_dir = os.path.join(qt_root, "translations")
    if os.path.isdir(tr_dir):
        for fn in os.listdir(tr_dir):
            if fn.endswith(".qm") and "_en" not in fn:
                try:
                    os.remove(os.path.join(tr_dir, fn))
                except OSError:
                    pass


def _archive_app_bundle(app_bundle, out_zip):
    if os.path.exists(out_zip):
        os.remove(out_zip)
    if shutil.which("ditto"):
        subprocess.check_call(
            ["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", app_bundle, out_zip]
        )
        return
    parent = os.path.dirname(os.path.abspath(app_bundle))
    base = os.path.basename(app_bundle)
    subprocess.check_call(["zip", "-r", "-y", out_zip, base], cwd=parent)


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

    icon_path = os.path.join(ROOT, "assets", "quire-studio.icns")
    if not os.path.isfile(icon_path):
        subprocess.check_call([sys.executable, "-B", os.path.join(ROOT, "scripts", "generate_icons.py")])

    import spellchecker
    en_gz_path = os.path.join(os.path.dirname(spellchecker.__file__), "resources", "en.json.gz")
    if not os.path.isfile(en_gz_path):
        raise FileNotFoundError(f"Missing spellchecker resource: {en_gz_path}")

    pyinstaller_exe = shutil.which("pyinstaller") or os.path.join(
        os.path.dirname(sys.executable),
        "pyinstaller",
    )

    subprocess.check_call(build_pyinstaller_cmd(pyinstaller_exe, en_gz_path, icon_path))

    app_bundle = os.path.join(ROOT, "dist", "QuireStudio.app")
    if not os.path.isdir(app_bundle):
        raise FileNotFoundError(f"Expected macOS app bundle not found: {app_bundle}")

    _update_info_plist(app_bundle, version)
    _strip_personal_files(app_bundle)
    _prune_qt_plugins_and_translations(app_bundle)

    app_exe = os.path.join(app_bundle, "Contents", "MacOS", "QuireStudio")
    smoke_env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    subprocess.check_call([app_exe, "--smoke-test"], env=smoke_env)

    out_zip = os.path.join(ROOT, archive_name(detect_macos_arch()))
    _archive_app_bundle(app_bundle, out_zip)
    size_mb = os.path.getsize(out_zip) / (1024 * 1024)
    print(f"Built {size_mb:.1f} MB -> {out_zip}")


if __name__ == "__main__":
    main()
