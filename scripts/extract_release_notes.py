#!/usr/bin/env python3
"""Extract public-only release notes for a version tag from CHANGELOG.md.

Reuses `updater._filter_public_changelog_section()` so GitHub Releases stay
consistent with Quire Studio's in-app "What's Changed" viewer.
"""

import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _filter_lines(lines):
    try:
        from updater import _filter_public_changelog_section
        return _filter_public_changelog_section(lines)
    except Exception:
        # Pure-stdlib fallback (for minimal CI environments without PySide6)
        keywords = (
            "spotify", "massey", "sardinia", "zaireyt", "cachyos", "bazzite",
            "gdrive:", "quirepersonal", "plasmoid_build",
        )
        kept = []
        skip_indent = None
        for line in lines:
            stripped = line.lstrip()
            indent = len(line) - len(stripped)
            if skip_indent is not None:
                if stripped == "":
                    skip_indent = None
                    kept.append(line)
                    continue
                if indent > skip_indent:
                    continue
                skip_indent = None
            if re.match(r"^[-*]\s+", stripped):
                low = stripped.lower()
                if any(kw in low for kw in keywords):
                    skip_indent = indent
                    continue
            kept.append(line)
        pruned = []
        i = 0
        while i < len(kept):
            line = kept[i]
            if line.lstrip().startswith("### "):
                j = i + 1
                has_content = False
                while j < len(kept) and not kept[j].lstrip().startswith("### ") and not kept[j].lstrip().startswith("## "):
                    if kept[j].strip():
                        has_content = True
                        break
                    j += 1
                if not has_content:
                    i = j
                    continue
            pruned.append(line)
            i += 1
        return pruned


def extract_release_notes(version_or_tag, changelog_path=None):
    ver = str(version_or_tag or "").strip().lstrip("vV")
    if not ver:
        raise ValueError("Version/tag is required")
    fp = changelog_path or os.path.join(ROOT, "CHANGELOG.md")
    with open(fp, "r", encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()

    header_re = re.compile(rf"^##\s+\[{re.escape(ver)}\]")
    start_idx = None
    for i, ln in enumerate(lines):
        if header_re.match(ln):
            start_idx = i + 1
            break
    if start_idx is None:
        raise ValueError(f"Version [{ver}] not found in {fp}")

    body = []
    for ln in lines[start_idx:]:
        if ln.startswith("## "):
            break
        body.append(ln)

    filtered = _filter_lines(body)
    text = "\n".join(filtered)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text + "\n" if text else ""


def main():
    ap = argparse.ArgumentParser(description="Extract public release notes from CHANGELOG.md")
    ap.add_argument("version", help="Version or tag, e.g. 2.4.0 or v2.4.0")
    ap.add_argument("--out", help="Write notes to file instead of stdout")
    ap.add_argument("--changelog", help="Optional path to CHANGELOG.md")
    args = ap.parse_args()

    notes = extract_release_notes(args.version, changelog_path=args.changelog)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(notes)
    else:
        sys.stdout.write(notes)


if __name__ == "__main__":
    main()
