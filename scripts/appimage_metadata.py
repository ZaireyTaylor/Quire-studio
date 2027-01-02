#!/usr/bin/env python3
"""Write the .DirIcon and AppStream metadata appimagetool expects into an AppDir.

Usage: appimage_metadata.py APPDIR BIN_NAME APP_LABEL ICON_SVG
"""
import datetime
import json
import os
import sys
from xml.sax.saxutils import escape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from edition import PROFILE  # noqa: E402


def write_dir_icon(appdir, svg_path, size=256):
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QGuiApplication, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer
    _app = QGuiApplication.instance() or QGuiApplication([])
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    painter = QPainter(img)
    QSvgRenderer(svg_path).render(painter, QRectF(0, 0, size, size))
    painter.end()
    if not img.save(os.path.join(appdir, ".DirIcon"), "PNG"):
        raise RuntimeError("Could not write .DirIcon")


def appstream_component_id(bin_name):
    url = PROFILE["repo_url"].rstrip("/")
    owner = url.rsplit("/", 2)[-2].lower()
    return f"io.github.{owner}.{bin_name}"


def appstream_xml(bin_name, app_label, version, build_date):
    url = PROFILE["repo_url"].rstrip("/")
    owner = url.rsplit("/", 2)[-2].lower()
    cid = appstream_component_id(bin_name)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<component type="desktop-application">
  <id>{escape(cid)}</id>
  <name>{escape(app_label)}</name>
  <summary>Offline Markdown writing studio</summary>
  <metadata_license>CC0-1.0</metadata_license>
  <project_license>LicenseRef-proprietary={escape(url)}/blob/main/LICENSE</project_license>
  <developer id="io.github.{owner}">
    <name>Quire contributors</name>
  </developer>
  <description>
    <p>A distraction-free Markdown editor for novels, coursework, campaigns and journals, with word goals, sprints, snapshots and export to PDF, Word and EPUB.</p>
  </description>
  <launchable type="desktop-id">{escape(bin_name)}.desktop</launchable>
  <url type="homepage">{escape(url)}</url>
  <url type="bugtracker">{escape(url)}/issues</url>
  <categories>
    <category>Office</category>
    <category>WordProcessor</category>
  </categories>
  <content_rating type="oars-1.1" />
  <releases>
    <release version="{escape(version)}" date="{build_date}" />
  </releases>
</component>
"""


def main():
    import shutil
    appdir, bin_name, app_label, svg_path = sys.argv[1:5]
    with open(os.path.join(ROOT, "build_info.json"), encoding="utf-8") as f:
        info = json.load(f)
    build_date = str(info.get("build_date", ""))[:10] or datetime.date.today().isoformat()
    write_dir_icon(appdir, svg_path)
    meta_dir = os.path.join(appdir, "usr", "share", "metainfo")
    os.makedirs(meta_dir, exist_ok=True)
    cid = appstream_component_id(bin_name)
    with open(os.path.join(meta_dir, f"{cid}.appdata.xml"), "w", encoding="utf-8") as f:
        f.write(appstream_xml(bin_name, app_label, info["version"], build_date))
    top_desktop = os.path.join(appdir, f"{bin_name}.desktop")
    if os.path.isfile(top_desktop):
        apps_dir = os.path.join(appdir, "usr", "share", "applications")
        os.makedirs(apps_dir, exist_ok=True)
        shutil.copy2(top_desktop, os.path.join(apps_dir, f"{bin_name}.desktop"))


if __name__ == "__main__":
    main()
