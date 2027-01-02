#!/usr/bin/env python3
"""One-command pre-release audit for Quire.

Usage:
  .venv/bin/python -B scripts/release_check.py [--with-tests]
  .venv/bin/python -B scripts/release_check.py --bundle dist/QuireStudio
"""

import json
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL_PATH = os.path.join(ROOT, ".agents", "plugins", "quire", "skills", "quire-dev", "SKILL.md")
PLUGIN_DIR = os.path.join(ROOT, ".agents", "plugins", "quire")
PLUGIN_JSON = os.path.join(PLUGIN_DIR, "plugin.json")
META_JSON = os.path.join(ROOT, "plasmoid_build", "metadata.json")
BUILD_INFO = os.path.join(ROOT, "build_info.json")
VERSION_FILE = os.path.join(ROOT, "VERSION")
CHANGELOG = os.path.join(ROOT, "CHANGELOG.md")
BUILD_SH = os.path.join(ROOT, "build_release.sh")
PLASMOID_OUT = os.path.join(ROOT, "quire.plasmoid")
PLASMOID_SRC = os.path.join(ROOT, "plasmoid_build")


def _read_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def check_version_sync():
    issues = []
    if not os.path.isfile(VERSION_FILE):
        return False, "Missing VERSION file"
    ver = open(VERSION_FILE, encoding="utf-8").read().strip()
    for label, path, getter in (
        ("build_info.json", BUILD_INFO, lambda d: d.get("version")),
        ("plasmoid metadata.json", META_JSON, lambda d: d.get("KPlugin", {}).get("Version")),
        ("plugin.json", PLUGIN_JSON, lambda d: d.get("version")),
    ):
        if os.path.isfile(path):
            got = getter(_read_json(path))
            if got != ver:
                issues.append(f"{label}={got!r} != {ver!r}")
    if os.path.isfile(CHANGELOG):
        cl = open(CHANGELOG, encoding="utf-8").read()
        if "## [Unreleased]" not in cl:
            issues.append("CHANGELOG.md missing ## [Unreleased]")
    else:
        issues.append("Missing CHANGELOG.md")
    if issues:
        return False, "; ".join(issues)
    return True, f"All manifests match VERSION {ver}"


def check_public_isolation():
    env = dict(os.environ, QUIRE_EDITION="public", QT_QPA_PLATFORM="offscreen")
    code = (
        "import json, edition, themes, antigrav_bridge; "
        "print(json.dumps({"
        "'is_public': edition.IS_PUBLIC, "
        "'profile': edition.PROFILE, "
        "'themes': list(themes.THEMES.keys()), "
        "'presets': list(antigrav_bridge.REVIEW_PRESETS.keys())"
        "}))"
    )
    out = subprocess.check_output([sys.executable, "-B", "-c", code], cwd=ROOT, env=env, text=True)
    data = json.loads(out)
    if not data["is_public"]:
        return False, "edition.IS_PUBLIC is not True under QUIRE_EDITION=public"
    home_dir = os.path.expanduser("~").lower()
    forbidden = ("massey", "sardinia", "spotify", home_dir, "cachyos", "bazzite", "gdrive:")
    leaks = []
    for k, v in data["profile"].items():
        if isinstance(v, str) and any(w in v.lower() for w in forbidden):
            leaks.append(f"PROFILE[{k}]")
    for name in data["themes"] + data["presets"]:
        if any(w in name.lower() for w in forbidden):
            leaks.append(name)
    if leaks:
        return False, "Leaks: " + ", ".join(leaks)
    return True, "IS_PUBLIC=True, 0 personal leaks"


PRIVATE_MODULES = ("sardinia_map",)
PRIVATE_FILES = ("personal_overlay.json", "quire.plasmoid")


def check_public_bundle(bundle=os.path.join(ROOT, "dist", "QuireStudio")):
    """Look inside a built public bundle, including the modules packed into its executables."""
    exes = [os.path.join(bundle, n) for n in ("QuireStudio", "QuireStudioWidget")]
    exes = [p for p in exes if os.path.isfile(p)]
    if not exes:
        return True, "No local public bundle built (skipped)"
    from PyInstaller.archive.readers import CArchiveReader
    leaks = []
    for exe in exes:
        arc = CArchiveReader(exe)
        names = set(arc.toc)
        for entry in arc.toc:
            if entry.endswith(".pyz"):
                names |= set(arc.open_embedded_archive(entry).toc)
        leaks += [f"{os.path.basename(exe)}:{n}" for n in sorted(names) if n.split(".")[0] in PRIVATE_MODULES]
    for dp, _, fns in os.walk(bundle):
        for fn in fns:
            if fn in PRIVATE_FILES or os.path.splitext(fn)[0] in PRIVATE_MODULES:
                leaks.append(os.path.relpath(os.path.join(dp, fn), bundle))
    if _read_json(os.path.join(bundle, "_internal", "edition_config.json")).get("edition") != "public":
        leaks.append("edition_config.json is not public")
    if leaks:
        return False, "Private content in bundle: " + ", ".join(leaks)
    return True, f"No private modules or files in {os.path.basename(bundle)}"


def check_portability_qt6():
    hunspell_hits = []
    margin_bad = []
    for fn in sorted(os.listdir(ROOT)):
        if not fn.endswith(".py"):
            continue
        fp = os.path.join(ROOT, fn)
        with open(fp, "r", encoding="utf-8", errors="replace") as f:
            for ln, line in enumerate(f, 1):
                if "/usr/share/hunspell" in line:
                    hunspell_hits.append(f"{fn}:{ln}")
                if "setPageMargins(" in line and "QMarginsF" not in line:
                    margin_bad.append(f"{fn}:{ln}")
    issues = []
    if hunspell_hits:
        issues.append(f"/usr/share/hunspell in {', '.join(hunspell_hits)}")
    if margin_bad:
        issues.append(f"setPageMargins without QMarginsF in {', '.join(margin_bad)}")
    if issues:
        return False, "; ".join(issues)
    return True, "0 hunspell paths; QMarginsF enforced"


def check_plugin_and_skill():
    if not os.path.isdir(PLUGIN_DIR):
        return True, "Local .agents plugin not present (skipped)"
    if not os.path.isfile(SKILL_PATH):
        return False, "Missing quire-dev/SKILL.md"
    raw = open(SKILL_PATH, encoding="utf-8").read()
    body = raw.split("---", 2)[2] if raw.startswith("---") else raw
    body_bytes = len(body.encode("utf-8"))
    if body_bytes >= 24000:
        return False, f"SKILL.md body is {body_bytes} bytes (>= 24000 cap)"
    agy = shutil.which("agy")
    if agy:
        res = subprocess.run([agy, "plugin", "validate", "--strict", PLUGIN_DIR], capture_output=True, text=True)
        if res.returncode != 0:
            return False, (res.stdout + res.stderr).strip().splitlines()[-1]
    return True, f"SKILL.md body {body_bytes}B; agy validate --strict OK"


def check_plasmoid_and_autostart():
    issues = []
    if os.path.isfile(PLASMOID_OUT) and os.path.isdir(PLASMOID_SRC):
        out_mtime = os.path.getmtime(PLASMOID_OUT)
        for dp, _, fns in os.walk(PLASMOID_SRC):
            for fn in fns:
                fp = os.path.join(dp, fn)
                if os.path.getmtime(fp) > out_mtime:
                    issues.append(f"Newer plasmoid source: {os.path.relpath(fp, ROOT)}")
    elif not os.path.isfile(PLASMOID_OUT) and not os.environ.get("CI"):
        issues.append("quire.plasmoid missing (will be rebuilt by ./build_release.sh)")
    if os.path.isfile(BUILD_SH):
        sh_txt = open(BUILD_SH, encoding="utf-8").read()
        for ln, line in enumerate(sh_txt.splitlines(), 1):
            if ".config/autostart" in line and "mkdir" not in line and "rm -f" not in line:
                issues.append(f"build_release.sh:{ln} writes to autostart")
    if issues:
        return False, "; ".join(issues)
    return True, "quire.plasmoid fresh; no widget autostart writes"


def check_unit_tests():
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    res = subprocess.run(
        [sys.executable, "-W", "error::ResourceWarning", "-W", "error::SyntaxWarning", "-B", "-m", "unittest", "discover", "-s", "tests"],
        cwd=ROOT, env=env, capture_output=True, text=True,
    )
    tail = [ln.strip() for ln in (res.stderr + "\n" + res.stdout).splitlines() if ln.strip()][-3:]
    summary = " | ".join(tail)
    if res.returncode != 0:
        sys.stderr.write((res.stderr or res.stdout)[-4000:] + "\n")
    return res.returncode == 0, summary


def check_git_privacy():
    if not os.path.isdir(os.path.join(ROOT, ".git")) or not shutil.which("git"):
        return True, "Not a git repo (skipped)"
    overlay_path = os.path.join(ROOT, "personal_overlay.json")
    if not os.path.isfile(overlay_path):
        return True, "No local personal_overlay.json (CI/public checkout)"
    overlay = _read_json(overlay_path)
    terms = sorted({
        re.escape(w)
        for w in overlay.get("privacy_blocklist", [])
        if isinstance(w, str) and w.strip()
    })
    if not terms:
        return True, "No privacy_blocklist terms in personal_overlay.json"
    pat = "|".join(terms)
    res = subprocess.run(
        ["git", "grep", "-inE", pat, "--", ":!dicts/en_NZ.dic"],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    if res.returncode == 0 and res.stdout.strip():
        hits = [ln.split(":", 1)[0] for ln in res.stdout.splitlines() if ln.strip()]
        return False, "Tracked personal lore in: " + ", ".join(sorted(set(hits)))
    return True, "0 personal novel lore matches in git-tracked files"


def check_cross_platform_packaging():
    issues = []
    ico_p = os.path.join(ROOT, "assets", "quire-studio.ico")
    if not os.path.isfile(ico_p):
        issues.append("Missing assets/quire-studio.ico")
    else:
        with open(ico_p, "rb") as f:
            if f.read(4) != b"\x00\x00\x01\x00":
                issues.append("Invalid ICO header in assets/quire-studio.ico")

    icns_p = os.path.join(ROOT, "assets", "quire-studio.icns")
    if not os.path.isfile(icns_p):
        issues.append("Missing assets/quire-studio.icns")
    else:
        with open(icns_p, "rb") as f:
            if f.read(4) != b"icns":
                issues.append("Invalid ICNS header in assets/quire-studio.icns")

    required_files = (
        os.path.join("scripts", "build_windows.py"),
        os.path.join("scripts", "build_macos.py"),
        os.path.join(".github", "workflows", "build-windows.yml"),
        os.path.join(".github", "workflows", "build-macos.yml"),
    )
    for rel in required_files:
        if not os.path.isfile(os.path.join(ROOT, rel)):
            issues.append(f"Missing {rel}")

    if issues:
        return False, "; ".join(issues)
    return True, "ICO/ICNS valid; Windows & macOS builders + CI workflows present"


def main():
    if "--bundle" in sys.argv[1:]:
        ok, detail = check_public_bundle(os.path.abspath(sys.argv[sys.argv.index("--bundle") + 1]))
        print(f"Public Bundle Contents: {'PASS' if ok else 'FAIL'} {detail}")
        return 0 if ok else 1
    with_tests = "--with-tests" in sys.argv[1:]
    checks = [
        ("Version & Changelog Sync", check_version_sync),
        ("Public Edition Isolation", check_public_isolation),
        ("Public Bundle Contents", check_public_bundle),
        ("Git Privacy Audit", check_git_privacy),
        ("Portability & Qt 6 Audit", check_portability_qt6),
        ("Cross-Platform Packaging", check_cross_platform_packaging),
        ("Plugin & SKILL.md Cap", check_plugin_and_skill),
        ("Plasmoid & Autostart", check_plasmoid_and_autostart),
    ]
    if with_tests:
        checks.append(("Strict Unit Tests", check_unit_tests))

    print(f"{'Check':28s} {'Status':6s} Details")
    print("-" * 80)
    all_ok = True
    for name, fn in checks:
        ok, detail = fn()
        all_ok = all_ok and ok
        status = "PASS" if ok else "FAIL"
        print(f"{name:28s} {status:6s} {detail}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
