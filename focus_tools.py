"""Focus, re-entry, calm-drafting, and single-instance helpers for Quire.

Volatile local UI state (per-file cursor positions and next-step breadcrumbs)
lives in the local OS config directory (`<desktop_id>_state.json`), never inside
`.project_wordlog.json`, so cloud backup syncs do not churn or conflict across
machines.
"""

import datetime
import json
import os
import re

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QVBoxLayout,
)

from edition import IS_PUBLIC, PROFILE, atomic_write_json, atomic_write_text, get_config_file_path

_LOOKUP_RE = re.compile(r"\[\[LOOKUP:\s*([^\]]*?)\s*\]\]", re.IGNORECASE)
_SPEAKER_RE = re.compile(r"^\s*(?:[*_]{0,2})([A-Z][A-Za-z0-9' -]{0,24})(?:[*_]{0,2})\s*:")
_DIALOGUE_QUOTE_RE = re.compile(r'["\u201c]([^"\u201d]*)["\u201d]')
_TASK_UNCHECKED_RE = re.compile(r"^\s*[-*]\s*\[\s\]\s+(.+?)\s*$")
_PARKING_LINE_RE = re.compile(r"^\s*[-*]\s*\[( |x|X)\]\s+(?:\[(\d{2}:\d{2})\]\s+)?(.+?)\s*$")


# ---------------------------------------------------------------------------
# Local UI state (cursor memory + breadcrumbs) — never synced in wordlog
# ---------------------------------------------------------------------------

def get_local_state_path():
    return get_config_file_path(f"{PROFILE['desktop_id']}_state.json")


def load_local_state():
    fp = get_local_state_path()
    if not os.path.isfile(fp):
        return {"projects": {}}
    try:
        with open(fp, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("projects"), dict):
            return data
    except Exception:
        pass
    return {"projects": {}}


def _save_local_state(state):
    try:
        atomic_write_json(get_local_state_path(), state, indent=2)
    except OSError:
        pass


def _project_key(root_folder):
    return os.path.realpath(root_folder) if root_folder else ""


def _norm_rel(rel_path):
    return (rel_path or "").replace("\\", "/").lstrip("/")


def _ensure_project_bucket(state, root_folder):
    key = _project_key(root_folder)
    projects = state.setdefault("projects", {})
    bucket = projects.setdefault(key, {"cursors": {}, "breadcrumbs": {}, "active_rel": ""})
    bucket.setdefault("cursors", {})
    bucket.setdefault("breadcrumbs", {})
    bucket.setdefault("active_rel", "")
    return bucket


def save_local_cursor_pos(root_folder, rel_path, line, col=0, scroll=0):
    rel = _norm_rel(rel_path)
    if not root_folder or not rel:
        return
    state = load_local_state()
    bucket = _ensure_project_bucket(state, root_folder)
    bucket["cursors"][rel] = {
        "line": max(1, int(line or 1)),
        "col": max(0, int(col or 0)),
        "scroll": max(0, int(scroll or 0)),
    }
    bucket["active_rel"] = rel
    _save_local_state(state)


def get_local_cursor_pos(root_folder, rel_path):
    rel = _norm_rel(rel_path)
    if not root_folder or not rel:
        return None
    state = load_local_state()
    bucket = state.get("projects", {}).get(_project_key(root_folder))
    if not isinstance(bucket, dict):
        return None
    entry = bucket.get("cursors", {}).get(rel)
    if not isinstance(entry, dict):
        return None
    return {
        "line": max(1, int(entry.get("line", 1) or 1)),
        "col": max(0, int(entry.get("col", 0) or 0)),
        "scroll": max(0, int(entry.get("scroll", 0) or 0)),
    }


def prune_local_cursor_state(root_folder, valid_rels):
    if not root_folder:
        return 0
    valid = {_norm_rel(r) for r in (valid_rels or []) if r}
    state = load_local_state()
    bucket = state.get("projects", {}).get(_project_key(root_folder))
    if not isinstance(bucket, dict):
        return 0
    removed = 0
    cursors = bucket.get("cursors", {})
    for rel in list(cursors.keys()):
        if rel not in valid:
            cursors.pop(rel, None)
            removed += 1
    crumbs = bucket.get("breadcrumbs", {})
    for rel in list(crumbs.keys()):
        if rel not in valid:
            crumbs.pop(rel, None)
            removed += 1
    if bucket.get("active_rel") and bucket["active_rel"] not in valid:
        bucket["active_rel"] = ""
    if removed:
        _save_local_state(state)
    return removed


def save_file_breadcrumb(root_folder, rel_path, next_step, when_where=""):
    rel = _norm_rel(rel_path)
    if not root_folder or not rel:
        return
    state = load_local_state()
    bucket = _ensure_project_bucket(state, root_folder)
    ns = (next_step or "").strip()
    ww = (when_where or "").strip()
    if not ns and not ww:
        bucket["breadcrumbs"].pop(rel, None)
    else:
        bucket["breadcrumbs"][rel] = {
            "next_step": ns,
            "when_where": ww,
            "updated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        }
        bucket["active_rel"] = rel
    _save_local_state(state)


def get_file_breadcrumb(root_folder, rel_path):
    rel = _norm_rel(rel_path)
    if not root_folder or not rel:
        return None
    state = load_local_state()
    bucket = state.get("projects", {}).get(_project_key(root_folder))
    if not isinstance(bucket, dict):
        return None
    entry = bucket.get("breadcrumbs", {}).get(rel)
    if not isinstance(entry, dict):
        return None
    return {
        "next_step": str(entry.get("next_step", "") or ""),
        "when_where": str(entry.get("when_where", "") or ""),
        "updated_at": str(entry.get("updated_at", "") or ""),
    }


def get_active_project_breadcrumb(root_folder):
    if not root_folder:
        return None
    state = load_local_state()
    bucket = state.get("projects", {}).get(_project_key(root_folder))
    if not isinstance(bucket, dict):
        return None
    crumbs = bucket.get("breadcrumbs", {})
    if not isinstance(crumbs, dict) or not crumbs:
        return None
    active_rel = bucket.get("active_rel", "")
    rel = active_rel if active_rel in crumbs else max(
        crumbs.keys(),
        key=lambda r: str(crumbs[r].get("updated_at", "")) if isinstance(crumbs[r], dict) else "",
    )
    entry = crumbs.get(rel)
    if not isinstance(entry, dict):
        return None
    ns = str(entry.get("next_step", "") or "").strip()
    if not ns:
        return None
    cur = bucket.get("cursors", {}).get(rel, {})
    return {
        "rel_path": rel,
        "next_step": ns,
        "when_where": str(entry.get("when_where", "") or "").strip(),
        "line": max(1, int(cur.get("line", 1) or 1)) if isinstance(cur, dict) else 1,
    }


def extract_reentry_context(text, line_num=1):
    """Return (context_lines, speaker_hint, suggested_next_step) around line_num."""
    lines = (text or "").splitlines()
    if not lines:
        return [], "", ""
    idx = max(0, min(len(lines) - 1, int(line_num or 1) - 1))
    non_empty = []
    for i in range(idx, -1, -1):
        s = lines[i].strip()
        if s:
            non_empty.append(s)
        if len(non_empty) >= 3:
            break
    non_empty.reverse()
    speaker = ""
    for s in reversed(non_empty):
        m = _SPEAKER_RE.match(s)
        if m:
            speaker = m.group(1).strip()
            break
    last_line = non_empty[-1] if non_empty else ""
    if speaker:
        suggestion = f"Continue {speaker}'s reply"
    elif last_line and not last_line.endswith((".", "!", "?", '"', "\u201d")):
        tail = last_line[-55:].lstrip()
        suggestion = f"Finish sentence: \u2026{tail}"
    elif last_line and _DIALOGUE_QUOTE_RE.search(last_line):
        suggestion = "Write the next beat of dialogue"
    elif last_line:
        snippet = last_line[-60:].lstrip()
        suggestion = f"Continue after: {snippet}"
    else:
        suggestion = ""
    return non_empty, speaker, suggestion


# ---------------------------------------------------------------------------
# Uni / Research Essay Micro-Chunker
# ---------------------------------------------------------------------------

def generate_essay_chunks(word_cap):
    cap = max(200, int(word_cap or 1500))
    intro = max(100, int(round(cap * 0.12 / 50.0) * 50))
    concl = max(100, int(round(cap * 0.10 / 50.0) * 50))
    body_total = max(200, cap - intro - concl)
    if cap <= 900:
        parts = [body_total // 2, body_total - body_total // 2]
    elif cap <= 2200:
        each = int(round(body_total / 3.0 / 50.0) * 50)
        parts = [each, each, max(100, body_total - 2 * each)]
    else:
        n_parts = min(6, max(4, round(body_total / 600.0)))
        each = int(round(body_total / n_parts / 50.0) * 50)
        parts = [each] * (n_parts - 1) + [max(150, body_total - each * (n_parts - 1))]

    lines = [
        "## Essay Chunks",
        f"- [ ] Draft ~{intro}w intro framing the question and thesis",
    ]
    for i, pw in enumerate(parts, start=1):
        if i == 1:
            lines.append(f"- [ ] Draft ~{pw}w on Point 1 with key evidence and citation")
        elif i == len(parts):
            lines.append(f"- [ ] Draft ~{pw}w on Point {i} addressing counter-arguments")
        else:
            lines.append(f"- [ ] Draft ~{pw}w on Point {i} connecting argument to sources")
    lines.append(f"- [ ] Draft ~{concl}w conclusion synthesizing main claim")
    lines.append("- [ ] Check citations, formatting, and trim to safe zone")
    return "\n".join(lines)


def parse_unchecked_chunks(notes_text):
    out = []
    for line in (notes_text or "").splitlines():
        m = _TASK_UNCHECKED_RE.match(line)
        if m:
            out.append(m.group(1).strip())
    return out


# ---------------------------------------------------------------------------
# Parking Lot (quick capture + sprint-end triage)
# ---------------------------------------------------------------------------

def get_parking_lot_path(root_folder):
    return os.path.join(root_folder, ".notes", "parking_lot.md")


def load_parking_lot_items(root_folder):
    fp = get_parking_lot_path(root_folder)
    if not os.path.isfile(fp):
        return []
    items = []
    try:
        with open(fp, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                m = _PARKING_LINE_RE.match(line)
                if m:
                    items.append({
                        "done": m.group(1).lower() == "x",
                        "time": m.group(2) or "",
                        "text": m.group(3).strip(),
                    })
    except OSError:
        pass
    return items


def save_parking_lot_items(root_folder, items):
    fp = get_parking_lot_path(root_folder)
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    lines = ["# Parking Lot", ""]
    for it in items:
        mark = "x" if it.get("done") else " "
        ts = f"[{it['time']}] " if it.get("time") else ""
        lines.append(f"- [{mark}] {ts}{it.get('text', '').strip()}")
    atomic_write_text(fp, "\n".join(lines) + "\n")


def append_parking_lot_item(root_folder, text):
    clean = (text or "").strip()
    if not root_folder or not clean:
        return False
    items = load_parking_lot_items(root_folder)
    items.append({
        "done": False,
        "time": datetime.datetime.now().strftime("%H:%M"),
        "text": clean,
    })
    save_parking_lot_items(root_folder, items)
    return True


class ParkingLotDialog(QDialog):
    """One-keystroke capture popup to dump intrusive thoughts without losing flow."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Parking Lot")
        self.setMinimumWidth(420)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lbl = QLabel("Park this thought for later and jump right back to writing:")
        lbl.setWordWrap(True)
        lay.addWidget(lbl)
        self.input_edit = QLineEdit()
        self.input_edit.setPlaceholderText("e.g. Check Smith 2021 page number, reply to Sam...")
        self.input_edit.returnPressed.connect(self.accept)
        lay.addWidget(self.input_edit)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Park It")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self.accept)
        row.addWidget(cancel_btn)
        row.addWidget(save_btn)
        lay.addLayout(row)

    def get_text(self):
        return self.input_edit.text().strip()


class ParkingLotTriageDialog(QDialog):
    """Review and check off parked items after a sprint or anytime."""

    def __init__(self, root_folder, parent=None):
        super().__init__(parent)
        self.root_folder = root_folder
        self.setWindowTitle("Parking Lot Triage")
        self.resize(480, 360)
        self.items = load_parking_lot_items(root_folder)

        lay = QVBoxLayout(self)
        lbl = QLabel("Tick off handled items or clear completed ones so the list stays light.")
        lbl.setWordWrap(True)
        lay.addWidget(lbl)

        self.list_widget = QListWidget()
        for it in self.items:
            ts = f"[{it['time']}] " if it.get("time") else ""
            li = QListWidgetItem(f"{ts}{it['text']}")
            li.setFlags(li.flags() | Qt.ItemIsUserCheckable)
            li.setCheckState(Qt.Checked if it.get("done") else Qt.Unchecked)
            self.list_widget.addItem(li)
        lay.addWidget(self.list_widget, 1)

        row = QHBoxLayout()
        clear_btn = QPushButton("Clear Checked")
        clear_btn.clicked.connect(self._clear_checked)
        row.addWidget(clear_btn)
        row.addStretch(1)
        close_btn = QPushButton("Save & Close")
        close_btn.setDefault(True)
        close_btn.clicked.connect(self._save_and_close)
        row.addWidget(close_btn)
        lay.addLayout(row)

    def _sync_from_ui(self):
        for i, it in enumerate(self.items):
            if i < self.list_widget.count():
                it["done"] = (self.list_widget.item(i).checkState() == Qt.Checked)

    def _clear_checked(self):
        self._sync_from_ui()
        self.items = [it for it in self.items if not it.get("done")]
        self.list_widget.clear()
        for it in self.items:
            ts = f"[{it['time']}] " if it.get("time") else ""
            li = QListWidgetItem(f"{ts}{it['text']}")
            li.setFlags(li.flags() | Qt.ItemIsUserCheckable)
            li.setCheckState(Qt.Unchecked)
            self.list_widget.addItem(li)

    def _save_and_close(self):
        self._sync_from_ui()
        save_parking_lot_items(self.root_folder, self.items)
        self.accept()


# ---------------------------------------------------------------------------
# [[LOOKUP: ...]] Scanner & Resolve Dialog
# ---------------------------------------------------------------------------

def scan_lookup_markers(root_folder, rel_paths=None, override_texts=None):
    """Scan Markdown files for `[[LOOKUP: ...]]` markers."""
    override_texts = override_texts or {}
    results = []
    if rel_paths is None:
        rel_paths = []
        if root_folder and os.path.isdir(root_folder):
            for dp, dn, fn in os.walk(root_folder):
                dn[:] = [d for d in sorted(dn) if not d.startswith(".")]
                for f in sorted(fn):
                    if f.lower().endswith(".md") and not f.startswith("."):
                        rel_paths.append(os.path.relpath(os.path.join(dp, f), root_folder).replace("\\", "/"))
    for rel in rel_paths:
        rel_n = _norm_rel(rel)
        if rel_n in override_texts:
            content = override_texts[rel_n]
        else:
            fp = os.path.join(root_folder, rel_n)
            if not os.path.isfile(fp):
                continue
            try:
                with open(fp, "r", encoding="utf-8", errors="replace") as f:
                    content = f.read()
            except OSError:
                continue
        for line_idx, line in enumerate(content.splitlines(), start=1):
            for m in _LOOKUP_RE.finditer(line):
                results.append({
                    "rel": rel_n,
                    "line": line_idx,
                    "text": m.group(1).strip() or "(blank lookup)",
                    "raw": m.group(0),
                })
    return results


class ResolveLookupsDialog(QDialog):
    """Batch-review and jump to `[[LOOKUP: ...]]` markers across the project."""

    jump_requested = Signal(str, int)
    resolve_requested = Signal(str, int, str)

    def __init__(self, entries, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Resolve Lookups")
        self.resize(560, 380)
        self.entries = list(entries)

        lay = QVBoxLayout(self)
        self.summary_lbl = QLabel("")
        lay.addWidget(self.summary_lbl)

        self.list_widget = QListWidget()
        self.list_widget.itemDoubleClicked.connect(self._jump_selected)
        lay.addWidget(self.list_widget, 1)

        row = QHBoxLayout()
        self.jump_btn = QPushButton("Jump to Marker")
        self.jump_btn.clicked.connect(self._jump_selected)
        self.resolve_btn = QPushButton("Remove Marker")
        self.resolve_btn.clicked.connect(self._resolve_selected)
        row.addWidget(self.jump_btn)
        row.addWidget(self.resolve_btn)
        row.addStretch(1)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        row.addWidget(close_btn)
        lay.addLayout(row)
        self._populate()

    def _populate(self):
        self.list_widget.clear()
        for e in self.entries:
            self.list_widget.addItem(f"{e['rel']}:{e['line']}  —  {e['text']}")
        n = len(self.entries)
        self.summary_lbl.setText(
            "No [[LOOKUP: ...]] markers found." if n == 0 else f"{n} lookup marker{'s' if n != 1 else ''} remaining:"
        )
        self.jump_btn.setEnabled(n > 0)
        self.resolve_btn.setEnabled(n > 0)

    def _jump_selected(self, *_args):
        idx = self.list_widget.currentRow()
        if 0 <= idx < len(self.entries):
            e = self.entries[idx]
            self.jump_requested.emit(e["rel"], e["line"])
            self.accept()

    def _resolve_selected(self):
        idx = self.list_widget.currentRow()
        if 0 <= idx < len(self.entries):
            e = self.entries.pop(idx)
            self.resolve_requested.emit(e["rel"], e["line"], e["raw"])
            self._populate()


# ---------------------------------------------------------------------------
# Re-Entry Card, Breadcrumb Prompt & Sprint Dialogs/Banners
# ---------------------------------------------------------------------------

class QuickBreadcrumbDialog(QDialog):
    """Low-friction 1-field next-step prompt (Esc skips)."""

    def __init__(self, initial_next="", initial_when="", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Next Tiny Step")
        self.setMinimumWidth(440)
        lay = QVBoxLayout(self)
        lbl = QLabel("Write the next action so picking up feels effortless (Esc to skip):")
        lbl.setWordWrap(True)
        lay.addWidget(lbl)
        self.next_edit = QLineEdit(initial_next or "")
        self.next_edit.setPlaceholderText("Next I will…")
        self.next_edit.returnPressed.connect(self.accept)
        lay.addWidget(self.next_edit)

        self.when_edit = None
        if not IS_PUBLIC:
            self.when_toggle = QCheckBox("Add optional when/where cue")
            self.when_edit = QLineEdit(initial_when or "")
            self.when_edit.setPlaceholderText("e.g. If it's 7pm, open this file and write 2 sentences")
            has_when = bool((initial_when or "").strip())
            self.when_toggle.setChecked(has_when)
            self.when_edit.setVisible(has_when)
            self.when_toggle.toggled.connect(self.when_edit.setVisible)
            lay.addWidget(self.when_toggle)
            lay.addWidget(self.when_edit)

        row = QHBoxLayout()
        row.addStretch(1)
        skip_btn = QPushButton("Skip")
        skip_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Save Step")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self.accept)
        row.addWidget(skip_btn)
        row.addWidget(save_btn)
        lay.addLayout(row)

    def values(self):
        ww = self.when_edit.text().strip() if self.when_edit is not None else ""
        return self.next_edit.text().strip(), ww


class ReEntryBannerWidget(QFrame):
    """Unified slim Re-Entry Card showing next-step breadcrumb + last lines."""

    jump_clicked = Signal()
    edit_clicked = Signal()
    hemingway_clicked = Signal()
    dismiss_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("ReEntryBanner")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 6, 8, 6)
        lay.setSpacing(8)

        text_col = QVBoxLayout()
        text_col.setSpacing(1)
        self.step_lbl = QLabel("")
        self.step_lbl.setWordWrap(True)
        self.step_lbl.setStyleSheet("border: none; background: transparent; font-weight: bold;")
        self.ctx_lbl = QLabel("")
        self.ctx_lbl.setWordWrap(True)
        self.ctx_lbl.setStyleSheet("border: none; background: transparent; font-size: 11px;")
        text_col.addWidget(self.step_lbl)
        text_col.addWidget(self.ctx_lbl)
        lay.addLayout(text_col, 1)

        self.when_lbl = QLabel("")
        self.when_lbl.setStyleSheet("border: none; background: transparent; font-size: 11px;")
        self.when_lbl.setVisible(False)
        lay.addWidget(self.when_lbl)

        self.jump_btn = QPushButton("Jump & Write")
        self.jump_btn.clicked.connect(self.jump_clicked.emit)
        lay.addWidget(self.jump_btn)

        self.edit_btn = QPushButton("Edit Step")
        self.edit_btn.clicked.connect(self.edit_clicked.emit)
        lay.addWidget(self.edit_btn)

        self.hemingway_btn = None
        if not IS_PUBLIC:
            self.hemingway_btn = QPushButton("Stop Mid-Sentence")
            self.hemingway_btn.setToolTip("Save a quick next-step note right here so resuming pulls you back in.")
            self.hemingway_btn.clicked.connect(self.hemingway_clicked.emit)
            lay.addWidget(self.hemingway_btn)

        self.close_btn = QPushButton("×")
        self.close_btn.setFixedSize(22, 22)
        self.close_btn.setStyleSheet("padding: 0px;")
        self.close_btn.clicked.connect(self.dismiss_clicked.emit)
        lay.addWidget(self.close_btn)
        self.setVisible(False)

    def apply_theme(self, t):
        self.setStyleSheet(
            f"QFrame#ReEntryBanner {{ background: {t['bg_panel']}; border: 1px solid {t['accent']}; border-radius: 5px; }}"
        )
        self.step_lbl.setStyleSheet(f"border: none; background: transparent; font-weight: bold; color: {t['accent']};")
        self.ctx_lbl.setStyleSheet(f"border: none; background: transparent; font-size: 11px; color: {t['muted']};")
        self.when_lbl.setStyleSheet(f"border: none; background: transparent; font-size: 11px; color: {t['text']};")

    def set_content(self, next_step, context_lines=None, speaker="", when_where=""):
        self.step_lbl.setText(f"Next: {next_step}" if next_step else "Welcome back — pick up where you left off")
        ctx_parts = []
        if speaker:
            ctx_parts.append(f"Speaker: {speaker}")
        if context_lines:
            joined = " / ".join(ln[-70:] for ln in context_lines[-2:])
            ctx_parts.append(joined)
        ctx_txt = "  •  ".join(ctx_parts)
        self.ctx_lbl.setText(ctx_txt)
        self.ctx_lbl.setVisible(bool(ctx_txt))
        if not IS_PUBLIC and when_where:
            self.when_lbl.setText(f"Cue: {when_where}")
            self.when_lbl.setVisible(True)
        else:
            self.when_lbl.setVisible(False)
        self.setVisible(True)


class StartSprintDialog(QDialog):
    """Unified dialog for timed Sprints and gentle Micro-Start / Warm-Up targets."""

    def __init__(self, last_minutes=25, chime_default=False, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Start Sprint or Warm-Up")
        self.setMinimumWidth(380)
        lay = QVBoxLayout(self)

        self.group = QButtonGroup(self)
        self.rb_timed = QRadioButton("Timed sprint")
        self.rb_timed.setChecked(True)
        self.rb_w25 = QRadioButton("Warm-up: 25 words")
        self.rb_w50 = QRadioButton("Warm-up: 50 words")
        self.rb_w100 = QRadioButton("Warm-up: 100 words")
        self.rb_m2 = QRadioButton("Warm-up: 2 minutes")
        for rb in (self.rb_timed, self.rb_w25, self.rb_w50, self.rb_w100, self.rb_m2):
            self.group.addButton(rb)

        timed_row = QHBoxLayout()
        timed_row.addWidget(self.rb_timed)
        self.mins_spin = QSpinBox()
        self.mins_spin.setRange(1, 240)
        self.mins_spin.setValue(max(1, int(last_minutes or 25)))
        self.mins_spin.setSuffix(" min")
        timed_row.addWidget(self.mins_spin)
        timed_row.addStretch(1)
        lay.addLayout(timed_row)

        hint = QLabel("Warm-ups are low-bar starts. Reaching the target counts as a full win.")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        for rb in (self.rb_w25, self.rb_w50, self.rb_w100, self.rb_m2):
            lay.addWidget(rb)

        self.chime_chk = QCheckBox("Play a soft chime when time is up")
        self.chime_chk.setChecked(bool(chime_default))
        lay.addWidget(self.chime_chk)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        go_btn = QPushButton("Begin")
        go_btn.setDefault(True)
        go_btn.clicked.connect(self.accept)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(go_btn)
        lay.addLayout(btn_row)

    def selection(self):
        chime = self.chime_chk.isChecked()
        if self.rb_w25.isChecked():
            return {"mode": "words", "target_words": 25, "minutes": 5, "chime": chime}
        if self.rb_w50.isChecked():
            return {"mode": "words", "target_words": 50, "minutes": 10, "chime": chime}
        if self.rb_w100.isChecked():
            return {"mode": "words", "target_words": 100, "minutes": 15, "chime": chime}
        if self.rb_m2.isChecked():
            return {"mode": "micro_time", "target_words": 0, "minutes": 2, "chime": chime}
        return {"mode": "timed", "target_words": 0, "minutes": self.mins_spin.value(), "chime": chime}


class SprintCompleteBanner(QFrame):
    """Non-blocking sprint/warm-up finish banner with bonus counter and parked triage."""

    triage_clicked = Signal()
    keep_going_clicked = Signal()
    dismiss_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("SprintCompleteBanner")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 6, 8, 6)
        lay.setSpacing(8)

        self.msg_lbl = QLabel("")
        self.msg_lbl.setWordWrap(True)
        self.msg_lbl.setStyleSheet("border: none; background: transparent; font-weight: bold;")
        lay.addWidget(self.msg_lbl, 1)

        self.triage_btn = QPushButton("Triage Parked")
        self.triage_btn.clicked.connect(self.triage_clicked.emit)
        self.triage_btn.setVisible(False)
        lay.addWidget(self.triage_btn)

        self.keep_btn = QPushButton("Keep Going")
        self.keep_btn.clicked.connect(self.keep_going_clicked.emit)
        self.keep_btn.setVisible(False)
        lay.addWidget(self.keep_btn)

        close_btn = QPushButton("Done")
        close_btn.clicked.connect(self.dismiss_clicked.emit)
        lay.addWidget(close_btn)
        self.setVisible(False)

    def apply_theme(self, t):
        self.setStyleSheet(
            f"QFrame#SprintCompleteBanner {{ background: {t['bg_panel']}; border: 1px solid {t['accent']}; border-radius: 5px; }}"
        )
        self.msg_lbl.setStyleSheet(f"border: none; background: transparent; font-weight: bold; color: {t['text']};")

    def show_summary(self, headline, bonus_words=0, parked_count=0, show_keep_going=False):
        parts = [headline]
        if bonus_words > 0:
            parts.append(f"+{bonus_words:,}w bonus")
        if parked_count > 0:
            parts.append(f"{parked_count} parked")
        self.msg_lbl.setText("   •   ".join(parts))
        self.triage_btn.setText(f"Triage {parked_count} Parked")
        self.triage_btn.setVisible(parked_count > 0)
        self.keep_btn.setVisible(bool(show_keep_going))
        self.setVisible(True)


# ---------------------------------------------------------------------------
# Single-instance IPC guard (`QLocalServer` / `QLocalSocket`)
# ---------------------------------------------------------------------------

def get_ipc_server_name():
    return f"quire_ipc_{PROFILE['desktop_id']}"


def send_to_running_instance(payload, server_name=None, timeout_ms=400):
    """Send an open request dict to an existing Quire instance. Return True if handled."""
    name = server_name or get_ipc_server_name()
    sock = QLocalSocket()
    sock.connectToServer(name)
    if not sock.waitForConnected(timeout_ms):
        return False
    data = json.dumps(payload).encode("utf-8") + b"\n"
    sock.write(data)
    sock.flush()
    sock.waitForBytesWritten(timeout_ms)
    sock.disconnectFromServer()
    return True


class SingleInstanceServer(QObject):
    """Receives `--open` / `--line` requests forwarded from secondary launches."""

    open_requested = Signal(dict)

    def __init__(self, server_name=None, parent=None):
        super().__init__(parent)
        self.server_name = server_name or get_ipc_server_name()
        self.server = QLocalServer(self)
        self._active = False

    def start(self):
        # Remove stale socket file if no server is listening
        QLocalServer.removeServer(self.server_name)
        self.server.newConnection.connect(self._on_connection)
        self._active = self.server.listen(self.server_name)
        return self._active

    def _on_connection(self):
        while self.server.hasPendingConnections():
            conn = self.server.nextPendingConnection()
            if conn is None:
                continue
            conn.waitForReadyRead(300)
            raw = bytes(conn.readAll()).decode("utf-8", errors="replace").strip()
            conn.disconnectFromServer()
            conn.deleteLater()
            for line in raw.splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    payload = json.loads(line)
                    if isinstance(payload, dict):
                        self.open_requested.emit(payload)
                except Exception:
                    pass

    def stop(self):
        if self._active:
            self.server.close()
            QLocalServer.removeServer(self.server_name)
            self._active = False


# ---------------------------------------------------------------------------
# Focus Mode Presets (theme, panels, and editor display combinations)
# ---------------------------------------------------------------------------

FOCUS_READING_WIDTH_CHOICES = (
    ("Keep Current", 0),
    ("Narrow (640px)", 640),
    ("Standard (760px)", 760),
    ("Wide (920px)", 920),
    ("Full (1120px)", 1120),
)

DEFAULT_FOCUS_PRESETS = [
    {
        "name": "Classic Focus",
        "theme": "",
        "show_left_pane": False,
        "show_notes_pane": False,
        "show_timeline_dock": False,
        "show_workspace_bar": False,
        "minimize_format_bar": False,
        "typewriter_mode": False,
        "dim_paragraphs": False,
        "calm_focus_bar": False,
        "delayed_spellcheck": False,
        "reading_width": 0,
        "fullscreen": False,
    },
    {
        "name": "Deep Draft",
        "theme": "",
        "show_left_pane": False,
        "show_notes_pane": False,
        "show_timeline_dock": False,
        "show_workspace_bar": False,
        "minimize_format_bar": True,
        "typewriter_mode": True,
        "dim_paragraphs": True,
        "calm_focus_bar": True,
        "delayed_spellcheck": True,
        "reading_width": 760,
        "fullscreen": False,
    },
    {
        "name": "Paper Zen",
        "theme": "Warm Sepia (Parchment)",
        "show_left_pane": False,
        "show_notes_pane": False,
        "show_timeline_dock": False,
        "show_workspace_bar": False,
        "minimize_format_bar": True,
        "typewriter_mode": True,
        "dim_paragraphs": True,
        "calm_focus_bar": True,
        "delayed_spellcheck": True,
        "reading_width": 640,
        "fullscreen": True,
    },
]


def normalize_focus_preset(raw, fallback_name="Custom Focus"):
    d = raw if isinstance(raw, dict) else {}
    name = str(d.get("name", "") or "").strip() or fallback_name
    try:
        rw = int(d.get("reading_width", 0) or 0)
    except (TypeError, ValueError):
        rw = 0
    if rw > 0:
        rw = max(520, min(1400, rw))
    else:
        rw = 0
    return {
        "name": name,
        "theme": str(d.get("theme", "") or "").strip(),
        "show_left_pane": bool(d.get("show_left_pane", False)),
        "show_notes_pane": bool(d.get("show_notes_pane", False)),
        "show_timeline_dock": bool(d.get("show_timeline_dock", False)),
        "show_workspace_bar": bool(d.get("show_workspace_bar", False)),
        "minimize_format_bar": bool(d.get("minimize_format_bar", False)),
        "typewriter_mode": bool(d.get("typewriter_mode", False)),
        "dim_paragraphs": bool(d.get("dim_paragraphs", False)),
        "calm_focus_bar": bool(d.get("calm_focus_bar", False)),
        "delayed_spellcheck": bool(d.get("delayed_spellcheck", False)),
        "reading_width": rw,
        "fullscreen": bool(d.get("fullscreen", False)),
    }


def load_focus_presets(cfg):
    cfg = cfg if isinstance(cfg, dict) else {}
    raw_list = cfg.get("focus_presets")
    presets = []
    seen = set()
    if isinstance(raw_list, list):
        for i, item in enumerate(raw_list):
            p = normalize_focus_preset(item, fallback_name=f"Preset {i + 1}")
            key = p["name"].lower()
            if key not in seen:
                seen.add(key)
                presets.append(p)
    if not presets:
        presets = [dict(p) for p in DEFAULT_FOCUS_PRESETS]
    active = str(cfg.get("active_focus_preset", "") or "").strip()
    if not any(p["name"] == active for p in presets):
        active = presets[0]["name"]
    return presets, active


class FocusPresetsDialog(QDialog):
    """Create, edit, duplicate, delete, and select Focus Mode presets."""

    def __init__(self, presets, active_name, theme_names, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Focus Mode Presets")
        self.resize(720, 480)
        self._presets = [normalize_focus_preset(p) for p in (presets or DEFAULT_FOCUS_PRESETS)]
        if not self._presets:
            self._presets = [dict(p) for p in DEFAULT_FOCUS_PRESETS]
        self._active_name = active_name or self._presets[0]["name"]
        self._theme_names = list(theme_names or [])
        self._loading_ui = False

        root_lay = QVBoxLayout(self)
        body = QHBoxLayout()
        body.setSpacing(12)

        # Left list column
        left_col = QVBoxLayout()
        left_col.addWidget(QLabel("Presets (selected preset runs on Focus Mode):"))
        self.list_widget = QListWidget()
        self.list_widget.currentRowChanged.connect(self._on_row_changed)
        left_col.addWidget(self.list_widget, 1)

        list_btns = QHBoxLayout()
        new_btn = QPushButton("+ New")
        new_btn.clicked.connect(self._new_preset)
        dup_btn = QPushButton("Duplicate")
        dup_btn.clicked.connect(self._duplicate_preset)
        del_btn = QPushButton("Delete")
        del_btn.clicked.connect(self._delete_preset)
        reset_btn = QPushButton("Reset")
        reset_btn.setToolTip("Restore default built-in presets")
        reset_btn.clicked.connect(self._reset_defaults)
        for b in (new_btn, dup_btn, del_btn, reset_btn):
            list_btns.addWidget(b)
        left_col.addLayout(list_btns)
        body.addLayout(left_col, 2)

        # Right editor column
        right_col = QVBoxLayout()
        form = QFormLayout()
        self.name_edit = QLineEdit()
        self.name_edit.textChanged.connect(self._on_field_changed)
        form.addRow("Preset Name:", self.name_edit)

        self.theme_cb = QComboBox()
        self.theme_cb.addItem("Keep Current Theme", "")
        for tn in self._theme_names:
            self.theme_cb.addItem(tn, tn)
        self.theme_cb.currentIndexChanged.connect(self._on_field_changed)
        form.addRow("Theme:", self.theme_cb)

        self.width_cb = QComboBox()
        for lbl, px in FOCUS_READING_WIDTH_CHOICES:
            self.width_cb.addItem(lbl, px)
        self.width_cb.currentIndexChanged.connect(self._on_field_changed)
        form.addRow("Reading Width:", self.width_cb)
        right_col.addLayout(form)

        panels_grp = QGroupBox("Panels & Layout")
        p_lay = QVBoxLayout(panels_grp)
        self.chk_left = QCheckBox("Show Left Sidebar (Chapters / Files)")
        self.chk_notes = QCheckBox("Show Notes Pane")
        self.chk_timeline = QCheckBox("Show Timeline Dock")
        self.chk_workspace = QCheckBox("Show Workspace Tab Bar")
        self.chk_min_fmt = QCheckBox("Minimize Format Bar (hover to reveal)")
        for cb in (self.chk_left, self.chk_notes, self.chk_timeline, self.chk_workspace, self.chk_min_fmt):
            cb.toggled.connect(self._on_field_changed)
            p_lay.addWidget(cb)
        right_col.addWidget(panels_grp)

        disp_grp = QGroupBox("Editor Display")
        d_lay = QVBoxLayout(disp_grp)
        self.chk_typewriter = QCheckBox("Typewriter Scrolling (center active line)")
        self.chk_dim = QCheckBox("Dim Inactive Paragraphs")
        self.chk_calm = QCheckBox("Calm Focus Bar (hide numbers, show on hover)")
        self.chk_delayed = QCheckBox("Delay Spellcheck While Typing")
        self.chk_fullscreen = QCheckBox("Enter Fullscreen Window")
        for cb in (self.chk_typewriter, self.chk_dim, self.chk_calm, self.chk_delayed, self.chk_fullscreen):
            cb.toggled.connect(self._on_field_changed)
            d_lay.addWidget(cb)
        right_col.addWidget(disp_grp)
        right_col.addStretch(1)
        body.addLayout(right_col, 3)

        root_lay.addLayout(body, 1)

        btn_row = QHBoxLayout()
        note_lbl = QLabel("Normal settings are restored automatically when you leave Focus Mode.")
        note_lbl.setWordWrap(True)
        btn_row.addWidget(note_lbl, 1)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Save && Use Selected")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self._save_and_accept)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(save_btn)
        root_lay.addLayout(btn_row)

        self._rebuild_list(select_name=self._active_name)

    def _rebuild_list(self, select_name=None):
        self._loading_ui = True
        self.list_widget.clear()
        sel_idx = 0
        for i, p in enumerate(self._presets):
            self.list_widget.addItem(p["name"])
            if select_name and p["name"] == select_name:
                sel_idx = i
        self.list_widget.setCurrentRow(sel_idx)
        self._loading_ui = False
        self._load_row_into_form(sel_idx)

    def _load_row_into_form(self, row):
        if not (0 <= row < len(self._presets)):
            return
        self._loading_ui = True
        p = self._presets[row]
        self.name_edit.setText(p["name"])
        t_idx = self.theme_cb.findData(p["theme"])
        self.theme_cb.setCurrentIndex(t_idx if t_idx >= 0 else 0)
        w_idx = self.width_cb.findData(p["reading_width"])
        self.width_cb.setCurrentIndex(w_idx if w_idx >= 0 else 0)
        self.chk_left.setChecked(p["show_left_pane"])
        self.chk_notes.setChecked(p["show_notes_pane"])
        self.chk_timeline.setChecked(p["show_timeline_dock"])
        self.chk_workspace.setChecked(p["show_workspace_bar"])
        self.chk_min_fmt.setChecked(p["minimize_format_bar"])
        self.chk_typewriter.setChecked(p["typewriter_mode"])
        self.chk_dim.setChecked(p["dim_paragraphs"])
        self.chk_calm.setChecked(p["calm_focus_bar"])
        self.chk_delayed.setChecked(p["delayed_spellcheck"])
        self.chk_fullscreen.setChecked(p["fullscreen"])
        self._loading_ui = False

    def _on_row_changed(self, row):
        if self._loading_ui:
            return
        self._load_row_into_form(row)

    def _on_field_changed(self, *_args):
        if self._loading_ui:
            return
        row = self.list_widget.currentRow()
        if not (0 <= row < len(self._presets)):
            return
        name = self.name_edit.text().strip() or f"Preset {row + 1}"
        p = self._presets[row]
        p["name"] = name
        p["theme"] = self.theme_cb.currentData() or ""
        p["reading_width"] = int(self.width_cb.currentData() or 0)
        p["show_left_pane"] = self.chk_left.isChecked()
        p["show_notes_pane"] = self.chk_notes.isChecked()
        p["show_timeline_dock"] = self.chk_timeline.isChecked()
        p["show_workspace_bar"] = self.chk_workspace.isChecked()
        p["minimize_format_bar"] = self.chk_min_fmt.isChecked()
        p["typewriter_mode"] = self.chk_typewriter.isChecked()
        p["dim_paragraphs"] = self.chk_dim.isChecked()
        p["calm_focus_bar"] = self.chk_calm.isChecked()
        p["delayed_spellcheck"] = self.chk_delayed.isChecked()
        p["fullscreen"] = self.chk_fullscreen.isChecked()
        it = self.list_widget.item(row)
        if it is not None:
            it.setText(name)

    def _unique_name(self, base):
        existing = {p["name"].lower() for p in self._presets}
        if base.lower() not in existing:
            return base
        n = 2
        while f"{base} {n}".lower() in existing:
            n += 1
        return f"{base} {n}"

    def _new_preset(self):
        p = normalize_focus_preset({"name": self._unique_name("Custom Focus")})
        self._presets.append(p)
        self._rebuild_list(select_name=p["name"])
        self.name_edit.setFocus()
        self.name_edit.selectAll()

    def _duplicate_preset(self):
        row = self.list_widget.currentRow()
        if not (0 <= row < len(self._presets)):
            return
        copy = dict(self._presets[row])
        copy["name"] = self._unique_name(f"{copy['name']} Copy")
        self._presets.append(copy)
        self._rebuild_list(select_name=copy["name"])

    def _delete_preset(self):
        if len(self._presets) <= 1:
            QMessageBox.information(self, "Focus Mode Presets", "Keep at least one preset.")
            return
        row = self.list_widget.currentRow()
        if 0 <= row < len(self._presets):
            self._presets.pop(row)
            next_row = min(row, len(self._presets) - 1)
            self._rebuild_list(select_name=self._presets[next_row]["name"])

    def _reset_defaults(self):
        self._presets = [dict(p) for p in DEFAULT_FOCUS_PRESETS]
        self._rebuild_list(select_name=self._presets[0]["name"])

    def _save_and_accept(self):
        # Deduplicate names cleanly before accepting
        seen = set()
        for p in self._presets:
            base = p["name"].strip() or "Custom Focus"
            cand = base
            n = 2
            while cand.lower() in seen:
                cand = f"{base} {n}"
                n += 1
            p["name"] = cand
            seen.add(cand.lower())
        row = self.list_widget.currentRow()
        if 0 <= row < len(self._presets):
            self._active_name = self._presets[row]["name"]
        else:
            self._active_name = self._presets[0]["name"]
        self.accept()

    def get_result(self):
        return [dict(p) for p in self._presets], self._active_name
