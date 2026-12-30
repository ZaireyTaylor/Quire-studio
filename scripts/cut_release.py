#!/usr/bin/env python3
"""Automate Quire version bumping, changelog stamping, verification, optional build & commit.

Usage:
  .venv/bin/python -B scripts/cut_release.py <version> [--build] [--commit]
"""

import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERSION_FILE = os.path.join(ROOT, "VERSION")
BUILD_INFO = os.path.join(ROOT, "build_info.json")
META_JSON = os.path.join(ROOT, "plasmoid_build", "metadata.json")
PLUGIN_JSON = os.path.join(ROOT, ".agents", "plugins", "quire", "plugin.json")
CHANGELOG = os.path.join(ROOT, "CHANGELOG.md")


def stamp_json_manifests(ver):
    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    with open(BUILD_INFO, "w", encoding="utf-8") as f:
        json.dump({"version": ver, "build_date": now_str}, f, indent=2)
        f.write("\n")

    if os.path.isfile(META_JSON):
        with open(META_JSON, "r", encoding="utf-8") as f:
            meta = json.load(f)
        meta.setdefault("KPlugin", {})["Version"] = ver
        with open(META_JSON, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=4)
            f.write("\n")

    plasmoid_src = os.path.join(ROOT, "plasmoid_build")
    plasmoid_out = os.path.join(ROOT, "quire.plasmoid")
    if os.path.isdir(plasmoid_src):
        with zipfile.ZipFile(plasmoid_out, "w", zipfile.ZIP_DEFLATED) as zf:
            for dp, _, fns in os.walk(plasmoid_src):
                for fn in sorted(fns):
                    fp = os.path.join(dp, fn)
                    zf.write(fp, os.path.relpath(fp, plasmoid_src))

    if os.path.isfile(PLUGIN_JSON):
        with open(PLUGIN_JSON, "r", encoding="utf-8") as f:
            plug = json.load(f)
        plug["version"] = ver
        with open(PLUGIN_JSON, "w", encoding="utf-8") as f:
            json.dump(plug, f, indent=2)
            f.write("\n")


def stamp_changelog(ver):
    if not os.path.isfile(CHANGELOG):
        raise FileNotFoundError(f"Missing {CHANGELOG}")
    with open(CHANGELOG, "r", encoding="utf-8") as f:
        raw = f.read()
    today = datetime.date.today().isoformat()
    m = re.search(r"(^## \[Unreleased\]\s*\n)(.*?)(?=^## \[|\Z)", raw, flags=re.M | re.S)
    if not m:
        raise ValueError("CHANGELOG.md is missing an '## [Unreleased]' section.")
    unreleased_body = m.group(2)
    has_entries = any(re.match(r"^\s*[-*]\s+", ln) for ln in unreleased_body.splitlines())
    if not has_entries:
        print("Note: ## [Unreleased] has no bullet entries; leaving CHANGELOG.md unchanged.")
        return False

    # Keep only non-empty ### subsections inside the stamped release
    kept_body = unreleased_body.strip()
    fresh_unreleased = "## [Unreleased]\n\n### Major Changes\n\n### Minor Changes\n\n"
    stamped_section = f"## [{ver}] — {today}\n\n{kept_body}\n\n"
    updated = raw[:m.start()] + fresh_unreleased + stamped_section + raw[m.end():]
    with open(CHANGELOG, "w", encoding="utf-8") as f:
        f.write(updated)
    print(f"Stamped CHANGELOG.md: ## [{ver}] — {today}")
    return True


def run(cmd, env=None):
    print("+", " ".join(cmd), flush=True)
    res = subprocess.run(cmd, cwd=ROOT, env=env)
    if res.returncode != 0:
        raise SystemExit(res.returncode)


def main():
    parser = argparse.ArgumentParser(description="Cut a Quire release.")
    parser.add_argument("version", help="Semantic version (e.g. 2.2.0)")
    parser.add_argument("--build", action="store_true", help="Run ./build_release.sh after checks pass")
    parser.add_argument("--commit", action="store_true", help="Stage, commit, and tag v<version> locally (never pushes)")
    args = parser.parse_args()

    ver = args.version.strip().lstrip("vV")
    if not re.match(r"^\d+\.\d+\.\d+$", ver):
        raise SystemExit(f"Invalid semver: {args.version!r} (expected X.Y.Z)")

    with open(VERSION_FILE, "w", encoding="utf-8") as f:
        f.write(f"{ver}\n")
    stamp_json_manifests(ver)
    stamp_changelog(ver)

    py = sys.executable
    run([py, "-B", "scripts/refresh_anchors.py"])
    run([py, "-B", "scripts/release_check.py", "--with-tests"])

    if args.build:
        run(["./build_release.sh"])

    if args.commit:
        run(["git", "add", "-A"])
        run(["git", "commit", "-m", f"Release Quire {ver}"])
        run(["git", "tag", "-f", "-a", f"v{ver}", "-m", f"Quire {ver}"])
        print(f"\nRelease v{ver} committed and tagged locally. To publish:")
        print("  git push origin main")
        print(f"  git push origin v{ver}")
    else:
        print(f"\nRelease {ver} prepared and verified.")


if __name__ == "__main__":
    main()
