import json
import os
import re
import uuid
from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QFormLayout, QFrame, QHBoxLayout, QInputDialog,
    QLabel, QLineEdit, QMenu, QMessageBox, QPushButton, QStyledItemDelegate, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget
)
from edition import atomic_write_json

CHAR_PALETTE = [
    "#89b4fa", "#a6e3a1", "#fab387", "#cba6f7", "#f38ba8",
    "#94e2d5", "#f9e2af", "#74c7ec", "#eba0ac", "#b4befe",
]


def _timeline_path(root_folder):
    return os.path.join(root_folder, ".notes", "story_timeline.json")


def load_story_timeline(root_folder):
    p = _timeline_path(root_folder)
    if os.path.exists(p):
        try:
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                chars = data.get("characters", [])
                pts = data.get("points", [])
                if isinstance(chars, list) and isinstance(pts, list):
                    for pt in pts:
                        if isinstance(pt, dict):
                            set_point_chapters(pt, get_point_chapters(pt))
                    out = {"characters": chars, "points": pts}
                    cw = data.get("col_width")
                    if isinstance(cw, (int, float)):
                        out["col_width"] = max(125, min(340, int(cw)))
                    return out
        except Exception:
            pass
    return {"characters": [], "points": []}


def get_point_chapters(pt):
    """Return a deduplicated ordered list of chapter relative paths assigned to a timepoint."""
    if not isinstance(pt, dict):
        return []
    raw = pt.get("chapters")
    src = raw if isinstance(raw, list) else ([pt.get("chapter_rel")] if pt.get("chapter_rel") else [])
    out = []
    seen = set()
    for item in src:
        ch = str(item or "").strip()
        if ch and ch not in seen:
            seen.add(ch)
            out.append(ch)
    return out


def set_point_chapters(pt, ch_list):
    """Set multiple assigned chapters on a timepoint, keeping chapter_rel synced for compatibility."""
    clean = []
    seen = set()
    for item in (ch_list or []):
        ch = str(item or "").strip()
        if ch and ch not in seen:
            seen.add(ch)
            clean.append(ch)
    pt["chapters"] = clean
    pt["chapter_rel"] = clean[0] if clean else ""
    return clean


def save_story_timeline(root_folder, data):
    atomic_write_json(_timeline_path(root_folder), data, indent=2)


def migrate_timeline_chapter_path(root_folder, old_rel, new_rel):
    """Update assigned chapter references in .notes/story_timeline.json when a chapter is renamed or moved."""
    if not root_folder or not old_rel or not new_rel or old_rel == new_rel:
        return False
    if not os.path.exists(_timeline_path(root_folder)):
        return False
    data = load_story_timeline(root_folder)
    changed = False
    for pt in data.get("points", []):
        chs = get_point_chapters(pt)
        if old_rel in chs:
            updated = [new_rel if c == old_rel else c for c in chs]
            set_point_chapters(pt, updated)
            changed = True
    if changed:
        save_story_timeline(root_folder, data)
    return changed


def parse_character_names_from_notes(root_folder):
    """Extract candidate character names from .notes/characters.md."""
    fp = os.path.join(root_folder, ".notes", "characters.md")
    if not os.path.isfile(fp):
        return []
    names = []
    seen = set()
    try:
        with open(fp, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
    except Exception:
        return []
    for line in lines:
        s = line.strip()
        if not s:
            continue
        m = re.match(r"^#{1,3}\s+(.+)$", s)
        if not m:
            m = re.match(r"^[-*]\s+\*\*([^*]+)\*\*", s)
        if not m:
            m = re.match(r"^[-*]\s+([^:—–\-]{2,36})\s*[:—–\-]", s)
        if m:
            name = m.group(1).strip().strip("*#: ")
            if name and name.lower() not in seen and len(name) <= 40:
                seen.add(name.lower())
                names.append(name)
    return names


def _find_timeline_md_files(root_folder):
    """Return existing timeline markdown files in priority order."""
    if not root_folder or not os.path.isdir(root_folder):
        return []
    found = []
    notes_tl = os.path.join(root_folder, ".notes", "timeline.md")
    if os.path.isfile(notes_tl):
        found.append(notes_tl)
    try:
        for fn in sorted(os.listdir(root_folder)):
            if fn.lower() == "timeline.md":
                fp = os.path.join(root_folder, fn)
                if os.path.isfile(fp) and fp not in found:
                    found.append(fp)
    except OSError:
        pass
    return found


def _match_chapter_rel(raw_ref, chapters):
    """Match a loose chapter reference against project relative paths."""
    if not raw_ref or not chapters:
        return ""
    ref = raw_ref.strip().strip("`*[]()")
    if not ref:
        return ""
    ref_low = ref.lower().replace("\\", "/")
    ref_stem = os.path.splitext(os.path.basename(ref_low))[0]
    for ch in chapters:
        ch_low = ch.lower().replace("\\", "/")
        if ch_low == ref_low:
            return ch
    for ch in chapters:
        ch_stem = os.path.splitext(os.path.basename(ch.lower()))[0]
        if ch_stem == ref_low or ch_stem == ref_stem:
            return ch
    for ch in chapters:
        ch_low = ch.lower().replace("\\", "/")
        if ref_low in ch_low:
            return ch
    return ""


def _match_chapter_rels(raw_ref, chapters):
    """Match one or more comma/semicolon-separated chapter references against project paths."""
    if not raw_ref or not chapters:
        return []
    parts = [p.strip() for p in re.split(r"[,;]+", str(raw_ref)) if p.strip()]
    out = []
    seen = set()
    for part in parts:
        m = _match_chapter_rel(part, chapters)
        if m and m not in seen:
            seen.add(m)
            out.append(m)
    if not out:
        single = _match_chapter_rel(raw_ref, chapters)
        if single:
            out.append(single)
    return out


def _split_heading_time_title(raw_heading):
    s = raw_heading.strip().strip("#").strip()
    for sep in (" — ", " – ", ": ", " - "):
        if sep in s:
            left, right = s.split(sep, 1)
            return left.strip().strip("*"), right.strip().strip("*")
    return s.strip("*"), ""


def _parse_markdown_table(lines, chapters):
    """Parse markdown table blocks into (characters, points)."""
    chars = []
    char_seen = set()
    points = []
    i = 0
    while i < len(lines) - 1:
        row = lines[i].strip()
        sep = lines[i + 1].strip()
        if "|" in row and re.match(r"^\|?[\s:\-]+\|[\s:\-|]+\|?$", sep):
            headers = [h.strip().strip("*") for h in row.strip("|").split("|")]
            time_idx = title_idx = chap_idx = notes_idx = None
            char_cols = []
            for idx, h in enumerate(headers):
                hl = h.lower()
                if time_idx is None and any(k in hl for k in ("time", "date", "day", "when")):
                    time_idx = idx
                elif title_idx is None and any(k in hl for k in ("event", "title", "beat", "scene", "summary")):
                    title_idx = idx
                elif chap_idx is None and any(k in hl for k in ("chapter", "ch.", "section", "session")):
                    chap_idx = idx
                elif notes_idx is None and any(k in hl for k in ("note", "detail", "comment")):
                    notes_idx = idx
                elif h:
                    char_cols.append((idx, h))
                    if h.lower() not in char_seen:
                        char_seen.add(h.lower())
                        chars.append(h)
            if time_idx is None and headers:
                time_idx = 0
            i += 2
            while i < len(lines) and "|" in lines[i].strip() and lines[i].strip():
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                t_lbl = cells[time_idx].strip("*") if (time_idx is not None and time_idx < len(cells)) else ""
                ev = cells[title_idx] if (title_idx is not None and title_idx < len(cells)) else ""
                ch_raw = cells[chap_idx] if (chap_idx is not None and chap_idx < len(cells)) else ""
                nt = cells[notes_idx] if (notes_idx is not None and notes_idx < len(cells)) else ""
                locs = {}
                for c_idx, c_name in char_cols:
                    if c_idx < len(cells) and cells[c_idx]:
                        locs[c_name] = cells[c_idx]
                if t_lbl or ev or locs:
                    chs = _match_chapter_rels(ch_raw, chapters)
                    points.append({
                        "time_label": t_lbl or f"Point {len(points) + 1}",
                        "title": ev,
                        "chapters": chs,
                        "chapter_rel": chs[0] if chs else "",
                        "char_locations": locs,
                        "notes": nt,
                    })
                i += 1
            continue
        i += 1
    return chars, points


def parse_timeline_from_markdown(root_folder, chapters=None):
    """Parse .notes/timeline.md and/or top-level timeline.md into structured timeline data."""
    chapters = list(chapters) if chapters else []
    files = _find_timeline_md_files(root_folder)
    if not files:
        return {"characters": [], "points": [], "sources": []}

    all_chars = []
    char_seen = set()
    all_points = []
    sources = []

    def _add_char(name):
        clean = name.strip().strip("*#: ")
        if clean and clean.lower() not in char_seen and len(clean) <= 40:
            char_seen.add(clean.lower())
            all_chars.append(clean)
        return clean

    for fp in files:
        try:
            with open(fp, "r", encoding="utf-8", errors="replace") as f:
                text = f.read()
        except Exception:
            continue
        if not text.strip():
            continue
        lines = text.splitlines()
        rel_src = os.path.relpath(fp, root_folder)

        # 1. Markdown tables
        tbl_chars, tbl_points = _parse_markdown_table(lines, chapters)
        for cn in tbl_chars:
            _add_char(cn)
        if tbl_points:
            all_points.extend(tbl_points)
            sources.append(rel_src)
            continue

        # 2. Headings + bullets
        heading_points = []
        cur = None
        for line in lines:
            s = line.strip()
            if not s or re.match(r"^\|?[\s:\-]+\|[\s:\-|]+\|?$", s):
                continue
            hm = re.match(r"^#{1,3}\s+(.+)$", s)
            if hm:
                t_lbl, ev = _split_heading_time_title(hm.group(1))
                cur = {
                    "time_label": t_lbl,
                    "title": ev,
                    "chapters": [],
                    "chapter_rel": "",
                    "char_locations": {},
                    "notes": "",
                }
                heading_points.append(cur)
                continue
            if cur is not None:
                bm = re.match(r"^[-*]\s+(?:\*\*([^*:]+)\*\*|([^:—–\-]{1,40}))\s*[:—–\-]\s*(.+)$", s)
                if bm:
                    key = (bm.group(1) or bm.group(2) or "").strip()
                    val = bm.group(3).strip()
                    kl = key.lower()
                    if kl in ("chapter", "chapters", "ch", "section", "session"):
                        matched = _match_chapter_rels(val, chapters)
                        if matched:
                            cur_chs = list(cur.get("chapters", []))
                            for m_ch in matched:
                                if m_ch not in cur_chs:
                                    cur_chs.append(m_ch)
                            set_point_chapters(cur, cur_chs)
                    elif kl in ("note", "notes", "summary", "details", "event"):
                        cur["notes"] = f"{cur['notes']} {val}".strip() if cur["notes"] else val
                    elif kl in ("date", "time", "when") and not cur["time_label"]:
                        cur["time_label"] = val
                    elif key:
                        cname = _add_char(key)
                        cur["char_locations"][cname] = val
                elif s.startswith(("- ", "* ")):
                    txt = s[2:].strip()
                    cur["notes"] = f"{cur['notes']}; {txt}".strip("; ") if cur["notes"] else txt
                else:
                    cur["notes"] = f"{cur['notes']} {s}".strip() if cur["notes"] else s

        # Drop empty top-level title headings (e.g., "# Timeline") that had no bullets/notes
        heading_points = [
            p for p in heading_points
            if not (p["time_label"].lower() in ("timeline", "story timeline") and not p["title"] and not p["chapter_rel"] and not p["char_locations"] and not p["notes"])
        ]
        if heading_points:
            all_points.extend(heading_points)
            sources.append(rel_src)
            continue

        # 3. Flat bullet list fallback
        bullet_points = []
        for line in lines:
            s = line.strip()
            bm = re.match(r"^[-*]\s+(?:\*\*([^*:]+)\*\*|([^:—–\-]{1,40}))\s*[:—–\-]\s*(.+)$", s)
            if bm:
                t_lbl = (bm.group(1) or bm.group(2) or "").strip()
                rest = bm.group(3).strip()
                chs = []
                cm = re.search(r"\(([^)]*(?:chapter|ch\.?|arc|session)[^)]*)\)", rest, re.IGNORECASE)
                if cm:
                    chs = _match_chapter_rels(cm.group(1), chapters)
                    rest_clean = (rest[:cm.start()] + rest[cm.end():]).strip(" -—–")
                    if rest_clean:
                        rest = rest_clean
                bullet_points.append({
                    "time_label": t_lbl,
                    "title": rest,
                    "chapters": chs,
                    "chapter_rel": chs[0] if chs else "",
                    "char_locations": {},
                    "notes": "",
                })
        if bullet_points:
            all_points.extend(bullet_points)
            sources.append(rel_src)

    return {"characters": all_chars, "points": all_points, "sources": sources}


def merge_parsed_timeline(data, parsed):
    """Merge parsed timeline dict into stored timeline data without overwriting existing manual edits."""
    chars = data.setdefault("characters", [])
    pts = data.setdefault("points", [])
    name_to_id = {c.get("name", "").lower(): c["id"] for c in chars}
    added_chars = 0
    for name in parsed.get("characters", []):
        nl = name.lower()
        if nl not in name_to_id:
            cid = uuid.uuid4().hex[:8]
            color = CHAR_PALETTE[len(chars) % len(CHAR_PALETTE)]
            chars.append({"id": cid, "name": name, "color": color})
            name_to_id[nl] = cid
            added_chars += 1

    added_points = 0
    updated_cells = 0
    for p in parsed.get("points", []):
        t_low = p.get("time_label", "").strip().lower()
        ev_low = p.get("title", "").strip().lower()
        match = None
        for existing in pts:
            et = existing.get("time_label", "").strip().lower()
            ee = existing.get("title", "").strip().lower()
            if (et == t_low and ee == ev_low) or (not ev_low and et == t_low):
                match = existing
                break
        if match is None:
            locs = {}
            for cname, loc in p.get("char_locations", {}).items():
                cid = name_to_id.get(cname.lower())
                if cid and loc:
                    locs[cid] = loc
            new_pt = {
                "id": uuid.uuid4().hex[:8],
                "time_label": p.get("time_label", ""),
                "title": p.get("title", ""),
                "locations": locs,
                "notes": p.get("notes", ""),
            }
            set_point_chapters(new_pt, get_point_chapters(p))
            pts.append(new_pt)
            added_points += 1
        else:
            existing_chs = get_point_chapters(match)
            incoming_chs = get_point_chapters(p)
            merged_chs = list(existing_chs)
            for ch in incoming_chs:
                if ch not in merged_chs:
                    merged_chs.append(ch)
                    updated_cells += 1
            if merged_chs != existing_chs or "chapters" not in match:
                set_point_chapters(match, merged_chs)
            if not match.get("notes") and p.get("notes"):
                match["notes"] = p["notes"]
                updated_cells += 1
            mlocs = match.setdefault("locations", {})
            for cname, loc in p.get("char_locations", {}).items():
                cid = name_to_id.get(cname.lower())
                if cid and loc and not mlocs.get(cid):
                    mlocs[cid] = loc
                    updated_cells += 1

    return added_points, added_chars, updated_cells


def export_timeline_to_markdown(root_folder, data):
    """Write the visual timeline grid back to <root_folder>/.notes/timeline.md as a Markdown table."""
    chars = data.get("characters", [])
    pts = data.get("points", [])
    headers = ["Time", "Event", "Chapter"] + [c.get("name", "Character") for c in chars] + ["Notes"]
    def _esc(val):
        return str(val or "").replace("|", "/").replace("\n", " ").strip()
    lines = [
        "| " + " | ".join(_esc(h) for h in headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for pt in pts:
        locs = pt.get("locations", {})
        row = [
            _esc(pt.get("time_label", "")),
            _esc(pt.get("title", "")),
            _esc(", ".join(get_point_chapters(pt))),
        ]
        for c in chars:
            row.append(_esc(locs.get(c["id"], "")))
        row.append(_esc(pt.get("notes", "")))
        lines.append("| " + " | ".join(row) + " |")
    out_p = os.path.join(root_folder, ".notes", "timeline.md")
    os.makedirs(os.path.dirname(out_p), exist_ok=True)
    with open(out_p, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return out_p


class _TimelineCellDelegate(QStyledItemDelegate):
    """Strip the '↳ ' carry-forward marker when editing a ghost cell so users don't have to backspace it."""

    def setEditorData(self, editor, index):
        if index.data(Qt.UserRole) == "ghost" and isinstance(editor, QLineEdit):
            raw = str(index.data(Qt.EditRole) or "")
            if raw.startswith("↳ "):
                raw = raw[2:].strip()
            editor.setText(raw)
            editor.selectAll()
            return
        super().setEditorData(editor, index)


class TimelineWidget(QWidget):
    """Reusable horizontal story timeline tracking character locations and chapter assignments over time."""

    def __init__(
        self,
        parent,
        root_folder,
        chapters=None,
        on_jump_chapter=None,
        theme=None,
        on_timeline_md_exported=None,
        on_toggle_dock=None,
        dock_mode="popout",
        on_close=None,
    ):
        super().__init__(parent)
        self.root_folder = root_folder
        self.chapters = list(chapters) if chapters else []
        self.on_jump_chapter = on_jump_chapter
        self.on_timeline_md_exported = on_timeline_md_exported
        self.on_toggle_dock = on_toggle_dock
        self.dock_mode = dock_mode
        self.on_close = on_close
        self.theme = theme or {}
        self.data = load_story_timeline(root_folder)
        self._syncing = False
        self._inline_editor = None
        self._force_inspector = False
        self._selected_col = 0 if self.data["points"] else -1

        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)

        # Top action bar
        top_bar = QHBoxLayout()
        add_pt_btn = QPushButton("+ Timepoint")
        add_pt_btn.clicked.connect(lambda: self.add_timepoint())
        self.new_char_edit = QLineEdit()
        self.new_char_edit.setPlaceholderText("New character name...")
        self.new_char_edit.setMaximumWidth(180)
        self.new_char_edit.returnPressed.connect(lambda: self.add_character())
        add_ch_btn = QPushButton("+ Character")
        add_ch_btn.clicked.connect(lambda: self.add_character())
        imp_btn = QPushButton("Import Cast")
        imp_btn.setToolTip("Import character names from your Characters notes tab")
        imp_btn.clicked.connect(self.import_characters_from_notes)
        imp_tl_btn = QPushButton("Import .md")
        imp_tl_btn.setToolTip("Read .notes/timeline.md or timeline.md and merge into the grid")
        imp_tl_btn.clicked.connect(self.import_from_timeline_md)
        exp_tl_btn = QPushButton("Export .md")
        exp_tl_btn.setToolTip("Write this grid back to .notes/timeline.md as a Markdown table")
        exp_tl_btn.clicked.connect(self.export_to_timeline_md)
        self.unassigned_btn = QPushButton("Unassigned: 0")
        self.unassigned_btn.setToolTip("Show chapters not yet assigned to a timepoint")
        self.unassigned_btn.clicked.connect(self._show_unassigned_menu)
        self.move_left_btn = QPushButton("←")
        self.move_left_btn.setToolTip("Move selected timepoint left")
        self.move_left_btn.setFixedWidth(30)
        self.move_left_btn.clicked.connect(lambda: self.move_selected_timepoint(-1))
        self.move_right_btn = QPushButton("→")
        self.move_right_btn.setToolTip("Move selected timepoint right")
        self.move_right_btn.setFixedWidth(30)
        self.move_right_btn.clicked.connect(lambda: self.move_selected_timepoint(1))
        self.del_pt_btn = QPushButton("Delete")
        self.del_pt_btn.setToolTip("Delete selected timepoint")
        self.del_pt_btn.clicked.connect(self.delete_selected_timepoint)
        self.jump_btn = QPushButton("Open Chapter")
        self.jump_btn.clicked.connect(self.jump_to_selected_chapter)
        self._more_btn = QPushButton("⋯")
        self._more_btn.setToolTip("More timeline actions")
        self._more_btn.setFixedWidth(30)
        self._more_btn.setVisible(False)
        self._more_btn.clicked.connect(self._show_more_menu)
        self.dock_btn = None
        if self.on_toggle_dock:
            self.dock_btn = QPushButton("Pop Out" if self.dock_mode == "bottom" else "Dock Bottom")
            self.dock_btn.setToolTip("Switch Timeline between Bottom Panel and Pop-out Window")
            self.dock_btn.clicked.connect(self.on_toggle_dock)

        self._secondary_btns = [imp_btn, imp_tl_btn, exp_tl_btn, self.move_left_btn, self.move_right_btn]
        top_bar.addWidget(add_pt_btn)
        top_bar.addWidget(self.new_char_edit)
        for b in (add_ch_btn, imp_btn, imp_tl_btn, exp_tl_btn, self.unassigned_btn, self.move_left_btn, self.move_right_btn, self.del_pt_btn, self._more_btn):
            top_bar.addWidget(b)
        top_bar.addStretch(1)
        top_bar.addWidget(self.jump_btn)
        if self.dock_btn:
            top_bar.addWidget(self.dock_btn)
        lay.addLayout(top_bar)

        self._filter_bar = QWidget()
        filter_row = QHBoxLayout(self._filter_bar)
        filter_row.setContentsMargins(0, 0, 0, 0)
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("Filter characters or jump to chapter / timepoint...")
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.textChanged.connect(self.apply_filter)
        self._fill_btn = QPushButton("Copy Prev Location (Ctrl+D)")
        self._fill_btn.setToolTip("Carry forward the character's previous location into the selected cell (Ctrl+D)")
        self._fill_btn.clicked.connect(self.fill_location_from_previous)
        filter_row.addWidget(self.filter_edit, 1)
        filter_row.addWidget(self._fill_btn)
        lay.addWidget(self._filter_bar)

        self._hint_lbl = QLabel(
            "Double-click character names or timepoint headers to rename/edit inline. "
            "Right-click headers for Beat Notes & chapter assignment. Drag columns or character rows to reorder. "
            "Empty cells show a faint ↳ trail from earlier columns (Ctrl+D to lock in). "
            "Double-click or right-click Row 1 to assign/open/unassign chapters."
        )
        self._hint_lbl.setWordWrap(True)
        lay.addWidget(self._hint_lbl)

        # Main horizontal swimlane grid
        self.table = QTableWidget()
        self.table.setItemDelegate(_TimelineCellDelegate(self.table))
        self.table.setEditTriggers(QAbstractItemView.AllEditTriggers)
        self.table.setAlternatingRowColors(False)
        self.table.setWordWrap(True)
        self.table.setHorizontalScrollMode(QTableWidget.ScrollPerPixel)
        self.table.setVerticalScrollMode(QTableWidget.ScrollPerPixel)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._on_cell_context_menu)
        init_cw = int(self.data.get("col_width", 195))
        self.table.horizontalHeader().setDefaultSectionSize(max(125, min(340, init_cw)))
        self.table.horizontalHeader().setMinimumSectionSize(125)
        self.table.viewport().installEventFilter(self)
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.horizontalHeader().setSectionsMovable(True)
        self.table.horizontalHeader().setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.horizontalHeader().customContextMenuRequested.connect(self._on_col_header_menu)
        self.table.horizontalHeader().sectionDoubleClicked.connect(self._on_col_header_double_clicked)
        self.table.horizontalHeader().sectionMoved.connect(self._on_col_section_moved)
        self.table.verticalHeader().setDefaultSectionSize(54)
        self.table.verticalHeader().setMinimumWidth(145)
        self.table.verticalHeader().setSectionsMovable(True)
        self.table.verticalHeader().setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.verticalHeader().customContextMenuRequested.connect(self._on_char_header_menu)
        self.table.verticalHeader().sectionDoubleClicked.connect(self._on_char_header_double_clicked)
        self.table.verticalHeader().sectionMoved.connect(self._on_row_section_moved)
        self.table.currentCellChanged.connect(self._on_cell_selected)
        self.table.cellChanged.connect(self._on_cell_edited)
        self.table.cellDoubleClicked.connect(self._on_cell_double_clicked)
        lay.addWidget(self.table, 1)

        self._sc_fill = QShortcut(QKeySequence("Ctrl+D"), self)
        self._sc_fill.activated.connect(self.fill_location_from_previous)

        # Selected timepoint inspector panel
        self._insp_frame = QFrame()
        self._insp_frame.setFrameShape(QFrame.StyledPanel)
        insp_lay = QHBoxLayout(self._insp_frame)
        insp_lay.setContentsMargins(8, 6, 8, 6)

        f1 = QFormLayout()
        self.time_edit = QLineEdit()
        self.time_edit.setPlaceholderText("e.g. Day 1 — Dawn, Act I, Year 412...")
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("Short event / beat title...")
        f1.addRow("Time / Date:", self.time_edit)
        f1.addRow("Event / Beat:", self.title_edit)

        f2 = QFormLayout()
        self.chapters_btn = QPushButton("(Unassigned)")
        self.chapters_btn.setToolTip("Click to assign or toggle multiple chapters for this timepoint")
        self.chapters_btn.clicked.connect(
            lambda: self._show_chapter_picker_menu(self._selected_col, anchor_widget=self.chapters_btn)
        )
        self.notes_edit = QLineEdit()
        self.notes_edit.setPlaceholderText("Optional beat notes / continuity details...")
        f2.addRow("Assigned Chapters:", self.chapters_btn)
        f2.addRow("Beat Notes:", self.notes_edit)

        insp_lay.addLayout(f1, 1)
        insp_lay.addLayout(f2, 1)
        lay.addWidget(self._insp_frame)

        self.time_edit.textEdited.connect(self._on_inspector_changed)
        self.title_edit.textEdited.connect(self._on_inspector_changed)
        self.notes_edit.textEdited.connect(self._on_inspector_changed)

        foot = QHBoxLayout()
        self.status_lbl = QLabel("")
        foot.addWidget(self.status_lbl, 1)
        if self.on_close:
            close_btn = QPushButton("Hide" if self.dock_mode == "bottom" else "Close")
            close_btn.clicked.connect(self.on_close)
            foot.addWidget(close_btn)
        lay.addLayout(foot)

        auto_note = ""
        if not self.data["points"]:
            parsed = parse_timeline_from_markdown(self.root_folder, chapters=self.chapters)
            if parsed["points"]:
                ap, ac, _uc = merge_parsed_timeline(self.data, parsed)
                self._selected_col = 0 if self.data["points"] else -1
                self._save()
                srcs = ", ".join(parsed["sources"])
                auto_note = f"Auto-imported {ap} timepoint(s) & {ac} character(s) from {srcs}"
        self._rebuild_table()
        if auto_note:
            self.status_lbl.setText(auto_note)
        self.update_responsive_layout()

    def _show_more_menu(self):
        menu = QMenu(self)
        menu.addAction("Import Cast", self.import_characters_from_notes)
        menu.addAction("Import Timeline.md", self.import_from_timeline_md)
        menu.addAction("Export Timeline.md", self.export_to_timeline_md)
        menu.addSeparator()
        menu.addAction("Copy Prev Location (Ctrl+D)", self.fill_location_from_previous)
        menu.addAction("Move Timepoint Left", lambda: self.move_selected_timepoint(-1))
        menu.addAction("Move Timepoint Right", lambda: self.move_selected_timepoint(1))
        menu.addSeparator()
        cw_menu = menu.addMenu("Column Width")
        cur_cw = self.table.horizontalHeader().defaultSectionSize()
        for lbl, px in (("Compact (145px)", 145), ("Normal (195px)", 195), ("Wide (270px)", 270)):
            a = cw_menu.addAction(lbl, lambda checked=False, w=px: self.set_col_width(w))
            a.setCheckable(True)
            a.setChecked(abs(cur_cw - px) <= 15)
        insp_act = menu.addAction("Show Inspector Bar")
        insp_act.setCheckable(True)
        insp_act.setChecked(self._force_inspector or not self._insp_frame.isHidden())
        insp_act.triggered.connect(self._toggle_force_inspector)
        menu.exec(self._more_btn.mapToGlobal(self._more_btn.rect().bottomLeft()))

    def set_col_width(self, px):
        w = max(125, min(340, int(px)))
        self.data["col_width"] = w
        hh = self.table.horizontalHeader()
        hh.setDefaultSectionSize(w)
        for c in range(self.table.columnCount()):
            self.table.setColumnWidth(c, w)
        self._save()
        self.status_lbl.setText(f"Timeline column width: {w}px")

    def eventFilter(self, obj, event):
        if obj is self.table.viewport() and event.type() == QEvent.Wheel and (event.modifiers() & Qt.ControlModifier):
            delta = 20 if event.angleDelta().y() > 0 else -20
            self.set_col_width(self.table.horizontalHeader().defaultSectionSize() + delta)
            return True
        return super().eventFilter(obj, event)

    def _toggle_force_inspector(self):
        self._force_inspector = not self._force_inspector
        self.update_responsive_layout()

    def update_responsive_layout(self, width=None, height=None):
        w = self.width() if width is None else width
        h = self.height() if height is None else height
        if w <= 0 and h <= 0:
            return
        compact = (w > 0 and w < 860) or (h > 0 and h < 300)
        very_narrow = (w > 0 and w < 620)
        very_short = (h > 0 and h < 225)
        hide_insp = (not self._force_inspector) and ((h > 0 and h < 360) or (w > 0 and w < 780))
        self._hint_lbl.setVisible(not compact)
        for b in self._secondary_btns:
            b.setVisible(not compact)
        self._fill_btn.setVisible(not compact)
        self._more_btn.setVisible(compact or hide_insp)
        self.new_char_edit.setVisible(not very_narrow)
        self.del_pt_btn.setVisible(not very_narrow)
        self._filter_bar.setVisible(not very_short)
        self._insp_frame.setVisible(not hide_insp)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_responsive_layout()

    def _save(self):
        save_story_timeline(self.root_folder, self.data)

    def set_chapters(self, chapters):
        self.chapters = list(chapters) if chapters else []
        self._update_unassigned_badge()
        self._sync_inspector()

    def reload_from_disk(self, chapters=None, theme=None):
        self.data = load_story_timeline(self.root_folder)
        if chapters is not None:
            self.chapters = list(chapters)
        if theme is not None:
            self.theme = theme
        init_cw = int(self.data.get("col_width", self.table.horizontalHeader().defaultSectionSize()))
        self.table.horizontalHeader().setDefaultSectionSize(max(125, min(340, init_cw)))
        self._rebuild_table()
        self.update_responsive_layout()

    def _rebuild_table(self):
        self._syncing = True
        try:
            chars = self.data["characters"]
            pts = self.data["points"]
            self.table.clear()
            self.table.setRowCount(1 + len(chars))
            self.table.setColumnCount(len(pts))

            # Horizontal headers (Timepoints)
            col_headers = []
            for i, pt in enumerate(pts):
                t_lbl = pt.get("time_label") or f"Point {i + 1}"
                ev = pt.get("title", "")
                col_headers.append(f"{t_lbl}\n{ev}" if ev else t_lbl)
            self.table.setHorizontalHeaderLabels(col_headers)
            for i, pt in enumerate(pts):
                hh_item = self.table.horizontalHeaderItem(i)
                if hh_item:
                    self._update_col_header_tooltip(i, pt, hh_item)

            # Vertical headers (Row 0 = Assigned Chapters, Rows 1..N = Characters)
            v_headers = ["Assigned Chapters"] + [c.get("name", "Character") for c in chars]
            self.table.setVerticalHeaderLabels(v_headers)
            for idx, c in enumerate(chars):
                vh_item = self.table.verticalHeaderItem(idx + 1)
                if vh_item:
                    vh_item.setForeground(QBrush(QColor(c.get("color", CHAR_PALETTE[idx % len(CHAR_PALETTE)]))))
                    f = QFont("Sans", 10)
                    f.setBold(True)
                    vh_item.setFont(f)

            accent = self.theme.get("accent", "#89b4fa")
            muted = self.theme.get("muted", "#888888")

            # Populate cells (with faint carry-forward ghost trail on empty cells)
            last_seen = {c["id"]: "" for c in chars}
            max_ch = 1
            for col, pt in enumerate(pts):
                chs = get_point_chapters(pt)
                max_ch = max(max_ch, len(chs))
                if len(chs) >= 3:
                    ch_txt = "\n".join(f"• {os.path.splitext(os.path.basename(c))[0]}" for c in chs)
                else:
                    ch_txt = "\n".join(f"• {c}" for c in chs) if chs else "(Unassigned)"
                ch_item = QTableWidgetItem(ch_txt)
                ch_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                ch_item.setTextAlignment(Qt.AlignCenter)
                f_ch = QFont("Sans", 9)
                f_ch.setBold(bool(chs))
                ch_item.setFont(f_ch)
                ch_item.setForeground(QBrush(QColor(accent if chs else muted)))
                if chs:
                    c_bg = QColor(accent)
                    c_bg.setAlpha(32)
                    ch_item.setBackground(QBrush(c_bg))
                    listed = "\n".join(f"• {c}" for c in chs)
                    ch_item.setToolTip(f"{listed}\nDouble-click to open/manage • Right-click to add/remove chapters")
                else:
                    ch_item.setToolTip("Double-click or right-click to assign chapter(s)")
                self.table.setItem(0, col, ch_item)

                locs = pt.get("locations", {})
                for r_idx, ch_obj in enumerate(chars):
                    cid = ch_obj["id"]
                    val = locs.get(cid, "").strip()
                    if val:
                        last_seen[cid] = val
                        it = QTableWidgetItem(val)
                        it.setData(Qt.UserRole, "real")
                        it.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                        col_c = QColor(ch_obj.get("color", CHAR_PALETTE[r_idx % len(CHAR_PALETTE)]))
                        col_c.setAlpha(38)
                        it.setBackground(QBrush(col_c))
                    elif last_seen.get(cid):
                        it = QTableWidgetItem(f"↳ {last_seen[cid]}")
                        it.setData(Qt.UserRole, "ghost")
                        it.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                        f_g = QFont("Sans", 9)
                        f_g.setItalic(True)
                        it.setFont(f_g)
                        it.setForeground(QBrush(QColor(muted)))
                        it.setToolTip("Carried forward from earlier timepoint (Ctrl+D to lock in, or type to override)")
                    else:
                        it = QTableWidgetItem("")
                        it.setData(Qt.UserRole, "real")
                        it.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                    self.table.setItem(r_idx + 1, col, it)

            self.table.setRowHeight(0, min(112, max(42, 22 * max(1, max_ch) + 14)))
            if pts:
                self._selected_col = max(0, min(self._selected_col, len(pts) - 1))
                self.table.setCurrentCell(0, self._selected_col)
            else:
                self._selected_col = -1
        finally:
            self._syncing = False

        self._update_unassigned_badge()
        self._sync_inspector()
        if hasattr(self, "filter_edit") and self.filter_edit.text().strip():
            self.apply_filter(self.filter_edit.text())
        self.status_lbl.setText(f"{len(self.data['points'])} timepoint(s)  •  {len(self.data['characters'])} character(s)")

    def get_unassigned_chapters(self):
        assigned = set()
        for pt in self.data["points"]:
            assigned.update(get_point_chapters(pt))
        return [c for c in self.chapters if c not in assigned]

    def _update_unassigned_badge(self):
        if not hasattr(self, "unassigned_btn"):
            return
        un = self.get_unassigned_chapters()
        if un:
            self.unassigned_btn.setText(f"Unassigned: {len(un)}")
        else:
            self.unassigned_btn.setText("All placed ✓")

    def _show_unassigned_menu(self):
        un = self.get_unassigned_chapters()
        pts = self.data["points"]
        menu = QMenu(self)
        if not un:
            act = menu.addAction("Every project chapter is assigned!")
            act.setEnabled(False)
        else:
            has_sel = 0 <= self._selected_col < len(pts)
            sel_lbl = (pts[self._selected_col].get("time_label") or f"Point {self._selected_col + 1}") if has_sel else ""
            for ch_rel in un:
                label = f"Add to '{sel_lbl}': {ch_rel}" if has_sel else f"New Timepoint: {ch_rel}"
                menu.addAction(
                    label,
                    lambda checked=False, r=ch_rel: self._assign_chapter_quick(r),
                )
            if has_sel:
                new_menu = menu.addMenu("New Timepoint for")
                for ch_rel in un:
                    new_menu.addAction(
                        ch_rel,
                        lambda checked=False, r=ch_rel: self._assign_chapter_quick(r, force_new=True),
                    )
        menu.exec(self.unassigned_btn.mapToGlobal(self.unassigned_btn.rect().bottomLeft()))

    def _assign_chapter_quick(self, ch_rel, force_new=False):
        pts = self.data["points"]
        if not force_new and 0 <= self._selected_col < len(pts):
            self._toggle_col_chapter(self._selected_col, ch_rel, force_add=True)
            self.status_lbl.setText(f"Added {ch_rel} to '{pts[self._selected_col].get('time_label', '')}'.")
        else:
            base = os.path.splitext(os.path.basename(ch_rel))[0]
            self.add_timepoint(time_label=f"Day {len(pts) + 1}", title=base, chapter_rel=ch_rel)
            self.status_lbl.setText(f"Created timepoint for {ch_rel}.")

    def apply_filter(self, query):
        q = (query or "").strip().lower()
        chars = self.data["characters"]
        pts = self.data["points"]
        for r_idx, ch_obj in enumerate(chars):
            if not q:
                self.table.setRowHidden(r_idx + 1, False)
                continue
            cname = ch_obj.get("name", "").lower()
            cid = ch_obj["id"]
            hit = q in cname or any(q in pt.get("locations", {}).get(cid, "").lower() for pt in pts)
            self.table.setRowHidden(r_idx + 1, not hit)
        if q:
            for col, pt in enumerate(pts):
                hay = f"{pt.get('time_label', '')} {pt.get('title', '')} {' '.join(get_point_chapters(pt))} {pt.get('notes', '')}".lower()
                if q in hay:
                    self._selected_col = col
                    self.table.scrollToItem(self.table.item(0, col), QAbstractItemView.PositionAtCenter)
                    self._sync_inspector()
                    break

    def fill_location_from_previous(self):
        row = self.table.currentRow()
        col = self.table.currentColumn()
        if row < 1 or col < 1:
            return
        chars = self.data["characters"]
        pts = self.data["points"]
        if not (0 <= row - 1 < len(chars) and 0 <= col < len(pts)):
            return
        cid = chars[row - 1]["id"]
        prev_loc = ""
        for prev_c in range(col - 1, -1, -1):
            v = pts[prev_c].get("locations", {}).get(cid, "").strip()
            if v:
                prev_loc = v
                break
        if not prev_loc:
            self.status_lbl.setText("No earlier location found for this character to carry forward.")
            return
        pts[col].setdefault("locations", {})[cid] = prev_loc
        self._save()
        self._rebuild_table()

        self.table.setCurrentCell(row, col)
        self.status_lbl.setText(f"Carried forward '{prev_loc}' for {chars[row - 1]['name']}.")

    def export_to_timeline_md(self):
        out_p = export_timeline_to_markdown(self.root_folder, self.data)
        self.status_lbl.setText(f"Exported {len(self.data['points'])} timepoint(s) to .notes/timeline.md")
        if self.on_timeline_md_exported:
            self.on_timeline_md_exported()
        return out_p

    def _sync_inspector(self):
        self._syncing = True
        try:
            pts = self.data["points"]
            valid = 0 <= self._selected_col < len(pts)
            for w in (self.time_edit, self.title_edit, self.chapters_btn, self.notes_edit, self.del_pt_btn):
                w.setEnabled(valid)
            self.move_left_btn.setEnabled(valid and self._selected_col > 0)
            self.move_right_btn.setEnabled(valid and self._selected_col < len(pts) - 1)
            if valid:
                pt = pts[self._selected_col]
                self.time_edit.setText(pt.get("time_label", ""))
                self.title_edit.setText(pt.get("title", ""))
                self.notes_edit.setText(pt.get("notes", ""))
                chs = get_point_chapters(pt)
                if not chs:
                    self.chapters_btn.setText("(Unassigned)")
                    self.chapters_btn.setToolTip("Click to assign one or more chapters")
                elif len(chs) == 1:
                    self.chapters_btn.setText(chs[0])
                    self.chapters_btn.setToolTip(f"{chs[0]}\nClick to add or remove chapters")
                else:
                    self.chapters_btn.setText(f"{chs[0]} (+{len(chs) - 1} more)")
                    self.chapters_btn.setToolTip("\n".join(chs) + "\nClick to add or remove chapters")
                self.jump_btn.setEnabled(bool(chs and self.on_jump_chapter))
            else:
                self.time_edit.clear()
                self.title_edit.clear()
                self.notes_edit.clear()
                self.chapters_btn.setText("(Unassigned)")
                self.chapters_btn.setToolTip("Click to assign one or more chapters")
                self.jump_btn.setEnabled(False)
        finally:
            self._syncing = False

    def _on_cell_selected(self, _row, col, _prev_r, _prev_c):
        if self._syncing or col < 0:
            return
        self._selected_col = col
        self._sync_inspector()

    def _on_inspector_changed(self):
        if self._syncing:
            return
        pts = self.data["points"]
        if not (0 <= self._selected_col < len(pts)):
            return
        pt = pts[self._selected_col]
        pt["time_label"] = self.time_edit.text().strip()
        pt["title"] = self.title_edit.text().strip()
        pt["notes"] = self.notes_edit.text().strip()
        self._save()

        # Update column header and tooltip in place without losing focus
        self._syncing = True
        try:
            t_lbl = pt["time_label"] or f"Point {self._selected_col + 1}"
            ev = pt["title"]
            hdr = self.table.horizontalHeaderItem(self._selected_col)
            if hdr:
                hdr.setText(f"{t_lbl}\n{ev}" if ev else t_lbl)
                self._update_col_header_tooltip(self._selected_col, pt, hdr)
            self.jump_btn.setEnabled(bool(get_point_chapters(pt) and self.on_jump_chapter))
        finally:
            self._syncing = False

    def _on_cell_edited(self, row, col):
        if self._syncing or row < 1:
            return
        chars = self.data["characters"]
        pts = self.data["points"]
        if not (0 <= row - 1 < len(chars) and 0 <= col < len(pts)):
            return
        ch_obj = chars[row - 1]
        pt = pts[col]
        it = self.table.item(row, col)
        val = it.text().strip() if it else ""
        if val.startswith("↳ "):
            val = val[2:].strip()
        pt.setdefault("locations", {})
        if val:
            pt["locations"][ch_obj["id"]] = val
        else:
            pt["locations"].pop(ch_obj["id"], None)
        self._save()
        QTimer.singleShot(0, self._rebuild_ghosts_only)

    def _rebuild_ghosts_only(self):
        if self._syncing:
            return
        self._syncing = True
        try:
            chars = self.data["characters"]
            pts = self.data["points"]
            muted = self.theme.get("muted", "#888888")
            last_seen = {c["id"]: "" for c in chars}
            for col, pt in enumerate(pts):
                locs = pt.get("locations", {})
                for r_idx, ch_obj in enumerate(chars):
                    cid = ch_obj["id"]
                    it = self.table.item(r_idx + 1, col)
                    if not it:
                        continue
                    val = locs.get(cid, "").strip()
                    if val:
                        last_seen[cid] = val
                        it.setText(val)
                        it.setData(Qt.UserRole, "real")
                        it.setFont(QFont("Sans", 9))
                        it.setForeground(QBrush())
                        col_c = QColor(ch_obj.get("color", CHAR_PALETTE[r_idx % len(CHAR_PALETTE)]))
                        col_c.setAlpha(38)
                        it.setBackground(QBrush(col_c))
                    elif last_seen.get(cid):
                        it.setText(f"↳ {last_seen[cid]}")
                        it.setData(Qt.UserRole, "ghost")
                        f_g = QFont("Sans", 9)
                        f_g.setItalic(True)
                        it.setFont(f_g)
                        it.setForeground(QBrush(QColor(muted)))
                        it.setBackground(QBrush())
                    else:
                        it.setText("")
                        it.setData(Qt.UserRole, "real")
                        it.setBackground(QBrush())
        finally:
            self._syncing = False

    def _on_cell_context_menu(self, pos):
        it = self.table.itemAt(pos)
        if not it:
            return
        row, col = it.row(), it.column()
        if not (0 <= col < len(self.data["points"])):
            return
        self._selected_col = col
        menu = QMenu(self)
        if row == 0:
            chs = get_point_chapters(self.data["points"][col])
            if chs and self.on_jump_chapter:
                if len(chs) == 1:
                    menu.addAction(f"Open '{chs[0]}'", lambda checked=False, r=chs[0]: self._open_specific_chapter(r))
                else:
                    open_menu = menu.addMenu("Open Chapter")
                    for c_rel in chs:
                        open_menu.addAction(c_rel, lambda checked=False, r=c_rel: self._open_specific_chapter(r))
            assign_menu = menu.addMenu("Assign / Toggle Chapters")
            self._populate_assign_chapters_menu(assign_menu, col)
            if chs:
                menu.addAction("Clear All Chapters", lambda checked=False, c=col: self._set_col_chapters(c, []))
        else:
            menu.addAction("Copy Location from Previous (Ctrl+D)", lambda: (self.table.setCurrentCell(row, col), self.fill_location_from_previous()))
            menu.addAction("Clear Location", lambda checked=False, r=row, c=col: self._clear_cell_location(r, c))
        menu.exec(self.table.viewport().mapToGlobal(pos))

    def _set_col_chapters(self, col, ch_list):
        if 0 <= col < len(self.data["points"]):
            set_point_chapters(self.data["points"][col], ch_list)
            self._save()
            self._rebuild_table()

    def _toggle_col_chapter(self, col, ch_rel, force_add=False):
        if not (0 <= col < len(self.data["points"])) or not ch_rel:
            return
        chs = get_point_chapters(self.data["points"][col])
        if ch_rel in chs:
            if not force_add:
                chs.remove(ch_rel)
        else:
            chs.append(ch_rel)
        self._set_col_chapters(col, chs)

    def _set_col_chapter(self, col, ch_rel):
        self._set_col_chapters(col, [ch_rel] if ch_rel else [])

    def _populate_assign_chapters_menu(self, menu, col):
        assigned = set(get_point_chapters(self.data["points"][col])) if 0 <= col < len(self.data["points"]) else set()
        if not self.chapters:
            empty_act = menu.addAction("(No chapters in project)")
            empty_act.setEnabled(False)
            return
        for c_rel in self.chapters:
            act = menu.addAction(c_rel)
            act.setCheckable(True)
            act.setChecked(c_rel in assigned)
            act.triggered.connect(lambda checked=False, r=c_rel, c=col: self._toggle_col_chapter(c, r))

    def _clear_cell_location(self, row, col):
        if row >= 1 and 0 <= row - 1 < len(self.data["characters"]) and 0 <= col < len(self.data["points"]):
            cid = self.data["characters"][row - 1]["id"]
            self.data["points"][col].get("locations", {}).pop(cid, None)
            self._save()
            self._rebuild_ghosts_only()

    def _update_col_header_tooltip(self, idx, pt, hh_item=None):
        item = hh_item or self.table.horizontalHeaderItem(idx)
        if not item:
            return
        parts = [f"Time: {pt.get('time_label') or f'Point {idx + 1}'}"]
        if pt.get("title"):
            parts.append(f"Event: {pt['title']}")
        chs = get_point_chapters(pt)
        if chs:
            parts.append(f"Chapters: {', '.join(chs)}")
        if pt.get("notes"):
            parts.append(f"Notes: {pt['notes']}")
        parts.append("Double-click to edit Time / Event • Right-click for Beat Notes & Chapters")
        item.setToolTip("\n".join(parts))

    def _on_col_header_menu(self, pos):
        col = self.table.horizontalHeader().logicalIndexAt(pos)
        pts = self.data["points"]
        if not (0 <= col < len(pts)):
            return
        self._selected_col = col
        self.table.setCurrentCell(0, col)
        self._sync_inspector()
        pt = pts[col]
        chs = get_point_chapters(pt)
        menu = QMenu(self)
        menu.addAction("Edit Time / Event", lambda c=col: self._on_col_header_double_clicked(c))
        menu.addAction("Edit Beat Notes...", lambda c=col: self._edit_col_notes(c))
        if chs and self.on_jump_chapter:
            if len(chs) == 1:
                menu.addAction(f"Open '{chs[0]}'", lambda checked=False, r=chs[0]: self._open_specific_chapter(r))
            else:
                open_menu = menu.addMenu("Open Chapter")
                for c_rel in chs:
                    open_menu.addAction(c_rel, lambda checked=False, r=c_rel: self._open_specific_chapter(r))
        assign_menu = menu.addMenu("Assign / Toggle Chapters")
        self._populate_assign_chapters_menu(assign_menu, col)
        if chs:
            menu.addAction("Clear All Chapters", lambda checked=False, c=col: self._set_col_chapters(c, []))
        menu.addSeparator()
        if col > 0:
            menu.addAction("Move Left", lambda: self.move_selected_timepoint(-1))
        if col < len(pts) - 1:
            menu.addAction("Move Right", lambda: self.move_selected_timepoint(1))
        menu.addAction("Delete Timepoint", self.delete_selected_timepoint)
        menu.exec(self.table.horizontalHeader().mapToGlobal(pos))

    def _edit_col_notes(self, col):
        pts = self.data["points"]
        if not (0 <= col < len(pts)):
            return
        cur = pts[col].get("notes", "")
        lbl = pts[col].get("time_label") or f"Point {col + 1}"
        txt, ok = QInputDialog.getText(self, f"Beat Notes — {lbl}", "Beat notes / continuity details:", text=cur)
        if ok:
            pts[col]["notes"] = txt.strip()
            self._save()
            self._update_col_header_tooltip(col, pts[col])
            self._sync_inspector()
            self.status_lbl.setText(f"Updated beat notes for '{lbl}'.")

    def _show_chapter_picker_menu(self, col, anchor_widget=None):
        pts = self.data["points"]
        if not (0 <= col < len(pts)):
            return
        menu = QMenu(self)
        self._populate_assign_chapters_menu(menu, col)
        chs = get_point_chapters(pts[col])
        if chs:
            menu.addSeparator()
            menu.addAction("Clear All Chapters", lambda checked=False, c=col: self._set_col_chapters(c, []))
        if anchor_widget is not None:
            pos = anchor_widget.mapToGlobal(anchor_widget.rect().bottomLeft())
        else:
            idx = self.table.model().index(0, col)
            rect = self.table.visualRect(idx)
            pos = self.table.viewport().mapToGlobal(rect.bottomLeft())
        menu.exec(pos)

    def _on_col_header_double_clicked(self, col):
        pts = self.data["points"]
        if not (0 <= col < len(pts)):
            return
        self._selected_col = col
        self.table.setCurrentCell(0, col)
        self._sync_inspector()
        hh = self.table.horizontalHeader()
        if self._inline_editor is not None:
            self._inline_editor.deleteLater()
            self._inline_editor = None
        pt = pts[col]
        t_lbl = pt.get("time_label", "").strip()
        ev = pt.get("title", "").strip()
        prefill = f"{t_lbl} — {ev}" if (t_lbl and ev) else (t_lbl or ev)
        x = hh.sectionViewportPosition(col)
        w = hh.sectionSize(col)
        ed = QLineEdit(prefill, hh.viewport())
        ed.setPlaceholderText("Time / Date — Event Title")
        ed.setGeometry(x + 2, 2, max(120, w - 4), max(24, hh.height() - 4))
        ed.selectAll()
        ed.show()
        ed.setFocus()
        self._inline_editor = ed
        done = {"saved": False}

        def _commit():
            if done["saved"]:
                return
            done["saved"] = True
            raw = ed.text().strip()
            ed.deleteLater()
            self._inline_editor = None
            if not raw:
                return
            new_time, new_title = _split_heading_time_title(raw)
            if new_time != pt.get("time_label", "") or new_title != pt.get("title", ""):
                pt["time_label"] = new_time
                pt["title"] = new_title
                self._save()
                self._rebuild_table()
                summary = f"{new_time} — {new_title}" if new_title else new_time
                self.status_lbl.setText(f"Updated timepoint to '{summary}'.")

        ed.editingFinished.connect(_commit)

    def _on_char_header_double_clicked(self, row):
        if row < 1 or row - 1 >= len(self.data["characters"]):
            return
        idx = row - 1
        vh = self.table.verticalHeader()
        if self._inline_editor is not None:
            self._inline_editor.deleteLater()
            self._inline_editor = None
        y = vh.sectionViewportPosition(row)
        h = vh.sectionSize(row)
        ed = QLineEdit(self.data["characters"][idx]["name"], vh.viewport())
        ed.setGeometry(2, y + 2, max(80, vh.width() - 4), max(22, h - 4))
        ed.selectAll()
        ed.show()
        ed.setFocus()
        self._inline_editor = ed
        done = {"saved": False}

        def _commit():
            if done["saved"]:
                return
            done["saved"] = True
            new_name = ed.text().strip()
            ed.deleteLater()
            self._inline_editor = None
            if new_name and new_name != self.data["characters"][idx]["name"]:
                self.data["characters"][idx]["name"] = new_name
                self._save()
                self._rebuild_table()
                self.status_lbl.setText(f"Renamed character to '{new_name}'.")

        ed.editingFinished.connect(_commit)

    def _on_col_section_moved(self, logical, old_visual, new_visual):
        if self._syncing:
            return
        pts = self.data["points"]
        if 0 <= old_visual < len(pts) and 0 <= new_visual < len(pts) and old_visual != new_visual:
            moved = pts.pop(old_visual)
            pts.insert(new_visual, moved)
            self._selected_col = new_visual
            self._save()
            QTimer.singleShot(0, self._rebuild_table)

    def _on_row_section_moved(self, logical, old_visual, new_visual):
        if self._syncing:
            return
        chars = self.data["characters"]
        # Prevent Row 0 (Assigned Chapter) from being moved or displaced
        if old_visual == 0 or new_visual == 0:
            QTimer.singleShot(0, self._rebuild_table)
            return
        oi, ni = old_visual - 1, new_visual - 1
        if 0 <= oi < len(chars) and 0 <= ni < len(chars) and oi != ni:
            moved = chars.pop(oi)
            chars.insert(ni, moved)
            self._save()
            QTimer.singleShot(0, self._rebuild_table)

    def _on_cell_double_clicked(self, row, col):
        if row == 0 and 0 <= col < len(self.data["points"]):
            self._selected_col = col
            chs = get_point_chapters(self.data["points"][col])
            if not chs:
                self._show_chapter_picker_menu(col)
            elif len(chs) == 1 and self.on_jump_chapter:
                self._open_specific_chapter(chs[0])
            else:
                menu = QMenu(self)
                if self.on_jump_chapter:
                    for c_rel in chs:
                        menu.addAction(f"Open '{c_rel}'", lambda checked=False, r=c_rel: self._open_specific_chapter(r))
                    menu.addSeparator()
                assign_menu = menu.addMenu("Assign / Toggle Chapters")
                self._populate_assign_chapters_menu(assign_menu, col)
                menu.addAction("Clear All Chapters", lambda checked=False, c=col: self._set_col_chapters(c, []))
                idx = self.table.model().index(0, col)
                rect = self.table.visualRect(idx)
                menu.exec(self.table.viewport().mapToGlobal(rect.bottomLeft()))

    def add_timepoint(self, time_label="", title="", chapter_rel="", chapters=None):
        interactive = not time_label
        if not time_label:
            time_label = f"Day {len(self.data['points']) + 1}"
        init_chs = list(chapters) if chapters is not None else ([chapter_rel] if chapter_rel else [])
        pt = {
            "id": uuid.uuid4().hex[:8],
            "time_label": time_label,
            "title": title,
            "locations": {},
            "notes": "",
        }
        set_point_chapters(pt, init_chs)
        insert_at = (self._selected_col + 1) if (0 <= self._selected_col < len(self.data["points"])) else len(self.data["points"])
        self.data["points"].insert(insert_at, pt)
        self._selected_col = insert_at
        self._save()
        self._rebuild_table()

        if interactive:
            if self._insp_frame.isVisible():
                self.time_edit.setFocus()
                self.time_edit.selectAll()
            else:
                QTimer.singleShot(0, lambda c=insert_at: self._on_col_header_double_clicked(c))

    def add_character(self, name=""):
        if not name:
            name = self.new_char_edit.text().strip()
            if name:
                self.new_char_edit.clear()
            else:
                name = f"Character {len(self.data['characters']) + 1}"
        color = CHAR_PALETTE[len(self.data["characters"]) % len(CHAR_PALETTE)]
        self.data["characters"].append({
            "id": uuid.uuid4().hex[:8],
            "name": name,
            "color": color,
        })
        self._save()
        self._rebuild_table()


    def import_from_timeline_md(self):
        parsed = parse_timeline_from_markdown(self.root_folder, chapters=self.chapters)
        if not parsed["points"] and not parsed["characters"]:
            self.status_lbl.setText("No timeline entries found in .notes/timeline.md or timeline.md.")
            return
        ap, ac, uc = merge_parsed_timeline(self.data, parsed)
        if ap or ac or uc:
            self._save()
            self._rebuild_table()
            srcs = ", ".join(parsed["sources"])
            self.status_lbl.setText(f"Imported from {srcs}: +{ap} timepoint(s), +{ac} character(s), {uc} field(s) filled.")
        else:
            self.status_lbl.setText("Timeline is already up to date with timeline.md.")

    def import_characters_from_notes(self):
        found = parse_character_names_from_notes(self.root_folder)
        existing = {c.get("name", "").lower() for c in self.data["characters"]}
        added = 0
        for name in found:
            if name.lower() not in existing:
                color = CHAR_PALETTE[len(self.data["characters"]) % len(CHAR_PALETTE)]
                self.data["characters"].append({"id": uuid.uuid4().hex[:8], "name": name, "color": color})
                existing.add(name.lower())
                added += 1
        if added:
            self._save()
            self._rebuild_table()
            self.status_lbl.setText(f"Imported {added} character(s) from Characters notes.")
        else:
            self.status_lbl.setText("No new characters found in Characters notes (use # Name or - **Name**).")

    def move_selected_timepoint(self, delta):
        pts = self.data["points"]
        c = self._selected_col
        nxt = c + delta
        if 0 <= c < len(pts) and 0 <= nxt < len(pts):
            pts[c], pts[nxt] = pts[nxt], pts[c]
            self._selected_col = nxt
            self._save()
            self._rebuild_table()

    def delete_selected_timepoint(self):
        pts = self.data["points"]
        if not (0 <= self._selected_col < len(pts)):
            return
        lbl = pts[self._selected_col].get("time_label") or f"Point {self._selected_col + 1}"
        if QMessageBox.question(self, "Delete Timepoint", f"Remove '{lbl}' from the timeline?") != QMessageBox.Yes:
            return
        pts.pop(self._selected_col)
        self._selected_col = min(self._selected_col, len(pts) - 1)
        self._save()
        self._rebuild_table()


    def _open_specific_chapter(self, ch_rel):
        if ch_rel and self.on_jump_chapter:
            self.on_jump_chapter(ch_rel)
            win = self.window()
            if win is not None and win.parent() is not None:
                win.parent().raise_()
                win.parent().activateWindow()

    def jump_to_selected_chapter(self):
        pts = self.data["points"]
        if not (0 <= self._selected_col < len(pts)):
            return
        chs = get_point_chapters(pts[self._selected_col])
        if not chs or not self.on_jump_chapter:
            return
        if len(chs) == 1:
            self._open_specific_chapter(chs[0])
        else:
            menu = QMenu(self)
            for c_rel in chs:
                menu.addAction(c_rel, lambda checked=False, r=c_rel: self._open_specific_chapter(r))
            menu.exec(self.jump_btn.mapToGlobal(self.jump_btn.rect().bottomLeft()))

    def _on_char_header_menu(self, pos):
        row = self.table.verticalHeader().logicalIndexAt(pos)
        if row < 1 or row - 1 >= len(self.data["characters"]):
            return
        idx = row - 1
        menu = QMenu(self)
        menu.addAction("Rename Character...", lambda: self._rename_character(idx))
        menu.addAction("Cycle Color", lambda: self._cycle_char_color(idx))
        if idx > 0:
            menu.addAction("Move Up", lambda: self._move_character(idx, -1))
        if idx < len(self.data["characters"]) - 1:
            menu.addAction("Move Down", lambda: self._move_character(idx, 1))
        menu.addSeparator()
        menu.addAction("Remove Character", lambda: self._remove_character(idx))
        menu.exec(self.table.verticalHeader().mapToGlobal(pos))

    def _rename_character(self, idx):
        cur = self.data["characters"][idx]["name"]
        txt, ok = QInputDialog.getText(self, "Rename Character", "Character name:", text=cur)
        if ok and txt.strip():
            self.data["characters"][idx]["name"] = txt.strip()
            self._save()
            self._rebuild_table()

    def _cycle_char_color(self, idx):
        cur = self.data["characters"][idx].get("color", CHAR_PALETTE[0])
        nxt = CHAR_PALETTE[(CHAR_PALETTE.index(cur) + 1) % len(CHAR_PALETTE)] if cur in CHAR_PALETTE else CHAR_PALETTE[0]
        self.data["characters"][idx]["color"] = nxt
        self._save()
        self._rebuild_table()


    def _move_character(self, idx, delta):
        chars = self.data["characters"]
        nxt = idx + delta
        if 0 <= nxt < len(chars):
            chars[idx], chars[nxt] = chars[nxt], chars[idx]
            self._save()
            self._rebuild_table()

    def _remove_character(self, idx):
        ch = self.data["characters"][idx]
        if QMessageBox.question(self, "Remove Character", f"Remove '{ch['name']}' from the timeline?") != QMessageBox.Yes:
            return
        cid = ch["id"]
        self.data["characters"].pop(idx)
        for pt in self.data["points"]:
            pt.get("locations", {}).pop(cid, None)
        self._save()
        self._rebuild_table()



class TimelineDialog(QDialog):
    """Pop-out tool window wrapper around TimelineWidget."""

    def __init__(
        self,
        parent,
        root_folder,
        chapters=None,
        on_jump_chapter=None,
        theme=None,
        on_timeline_md_exported=None,
        on_toggle_dock=None,
    ):
        super().__init__(parent)
        self.setWindowFlags(self.windowFlags() | Qt.Tool)
        self.setWindowTitle("Story Timeline — Characters & Chapters")
        self.resize(1160, 680)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.widget = TimelineWidget(
            self,
            root_folder,
            chapters=chapters,
            on_jump_chapter=on_jump_chapter,
            theme=theme,
            on_timeline_md_exported=on_timeline_md_exported,
            on_toggle_dock=on_toggle_dock,
            dock_mode="popout",
            on_close=self.accept,
        )
        lay.addWidget(self.widget)

    def __getattr__(self, name):
        w = self.__dict__.get("widget")
        if w is not None:
            return getattr(w, name)
        raise AttributeError(name)
