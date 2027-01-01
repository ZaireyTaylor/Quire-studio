"""Self-contained feature pack for Quire (zero external pip dependencies).

Contains:
1. In-app Trash / Restore (`.trash/`)
2. Inline `[[Wiki-Link]]` autocomplete popup
3. Footnote & Markdown Table builders
4. Chapter-Length Balance chart (`QPainter`)
5. Vault Health (Broken Links & Orphan Pages) + 1-hop Local Link Map (`QPainter`)
6. Optional local Read-Aloud TTS controller (`spd-say` / `espeak-ng` / `espeak`)
7. Optional per-file password lock & authenticated encryption (PBKDF2-HMAC-SHA256)
8. Optional local Git Checkpoints dialog
"""

import base64
import datetime
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import statistics
import subprocess
import sys

from PySide6.QtCore import QPoint, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen, QTextCursor
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFormLayout, QHBoxLayout, QHeaderView, QInputDialog,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
    QScrollArea, QSpinBox, QSplitter, QTableWidget, QTableWidgetItem,
    QTabWidget, QTextEdit, QVBoxLayout, QWidget,
)

from edition import atomic_write_json, atomic_write_text, subprocess_kwargs
from formatting import INLINE_MARKER_RE, strip_alignment_tags, strip_inline_markers
from project_tree import safe_subpath
from tracker import count_words


# ---------------------------------------------------------------------------
# 1. In-App Trash (`.trash/`)
# ---------------------------------------------------------------------------

def _trash_root(root_folder):
    return os.path.join(root_folder, ".trash")


def _safe_id(rel_path):
    return str(rel_path or "").replace("/", "__").replace("\\", "__").strip("_")


def _sidecar_name(rel_path):
    # Must match QuireWindow._chapter_note_path, including any leading underscores
    return str(rel_path or "").replace("/", "__").replace("\\", "__")


def move_to_project_trash(root_folder, rel_path, tracker=None):
    """Move a project Markdown file (plus sidecar note & metadata) into `.trash/`."""
    rel_norm = str(rel_path or "").replace("\\", "/").lstrip("/")
    src_full = safe_subpath(root_folder, root_folder, rel_norm)
    if not os.path.exists(src_full):
        return None
    ts = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    safe_name = _safe_id(rel_norm) or "item"
    troot = _trash_root(root_folder)
    os.makedirs(troot, exist_ok=True)
    entry_id = f"{ts}_{safe_name}"
    entry_dir = os.path.join(troot, entry_id)
    idx = 1
    while os.path.exists(entry_dir):
        entry_id = f"{ts}_{idx}_{safe_name}"
        entry_dir = os.path.join(troot, entry_id)
        idx += 1
    os.makedirs(entry_dir, exist_ok=True)
    dest_file = os.path.join(entry_dir, "content.md")
    shutil.move(src_full, dest_file)

    sidecar_src = os.path.join(root_folder, ".notes", "chapters", f"{_sidecar_name(rel_norm)}.md")
    has_sidecar = False
    if os.path.isfile(sidecar_src):
        shutil.move(sidecar_src, os.path.join(entry_dir, "sidecar.md"))
        has_sidecar = True

    meta = {
        "entry_id": entry_id,
        "rel_path": rel_norm,
        "deleted_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "has_sidecar": has_sidecar,
        "stage": None,
        "word_cap": None,
        "due_date": None,
        "synopsis": "",
        "is_ignored": False,
        "is_lecture_note": False,
    }
    if tracker is not None:
        d = getattr(tracker, "data", {}) or {}
        meta["stage"] = d.get("file_statuses", {}).get(rel_norm)
        meta["word_cap"] = d.get("word_caps", {}).get(rel_norm)
        meta["due_date"] = d.get("due_dates", {}).get(rel_norm)
        meta["synopsis"] = (d.get("synopses") or {}).get(rel_norm, "")
        meta["is_ignored"] = rel_norm in (d.get("ignored_files") or [])
        meta["is_lecture_note"] = rel_norm in (d.get("lecture_notes") or [])
        tracker.remove_file_metadata(rel_norm)
    atomic_write_json(os.path.join(entry_dir, "meta.json"), meta, indent=2)
    return entry_id


def list_project_trash(root_folder):
    troot = _trash_root(root_folder)
    if not os.path.isdir(troot):
        return []
    items = []
    for name in sorted(os.listdir(troot), reverse=True):
        edir = os.path.join(troot, name)
        mp = os.path.join(edir, "meta.json")
        if not os.path.isdir(edir) or not os.path.isfile(mp):
            continue
        try:
            with open(mp, "r", encoding="utf-8") as f:
                meta = json.load(f)
            if isinstance(meta, dict) and meta.get("rel_path"):
                meta.setdefault("entry_id", name)
                items.append(meta)
        except Exception:
            continue
    return items


def restore_from_project_trash(root_folder, entry_id, tracker=None):
    """Restore a trashed item back to its original path (appending `_restored` on collision)."""
    if not entry_id or "/" in entry_id or "\\" in entry_id or ".." in entry_id:
        raise ValueError("Invalid trash entry ID.")
    edir = os.path.join(_trash_root(root_folder), entry_id)
    mp = os.path.join(edir, "meta.json")
    content_p = os.path.join(edir, "content.md")
    if not os.path.isfile(mp) or not os.path.isfile(content_p):
        raise FileNotFoundError("Trash entry is missing or corrupted.")
    with open(mp, "r", encoding="utf-8") as f:
        meta = json.load(f)
    orig_rel = str(meta.get("rel_path") or "").replace("\\", "/").lstrip("/")
    dest_full = safe_subpath(root_folder, root_folder, orig_rel)
    if os.path.exists(dest_full):
        stem, ext = os.path.splitext(orig_rel)
        cand_rel = f"{stem}_restored{ext}"
        idx = 2
        while os.path.exists(safe_subpath(root_folder, root_folder, cand_rel)):
            cand_rel = f"{stem}_restored_{idx}{ext}"
            idx += 1
        orig_rel = cand_rel
        dest_full = safe_subpath(root_folder, root_folder, orig_rel)

    os.makedirs(os.path.dirname(dest_full), exist_ok=True)
    shutil.move(content_p, dest_full)

    sidecar_bak = os.path.join(edir, "sidecar.md")
    if os.path.isfile(sidecar_bak):
        ch_dir = os.path.join(root_folder, ".notes", "chapters")
        os.makedirs(ch_dir, exist_ok=True)
        shutil.move(sidecar_bak, os.path.join(ch_dir, f"{_sidecar_name(orig_rel)}.md"))

    if tracker is not None:
        if meta.get("stage"):
            tracker.set_status(orig_rel, meta["stage"])
        if meta.get("word_cap") is not None:
            tracker.set_word_cap(orig_rel, meta["word_cap"])
        if meta.get("due_date"):
            tracker.set_due_date(orig_rel, meta["due_date"])
        if meta.get("synopsis"):
            tracker.set_synopsis(orig_rel, meta["synopsis"])
        if meta.get("is_ignored") and not tracker.is_ignored(orig_rel):
            tracker.toggle_ignore(orig_rel)
        if meta.get("is_lecture_note") and not tracker.is_lecture_note(orig_rel):
            tracker.set_lecture_note(orig_rel, True)

    shutil.rmtree(edir, ignore_errors=True)
    return orig_rel


def delete_trash_entry(root_folder, entry_id):
    if not entry_id or "/" in entry_id or "\\" in entry_id or ".." in entry_id:
        return False
    edir = os.path.join(_trash_root(root_folder), entry_id)
    if os.path.isdir(edir):
        shutil.rmtree(edir, ignore_errors=True)
        return True
    return False


def empty_project_trash(root_folder):
    troot = _trash_root(root_folder)
    if not os.path.isdir(troot):
        return 0
    count = len(list_project_trash(root_folder))
    shutil.rmtree(troot, ignore_errors=True)
    return count


class TrashDialog(QDialog):
    def __init__(self, parent, root_folder, tracker=None, on_restored=None):
        super().__init__(parent)
        self.setWindowTitle("Project Trash — Restore Deleted Files")
        self.resize(620, 400)
        self.root_folder = root_folder
        self.tracker = tracker
        self.on_restored = on_restored

        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Deleted files are stored safely under .trash/ until restored or emptied."))
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Original Path", "Deleted At", "Stage"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        lay.addWidget(self.table, 1)

        btn_row = QHBoxLayout()
        self.restore_btn = QPushButton("Restore Selected")
        self.restore_btn.clicked.connect(self._restore_selected)
        self.delete_btn = QPushButton("Delete Permanently")
        self.delete_btn.clicked.connect(self._delete_selected)
        self.empty_btn = QPushButton("Empty Trash")
        self.empty_btn.clicked.connect(self._empty_all)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(self.restore_btn)
        btn_row.addWidget(self.delete_btn)
        btn_row.addWidget(self.empty_btn)
        btn_row.addStretch(1)
        btn_row.addWidget(close_btn)
        lay.addLayout(btn_row)
        self._refresh()

    def _refresh(self):
        self._items = list_project_trash(self.root_folder)
        self.table.setRowCount(len(self._items))
        for r, item in enumerate(self._items):
            p_it = QTableWidgetItem(item.get("rel_path", ""))
            p_it.setData(Qt.UserRole, item.get("entry_id"))
            self.table.setItem(r, 0, p_it)
            self.table.setItem(r, 1, QTableWidgetItem(str(item.get("deleted_at", "")).replace("T", " ")))
            self.table.setItem(r, 2, QTableWidgetItem(str(item.get("stage") or "—")))
        has_items = bool(self._items)
        self.restore_btn.setEnabled(has_items)
        self.delete_btn.setEnabled(has_items)
        self.empty_btn.setEnabled(has_items)

    def _selected_entry_id(self):
        row = self.table.currentRow()
        if row < 0:
            return None
        it = self.table.item(row, 0)
        return it.data(Qt.UserRole) if it else None

    def _restore_selected(self):
        eid = self._selected_entry_id()
        if not eid:
            return
        try:
            restored = restore_from_project_trash(self.root_folder, eid, tracker=self.tracker)
        except Exception as err:
            QMessageBox.warning(self, "Restore Failed", str(err))
            return
        self._refresh()
        if self.on_restored:
            self.on_restored(restored)

    def _delete_selected(self):
        eid = self._selected_entry_id()
        if not eid:
            return
        ans = QMessageBox.question(
            self, "Delete Permanently",
            "Permanently delete this trashed file? This cannot be undone.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if ans == QMessageBox.Yes:
            delete_trash_entry(self.root_folder, eid)
            self._refresh()

    def _empty_all(self):
        if not self._items:
            return
        ans = QMessageBox.question(
            self, "Empty Trash",
            f"Permanently delete all {len(self._items)} trashed file(s)?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if ans == QMessageBox.Yes:
            empty_project_trash(self.root_folder)
            self._refresh()


# ---------------------------------------------------------------------------
# 2. Inline `[[Wiki-Link]]` Autocomplete Popup
# ---------------------------------------------------------------------------

def extract_open_wikilink_query(text_before_cursor):
    """Return (start_col, query) if cursor sits inside an unclosed `[[query` with no `:` or `]]`."""
    if not text_before_cursor:
        return None
    line = text_before_cursor.split("\n")[-1]
    idx = line.rfind("[[")
    if idx == -1:
        return None
    tail = line[idx + 2:]
    if "]]" in tail or ":" in tail or "[" in tail:
        return None
    return (idx, tail)


class WikiLinkCompleterPopup(QListWidget):
    """Lightweight non-stealing completion popup for inline `[[Wiki-Links]]`."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.ToolTip | Qt.FramelessWindowHint)
        self.setFocusPolicy(Qt.NoFocus)
        self.setMaximumHeight(200)
        self.setMinimumWidth(220)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._query_len = 0
        self._editor = None
        self.itemClicked.connect(self._on_item_clicked)

    def _on_item_clicked(self, _item):
        if self._editor is not None:
            self.complete_into(self._editor)

    def show_for_editor(self, editor, candidates, query):
        q_low = (query or "").strip().lower()
        norm_cands = [str(c[0] if isinstance(c, (tuple, list)) and c else c) for c in (candidates or [])]
        matches = [c for c in norm_cands if c and (not q_low or q_low in c.lower())][:25]
        if not matches:
            self.hide()
            return False
        self._editor = editor
        self._query_len = len(query or "")
        self.clear()
        for m in matches:
            self.addItem(m)
        self.setCurrentRow(0)
        rect = editor.cursorRect()
        pt = editor.viewport().mapToGlobal(QPoint(rect.left(), rect.bottom() + 4))
        self.move(pt)
        self.adjustSize()
        self.setFixedWidth(min(360, max(220, self.sizeHintForColumn(0) + 24)))
        self.setVisible(True)
        return True

    def move_selection(self, delta):
        if self.count() == 0:
            return
        row = (self.currentRow() + delta) % self.count()
        self.setCurrentRow(row)

    def complete_into(self, editor):
        item = self.currentItem()
        if item is None:
            self.hide()
            return False
        target = item.text()
        cur = editor.textCursor()
        # Replace `[[<query>` (plus auto-closing `]]` if immediately after cursor)
        pos = cur.position()
        start_pos = max(0, pos - (self._query_len + 2))
        cur.setPosition(start_pos)
        cur.setPosition(pos, QTextCursor.KeepAnchor)
        doc_text = editor.toPlainText()
        already_closed = doc_text[pos:pos + 2] == "]]"
        if already_closed:
            cur.setPosition(pos + 2, QTextCursor.KeepAnchor)
        cur.insertText(f"[[{target}]]")
        editor.setTextCursor(cur)
        self.hide()
        return True


# ---------------------------------------------------------------------------
# 3. Footnote & Markdown Table Helpers
# ---------------------------------------------------------------------------

_FOOTNOTE_NUM_RE = re.compile(r"\[\^(\d+)\]")


def insert_next_footnote(editor):
    """Insert the next numbered Markdown footnote marker at cursor and append its definition."""
    text = editor.toPlainText()
    nums = [int(m.group(1)) for m in _FOOTNOTE_NUM_RE.finditer(text)]
    next_num = (max(nums) + 1) if nums else 1
    marker = f"[^{next_num}]"

    cur = editor.textCursor()
    cur.beginEditBlock()
    cur.insertText(marker)
    end_cur = editor.textCursor()
    end_cur.movePosition(QTextCursor.End)
    existing = editor.toPlainText()
    prefix = ""
    if existing and not existing.endswith("\n\n"):
        prefix = "\n" if existing.endswith("\n") else "\n\n"
    end_cur.insertText(f"{prefix}[^{next_num}]: ")
    cur.endEditBlock()
    editor.setTextCursor(end_cur)
    editor.ensureCursorVisible()
    return next_num


def build_markdown_table(headers, rows, align="left"):
    """Return a clean GFM pipe table string."""
    cols = max(1, len(headers))
    norm_headers = [str(h or "").strip() or f"Column {i + 1}" for i, h in enumerate(headers)]
    if align == "center":
        sep = ":---:"
    elif align == "right":
        sep = "---:"
    else:
        sep = "---"
    lines = [
        "| " + " | ".join(norm_headers) + " |",
        "| " + " | ".join([sep] * cols) + " |",
    ]
    for r in rows:
        padded = [str(r[i] if i < len(r) else "").strip() for i in range(cols)]
        lines.append("| " + " | ".join(padded) + " |")
    return "\n".join(lines) + "\n"


class TableBuilderDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Insert Markdown Table")
        self.resize(520, 400)
        self.result_markdown = ""

        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.cols_spin = QSpinBox()
        self.cols_spin.setRange(1, 10)
        self.cols_spin.setValue(3)
        self.rows_spin = QSpinBox()
        self.rows_spin.setRange(1, 25)
        self.rows_spin.setValue(3)
        self.align_cb = QComboBox()
        self.align_cb.addItems(["left", "center", "right"])
        self.headers_edit = QLineEdit("Name, Role, Notes")
        self.headers_edit.setPlaceholderText("Comma-separated column headers")
        form.addRow("Columns:", self.cols_spin)
        form.addRow("Body Rows:", self.rows_spin)
        form.addRow("Alignment:", self.align_cb)
        form.addRow("Headers:", self.headers_edit)
        lay.addLayout(form)

        lay.addWidget(QLabel("Preview:"))
        self.preview = QTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setFont(QFont("Monospace", 10))
        lay.addWidget(self.preview, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        insert_btn = QPushButton("Insert Table")
        insert_btn.clicked.connect(self._on_insert)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(insert_btn)
        lay.addLayout(btn_row)

        self.cols_spin.valueChanged.connect(self._update_preview)
        self.rows_spin.valueChanged.connect(self._update_preview)
        self.align_cb.currentIndexChanged.connect(self._update_preview)
        self.headers_edit.textChanged.connect(self._update_preview)
        self._update_preview()

    def _build_current(self):
        n_cols = self.cols_spin.value()
        n_rows = self.rows_spin.value()
        raw_h = [h.strip() for h in self.headers_edit.text().split(",") if h.strip()]
        headers = [raw_h[i] if i < len(raw_h) else f"Header {i + 1}" for i in range(n_cols)]
        rows = [["" for _ in range(n_cols)] for _ in range(n_rows)]
        return build_markdown_table(headers, rows, align=self.align_cb.currentText())

    def _update_preview(self):
        self.preview.setPlainText(self._build_current())

    def _on_insert(self):
        self.result_markdown = self._build_current()
        self.accept()


# ---------------------------------------------------------------------------
# 4. Chapter-Length Balance Chart (`QPainter`)
# ---------------------------------------------------------------------------

def compute_chapter_balance(root_folder, tracker=None):
    """Collect ordered (rel_path, label, words) and balance statistics."""
    rels = []
    for dp, dns, fns in os.walk(root_folder):
        dns[:] = sorted(d for d in dns if not d.startswith("."))
        for fn in sorted(fns):
            if fn.startswith(".") or not fn.lower().endswith(".md") or fn == "worldbuilding_notes.md":
                continue
            full_p = os.path.join(dp, fn)
            rel_p = os.path.relpath(full_p, root_folder).replace("\\", "/")
            if tracker is not None and (tracker.is_ignored(rel_p) or tracker.is_lecture_note(rel_p)):
                continue
            rels.append(rel_p)
    if tracker is not None:
        rels = tracker.get_ordered_chapters(rels)
    entries = []
    for rel_p in rels:
        full_p = os.path.join(root_folder, rel_p)
        try:
            with open(full_p, "r", encoding="utf-8", errors="replace") as f:
                wc = count_words(f.read())
        except OSError:
            wc = 0
        entries.append((rel_p, os.path.splitext(os.path.basename(rel_p))[0], wc))
    counts = [e[2] for e in entries]
    total = sum(counts)
    mean = (total / len(counts)) if counts else 0.0
    median = statistics.median(counts) if counts else 0.0
    return {"entries": entries, "total": total, "mean": mean, "median": median}


class _BalanceCanvas(QWidget):
    def __init__(self, stats, theme, on_open_rel=None):
        super().__init__()
        self._stats = stats
        self._theme = theme or {}
        self._on_open_rel = on_open_rel
        self._row_h = 30
        self._pad = 16
        self._rects = []
        n = max(1, len(stats.get("entries") or []))
        self.setMinimumSize(580, n * self._row_h + self._pad * 2 + 24)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        bg = QColor(self._theme.get("bg_panel", "#181825"))
        fg = QColor(self._theme.get("text", "#cdd6f4"))
        muted = QColor(self._theme.get("muted", "#a6adc8"))
        accent = QColor(self._theme.get("accent", "#f9e2af"))
        border = QColor(self._theme.get("border", "#313244"))
        short_c = QColor("#89b4fa")
        long_c = QColor("#f38ba8")
        ok_c = QColor("#a6e3a1")

        p.fillRect(self.rect(), bg)
        entries = self._stats.get("entries") or []
        if not entries:
            p.setPen(muted)
            p.drawText(self.rect(), Qt.AlignCenter, "No chapters or documents found.")
            return

        label_w = 190
        value_w = 78
        bar_x = self._pad + label_w
        bar_max_w = max(120, self.width() - bar_x - value_w - self._pad)
        max_wc = max(1, max(e[2] for e in entries))
        mean = self._stats.get("mean", 0.0)
        self._rects = []

        # Mean vertical dashed line
        if mean > 0:
            mx = bar_x + int((mean / max_wc) * bar_max_w)
            pen = QPen(accent, 1.5, Qt.DashLine)
            p.setPen(pen)
            p.drawLine(mx, self._pad - 4, mx, self._pad + len(entries) * self._row_h)
            p.setPen(accent)
            p.setFont(QFont("Sans", 8))
            p.drawText(mx - 42, self._pad + len(entries) * self._row_h + 14, 90, 14, Qt.AlignCenter, f"avg {int(round(mean)):,}")

        p.setFont(QFont("Sans", 9))
        for i, (rel_p, label, wc) in enumerate(entries):
            y = self._pad + i * self._row_h
            row_rect = QRectF(self._pad, y, self.width() - self._pad * 2, self._row_h - 4)
            self._rects.append((row_rect, rel_p))

            p.setPen(fg)
            elided = p.fontMetrics().elidedText(label, Qt.ElideRight, label_w - 10)
            p.drawText(QRectF(self._pad, y, label_w - 10, self._row_h - 4), Qt.AlignVCenter | Qt.AlignRight, elided)

            track = QRectF(bar_x, y + 6, bar_max_w, self._row_h - 16)
            p.setPen(Qt.NoPen)
            p.setBrush(border)
            p.drawRoundedRect(track, 4, 4)

            bw = max(2, int((wc / max_wc) * bar_max_w)) if wc > 0 else 0
            if mean > 0 and wc < mean * 0.5:
                col = short_c
            elif mean > 0 and wc > mean * 1.5:
                col = long_c
            else:
                col = ok_c
            if bw > 0:
                p.setBrush(col)
                p.drawRoundedRect(QRectF(bar_x, y + 6, bw, self._row_h - 16), 4, 4)

            p.setPen(muted)
            p.drawText(QRectF(bar_x + bar_max_w + 8, y, value_w - 8, self._row_h - 4), Qt.AlignVCenter | Qt.AlignLeft, f"{wc:,}")

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self._on_open_rel:
            pos = event.position()
            for r, rel_p in self._rects:
                if r.contains(pos):
                    self._on_open_rel(rel_p)
                    return


class ChapterBalanceDialog(QDialog):
    def __init__(self, parent, root_folder, tracker=None, theme=None, on_open_rel=None):
        super().__init__(parent)
        self.setWindowTitle("Chapter Length Balance")
        self.resize(680, 460)
        stats = compute_chapter_balance(root_folder, tracker=tracker)
        self.stats = stats

        lay = QVBoxLayout(self)
        summary = QLabel(
            f"{len(stats['entries'])} section(s)  •  Total: {stats['total']:,} words  •  "
            f"Mean: {int(round(stats['mean'])):,}  •  Median: {int(round(stats['median'])):,}  "
            "(Blue: <50% avg, Green: balanced, Red: >150% avg — click any bar to open)"
        )
        summary.setWordWrap(True)
        lay.addWidget(summary)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.canvas = _BalanceCanvas(stats, theme=theme, on_open_rel=on_open_rel)
        scroll.setWidget(self.canvas)
        lay.addWidget(scroll, 1)

        close_row = QHBoxLayout()
        close_row.addStretch(1)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        close_row.addWidget(close_btn)
        lay.addLayout(close_row)


# ---------------------------------------------------------------------------
# 5. Vault Health (Broken Links & Orphans) + Local 1-Hop Link Map
# ---------------------------------------------------------------------------

def _walk_project_md(root_folder):
    rels = []
    for dp, dns, fns in os.walk(root_folder):
        dns[:] = sorted(d for d in dns if not d.startswith("."))
        for fn in sorted(fns):
            if fn.startswith(".") or not fn.lower().endswith(".md") or fn == "worldbuilding_notes.md":
                continue
            rels.append(os.path.relpath(os.path.join(dp, fn), root_folder).replace("\\", "/"))
    return sorted(rels)


def _resolve_target_in_index(target, rel_map, stem_map):
    cleaned = str(target or "").strip().replace("\\", "/").lstrip("/")
    if not cleaned:
        return None
    low = cleaned.lower()
    if low in rel_map:
        return rel_map[low]
    if f"{low}.md" in rel_map:
        return rel_map[f"{low}.md"]
    stem = os.path.splitext(os.path.basename(cleaned))[0].lower()
    return stem_map.get(stem)


def analyze_vault_health(root_folder):
    """Scan all project Markdown files for `[[Wiki-Links]]`, broken targets, and orphans."""
    pages = _walk_project_md(root_folder)
    rel_map = {p.lower(): p for p in pages}
    stem_map = {}
    for p in pages:
        stem = os.path.splitext(os.path.basename(p))[0].lower()
        stem_map.setdefault(stem, p)

    outgoing = {p: [] for p in pages}
    incoming = {p: [] for p in pages}
    broken = []
    seen_broken = set()

    for rel_p in pages:
        full_p = os.path.join(root_folder, rel_p)
        try:
            with open(full_p, "r", encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        if is_encrypted_text(text):
            continue
        for m in INLINE_MARKER_RE.finditer(text):
            inner = m.group(1).strip()
            if not inner or ":" in inner:
                continue
            resolved = _resolve_target_in_index(inner, rel_map, stem_map)
            if resolved:
                if resolved not in outgoing[rel_p]:
                    outgoing[rel_p].append(resolved)
                if rel_p != resolved and rel_p not in incoming[resolved]:
                    incoming[resolved].append(rel_p)
            else:
                key = (rel_p, inner)
                if key not in seen_broken:
                    seen_broken.add(key)
                    broken.append((rel_p, inner))

    orphans = [p for p in pages if not incoming[p]]
    return {
        "pages": pages,
        "broken": broken,
        "orphans": orphans,
        "outgoing": outgoing,
        "incoming": incoming,
    }


class VaultHealthDialog(QDialog):
    def __init__(self, parent, root_folder, on_open_rel=None, on_create_missing=None):
        super().__init__(parent)
        self.setWindowTitle("Vault Health — Broken Links & Orphan Pages")
        self.resize(680, 440)
        self.root_folder = root_folder
        self.on_open_rel = on_open_rel
        self.on_create_missing = on_create_missing

        lay = QVBoxLayout(self)
        self.summary_lbl = QLabel("")
        lay.addWidget(self.summary_lbl)

        self.tabs = QTabWidget()
        # Broken links tab
        b_tab = QWidget()
        b_lay = QVBoxLayout(b_tab)
        self.broken_tbl = QTableWidget(0, 2)
        self.broken_tbl.setHorizontalHeaderLabels(["Source Page", "Missing [[Link]]"])
        self.broken_tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.broken_tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.broken_tbl.setSelectionBehavior(QTableWidget.SelectRows)
        self.broken_tbl.setEditTriggers(QTableWidget.NoEditTriggers)
        b_lay.addWidget(self.broken_tbl, 1)
        b_btns = QHBoxLayout()
        open_src_btn = QPushButton("Open Source")
        open_src_btn.clicked.connect(self._open_broken_source)
        create_btn = QPushButton("Create Missing Page")
        create_btn.clicked.connect(self._create_missing)
        b_btns.addWidget(open_src_btn)
        b_btns.addWidget(create_btn)
        b_btns.addStretch(1)
        b_lay.addLayout(b_btns)
        self.tabs.addTab(b_tab, "Broken Links")

        # Orphans tab
        o_tab = QWidget()
        o_lay = QVBoxLayout(o_tab)
        self.orphan_list = QListWidget()
        self.orphan_list.itemDoubleClicked.connect(self._open_orphan)
        o_lay.addWidget(self.orphan_list, 1)
        o_btns = QHBoxLayout()
        open_o_btn = QPushButton("Open Page")
        open_o_btn.clicked.connect(self._open_orphan)
        o_btns.addWidget(open_o_btn)
        o_btns.addStretch(1)
        o_lay.addLayout(o_btns)
        self.tabs.addTab(o_tab, "Orphan Pages")
        lay.addWidget(self.tabs, 1)

        close_row = QHBoxLayout()
        refresh_btn = QPushButton("Rescan")
        refresh_btn.clicked.connect(self._refresh)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        close_row.addWidget(refresh_btn)
        close_row.addStretch(1)
        close_row.addWidget(close_btn)
        lay.addLayout(close_row)
        self._refresh()

    def _refresh(self):
        self._report = analyze_vault_health(self.root_folder)
        broken = self._report["broken"]
        orphans = self._report["orphans"]
        self.summary_lbl.setText(
            f"Scanned {len(self._report['pages'])} page(s)  •  "
            f"{len(broken)} broken link(s)  •  {len(orphans)} orphan page(s) (no incoming links)"
        )
        self.broken_tbl.setRowCount(len(broken))
        for r, (src, target) in enumerate(broken):
            self.broken_tbl.setItem(r, 0, QTableWidgetItem(src))
            self.broken_tbl.setItem(r, 1, QTableWidgetItem(target))
        self.orphan_list.clear()
        for rel_p in orphans:
            self.orphan_list.addItem(rel_p)
        self.tabs.setTabText(0, f"Broken Links ({len(broken)})")
        self.tabs.setTabText(1, f"Orphan Pages ({len(orphans)})")

    def _open_broken_source(self):
        row = self.broken_tbl.currentRow()
        if row >= 0 and self.on_open_rel:
            self.on_open_rel(self.broken_tbl.item(row, 0).text())

    def _create_missing(self):
        row = self.broken_tbl.currentRow()
        if row >= 0 and self.on_create_missing:
            target = self.broken_tbl.item(row, 1).text()
            self.on_create_missing(target)
            self._refresh()

    def _open_orphan(self):
        it = self.orphan_list.currentItem()
        if it and self.on_open_rel:
            self.on_open_rel(it.text())


class _LinkMapCanvas(QWidget):
    def __init__(self, center_rel, incoming, outgoing_existing, outgoing_missing, theme, on_select=None):
        super().__init__()
        self._center = center_rel
        self._incoming = incoming
        self._out_ok = outgoing_existing
        self._out_miss = outgoing_missing
        self._theme = theme or {}
        self._on_select = on_select
        self._nodes = []
        rows = max(1, len(incoming), len(outgoing_existing) + len(outgoing_missing))
        self.setMinimumSize(640, max(300, rows * 52 + 80))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        bg = QColor(self._theme.get("bg_panel", "#181825"))
        card = QColor(self._theme.get("btn", "#313244"))
        fg = QColor(self._theme.get("text", "#cdd6f4"))
        accent = QColor(self._theme.get("accent", "#f9e2af"))
        muted = QColor(self._theme.get("muted", "#a6adc8"))
        missing_c = QColor("#fab387")

        p.fillRect(self.rect(), bg)
        self._nodes = []
        w, h = self.width(), self.height()
        node_w, node_h = 166, 36
        cx, cy = w / 2 - node_w / 2, h / 2 - node_h / 2
        center_rect = QRectF(cx, cy, node_w, node_h)

        # Draw edges then nodes
        left_x = 24
        right_x = w - node_w - 24

        def _layout_col(items, x):
            n = len(items)
            if n == 0:
                return []
            total_h = n * 48
            start_y = max(36, (h - total_h) / 2 + 6)
            return [(item, QRectF(x, start_y + i * 48, node_w, node_h)) for i, item in enumerate(items)]

        in_nodes = _layout_col(self._incoming, left_x)
        out_items = [(t, False) for t in self._out_ok] + [(t, True) for t in self._out_miss]
        out_nodes = _layout_col(out_items, right_x)

        p.setFont(QFont("Sans", 8))
        p.setPen(muted)
        p.drawText(left_x, 12, node_w, 16, Qt.AlignCenter, f"Incoming ({len(self._incoming)})")
        p.drawText(right_x, 12, node_w, 16, Qt.AlignCenter, f"Outgoing ({len(out_items)})")

        for rel_p, rect in in_nodes:
            p.setPen(QPen(accent, 1.4))
            p.drawLine(rect.right(), rect.center().y(), center_rect.left(), center_rect.center().y())

        for (target, is_miss), rect in out_nodes:
            pen = QPen(missing_c if is_miss else accent, 1.4, Qt.DashLine if is_miss else Qt.SolidLine)
            p.setPen(pen)
            p.drawLine(center_rect.right(), center_rect.center().y(), rect.left(), rect.center().y())

        p.setFont(QFont("Sans", 9))
        # Center node
        p.setPen(QPen(accent, 2.0))
        p.setBrush(QBrush(card))
        p.drawRoundedRect(center_rect, 8, 8)
        c_label = os.path.splitext(os.path.basename(self._center))[0]
        p.setPen(accent)
        p.drawText(center_rect.adjusted(6, 0, -6, 0), Qt.AlignCenter, p.fontMetrics().elidedText(c_label, Qt.ElideRight, node_w - 12))

        for rel_p, rect in in_nodes:
            p.setPen(QPen(accent, 1.0))
            p.setBrush(QBrush(card))
            p.drawRoundedRect(rect, 6, 6)
            lbl = os.path.splitext(os.path.basename(rel_p))[0]
            p.setPen(fg)
            p.drawText(rect.adjusted(6, 0, -6, 0), Qt.AlignCenter, p.fontMetrics().elidedText(lbl, Qt.ElideRight, node_w - 12))
            self._nodes.append((rect, rel_p, False))

        for (target, is_miss), rect in out_nodes:
            p.setPen(QPen(missing_c if is_miss else accent, 1.0, Qt.DashLine if is_miss else Qt.SolidLine))
            p.setBrush(QBrush(bg if is_miss else card))
            p.drawRoundedRect(rect, 6, 6)
            lbl = target if is_miss else os.path.splitext(os.path.basename(target))[0]
            p.setPen(missing_c if is_miss else fg)
            p.drawText(rect.adjusted(6, 0, -6, 0), Qt.AlignCenter, p.fontMetrics().elidedText(lbl, Qt.ElideRight, node_w - 12))
            self._nodes.append((rect, target, is_miss))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self._on_select:
            pos = event.position()
            for rect, target, is_miss in self._nodes:
                if rect.contains(pos):
                    self._on_select(target, is_miss)
                    return


class LocalLinkMapDialog(QDialog):
    def __init__(self, parent, root_folder, current_rel, theme=None, on_open_rel=None, on_create_missing=None):
        super().__init__(parent)
        self.setWindowTitle(f"Local Link Map — {os.path.basename(current_rel)}")
        self.resize(700, 420)
        report = analyze_vault_health(root_folder)
        incoming = report["incoming"].get(current_rel, [])
        out_ok = report["outgoing"].get(current_rel, [])
        out_miss = [t for src, t in report["broken"] if src == current_rel]

        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("1-hop link neighborhood (click any node to open; dashed amber nodes are missing pages)."))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)

        def _handle(target, is_miss):
            if is_miss and on_create_missing:
                on_create_missing(target)
                self.accept()
            elif not is_miss and on_open_rel:
                on_open_rel(target)
                self.accept()

        self.canvas = _LinkMapCanvas(current_rel, incoming, out_ok, out_miss, theme=theme, on_select=_handle)
        scroll.setWidget(self.canvas)
        lay.addWidget(scroll, 1)

        row = QHBoxLayout()
        row.addStretch(1)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        row.addWidget(close_btn)
        lay.addLayout(row)


# ---------------------------------------------------------------------------
# 6. Optional Local Read-Aloud (TTS)
# ---------------------------------------------------------------------------

def detect_tts_backend(platform_name=None, which_fn=None):
    """Return the first available local TTS command name for the current OS, or None."""
    plat = (platform_name or sys.platform).lower()
    which = which_fn or shutil.which
    if plat == "darwin":
        return "say" if which("say") else None
    if plat.startswith("win"):
        for cmd in ("powershell", "pwsh"):
            if which(cmd):
                return cmd
        return None
    for cmd in ("spd-say", "espeak-ng", "espeak"):
        if which(cmd):
            return cmd
    return None


def prepare_tts_text(raw_text):
    """Strip Markdown, HTML alignment tags, and `[[markers]]` for clean read-aloud output."""
    txt = strip_alignment_tags(str(raw_text or ""))
    txt = strip_inline_markers(txt)
    txt = re.sub(r"^\s*#{1,6}\s+", "", txt, flags=re.MULTILINE)
    txt = re.sub(r"^\s*[-*+]\s+\[[ xX]\]\s+", "", txt, flags=re.MULTILINE)
    txt = re.sub(r"^\s*[-*+>]\s+", "", txt, flags=re.MULTILINE)
    txt = re.sub(r"\*\*([^*]+)\*\*|__([^_]+)__|\*([^*]+)\*|_([^_]+)_|~~([^~]+)~~|`([^`]+)`",
                 lambda m: next(g for g in m.groups() if g is not None), txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt


class ReadAloudController:
    """Non-blocking subprocess wrapper for local Linux TTS engines."""

    def __init__(self, backend=None):
        self.backend = backend if backend is not None else detect_tts_backend()
        self._proc = None

    def is_speaking(self):
        return self._proc is not None and self._proc.poll() is None

    def stop(self):
        if self._proc is not None:
            try:
                if self._proc.poll() is None:
                    self._proc.terminate()
            except Exception:
                pass
            self._proc = None
        if self.backend == "spd-say":
            spd = shutil.which("spd-say")
            if spd:
                try:
                    subprocess.run([spd, "-S"], check=False, capture_output=True, timeout=0.5, **subprocess_kwargs())
                except Exception:
                    pass

    def speak(self, raw_text):
        self.stop()
        if not self.backend:
            return False
        exe = shutil.which(self.backend)
        if not exe:
            return False
        clean = prepare_tts_text(raw_text)
        if not clean:
            return False
        try:
            if self.backend in ("powershell", "pwsh"):
                ps_cmd = (
                    "Add-Type -AssemblyName System.Speech; "
                    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                    "$s.Speak([Console]::In.ReadToEnd())"
                )
                self._proc = subprocess.Popen(
                    [exe, "-NoProfile", "-Command", ps_cmd],
                    stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    **subprocess_kwargs(),
                )
                if self._proc.stdin is not None:
                    self._proc.stdin.write(clean.encode("utf-8"))
                    self._proc.stdin.close()
            else:
                self._proc = subprocess.Popen(
                    [exe, clean],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    **subprocess_kwargs(),
                )
            return True
        except Exception:
            self._proc = None
            return False


# ---------------------------------------------------------------------------
# 7. Optional File Password Lock & Encryption (Pure Python Stdlib)
# ---------------------------------------------------------------------------

ENC_PREFIX = "QUIRE-ENC-V1:"
_PBKDF2_ITERS = 200_000


def is_encrypted_text(text):
    return str(text or "").lstrip().startswith(ENC_PREFIX)


def _derive_keys(passphrase, salt):
    material = hashlib.pbkdf2_hmac(
        "sha256", passphrase.encode("utf-8"), salt, _PBKDF2_ITERS, dklen=64,
    )
    return material[:32], material[32:]


def _ctr_xor(data, enc_key, nonce):
    out = bytearray(len(data))
    block_idx = 0
    pos = 0
    while pos < len(data):
        counter = block_idx.to_bytes(8, "big")
        stream = hashlib.sha256(enc_key + nonce + counter).digest()
        chunk = data[pos:pos + len(stream)]
        for i, b in enumerate(chunk):
            out[pos + i] = b ^ stream[i]
        pos += len(chunk)
        block_idx += 1
    return bytes(out)


def encrypt_text(plaintext, passphrase):
    """Encrypt UTF-8 plaintext with PBKDF2-HMAC-SHA256 + SHA-256 CTR + HMAC-SHA256."""
    if not passphrase:
        raise ValueError("Passphrase cannot be empty.")
    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(16)
    enc_key, mac_key = _derive_keys(passphrase, salt)
    ct = _ctr_xor(plaintext.encode("utf-8"), enc_key, nonce)
    tag = hmac.new(mac_key, salt + nonce + ct, hashlib.sha256).digest()
    blob = base64.b64encode(salt + nonce + tag + ct).decode("ascii")
    return f"{ENC_PREFIX}{blob}\n"


def decrypt_text(ciphertext, passphrase):
    """Decrypt a `QUIRE-ENC-V1:` blob, verifying HMAC tag before returning plaintext."""
    raw = str(ciphertext or "").strip()
    if not raw.startswith(ENC_PREFIX):
        raise ValueError("File is not encrypted with Quire.")
    if not passphrase:
        raise ValueError("Passphrase cannot be empty.")
    try:
        blob = base64.b64decode(raw[len(ENC_PREFIX):].encode("ascii"), validate=True)
    except Exception as err:
        raise ValueError("Encrypted file data is corrupted.") from err
    if len(blob) < 64:
        raise ValueError("Encrypted file data is truncated.")
    salt = blob[:16]
    nonce = blob[16:32]
    tag = blob[32:64]
    ct = blob[64:]
    enc_key, mac_key = _derive_keys(passphrase, salt)
    expected = hmac.new(mac_key, salt + nonce + ct, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected):
        raise ValueError("Wrong passphrase or tampered file.")
    return _ctr_xor(ct, enc_key, nonce).decode("utf-8")


# ---------------------------------------------------------------------------
# 8. Optional Local Git Checkpoints
# ---------------------------------------------------------------------------

def git_is_available():
    return bool(shutil.which("git"))


def git_is_repo(root_folder):
    return os.path.isdir(os.path.join(root_folder, ".git"))


def _run_git(root_folder, args):
    git = shutil.which("git")
    if not git:
        raise RuntimeError("git is not installed on PATH.")
    return subprocess.run(
        [git] + list(args),
        cwd=root_folder, capture_output=True, text=True, check=False,
        **subprocess_kwargs(),
    )


def git_init_repo(root_folder):
    res = _run_git(root_folder, ["init"])
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or "git init failed")
    gi_path = os.path.join(root_folder, ".gitignore")
    if not os.path.exists(gi_path):
        atomic_write_text(gi_path, ".snapshots/\n.trash/\n__pycache__/\n")
    return True


def git_status_files(root_folder):
    if not git_is_repo(root_folder):
        return []
    res = _run_git(root_folder, ["status", "--short"])
    if res.returncode != 0:
        return []
    return [ln for ln in res.stdout.splitlines() if ln.strip()]


def git_create_checkpoint(root_folder, message):
    msg = (message or "").strip() or f"Checkpoint {datetime.datetime.now().strftime('%Y-%m-%d %H:%M')}"
    add_res = _run_git(root_folder, ["add", "-A"])
    if add_res.returncode != 0:
        raise RuntimeError(add_res.stderr.strip() or "git add failed")
    st = git_status_files(root_folder)
    if not st:
        return False
    res = _run_git(
        root_folder,
        [
            "-c", "user.name=Quire",
            "-c", "user.email=quire@local",
            "commit", "-m", msg,
        ],
    )
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or res.stdout.strip() or "git commit failed")
    return True


def git_list_commits(root_folder, limit=30):
    if not git_is_repo(root_folder):
        return []
    res = _run_git(root_folder, ["log", f"-n{int(limit)}", "--pretty=format:%h\t%ad\t%s", "--date=short"])
    if res.returncode != 0:
        return []
    out = []
    for ln in res.stdout.splitlines():
        parts = ln.split("\t", 2)
        if len(parts) == 3:
            out.append({"rev": parts[0], "date": parts[1], "subject": parts[2]})
    return out


def git_commit_diff(root_folder, rev):
    res = _run_git(root_folder, ["show", "--stat", "--patch", rev])
    return res.stdout if res.returncode == 0 else (res.stderr or "")


def git_restore_file(root_folder, rev, rel_path):
    safe_subpath(root_folder, root_folder, rel_path)
    res = _run_git(root_folder, ["checkout", rev, "--", rel_path])
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or "git checkout failed")
    return True


class GitCheckpointsDialog(QDialog):
    def __init__(self, parent, root_folder, current_rel=None, on_changed=None):
        super().__init__(parent)
        self.setWindowTitle("Local Git Checkpoints")
        self.resize(740, 500)
        self.root_folder = root_folder
        self.current_rel = current_rel
        self.on_changed = on_changed

        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.status_lbl = QLabel("")
        top.addWidget(self.status_lbl, 1)
        self.init_btn = QPushButton("Initialize Git Repo")
        self.init_btn.clicked.connect(self._init_repo)
        self.commit_btn = QPushButton("+ Create Checkpoint")
        self.commit_btn.clicked.connect(self._create_checkpoint)
        top.addWidget(self.init_btn)
        top.addWidget(self.commit_btn)
        lay.addLayout(top)

        split = QSplitter(Qt.Horizontal)
        self.commit_list = QListWidget()
        self.commit_list.currentItemChanged.connect(self._on_commit_selected)
        self.diff_view = QTextEdit()
        self.diff_view.setReadOnly(True)
        self.diff_view.setFont(QFont("Monospace", 9))
        split.addWidget(self.commit_list)
        split.addWidget(self.diff_view)
        split.setSizes([280, 440])
        lay.addWidget(split, 1)

        bot = QHBoxLayout()
        self.restore_btn = QPushButton("Restore Current File from Checkpoint")
        self.restore_btn.clicked.connect(self._restore_current)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        bot.addWidget(self.restore_btn)
        bot.addStretch(1)
        bot.addWidget(close_btn)
        lay.addLayout(bot)
        self._refresh()

    def _refresh(self):
        if not git_is_available():
            self.status_lbl.setText("git is not installed on this system.")
            self.init_btn.setEnabled(False)
            self.commit_btn.setEnabled(False)
            self.restore_btn.setEnabled(False)
            return
        is_repo = git_is_repo(self.root_folder)
        self.init_btn.setVisible(not is_repo)
        self.commit_btn.setEnabled(is_repo)
        self.restore_btn.setEnabled(is_repo and bool(self.current_rel))
        if not is_repo:
            self.status_lbl.setText("Not a Git repository yet. Click 'Initialize Git Repo' for whole-project checkpoints.")
            self.commit_list.clear()
            self.diff_view.clear()
            return
        dirty = git_status_files(self.root_folder)
        self.status_lbl.setText(f"{len(dirty)} uncommitted change(s).")
        self.commit_list.clear()
        for c in git_list_commits(self.root_folder):
            it = QListWidgetItem(f"{c['rev']}  {c['date']}  —  {c['subject']}")
            it.setData(Qt.UserRole, c["rev"])
            self.commit_list.addItem(it)
        if self.commit_list.count() > 0:
            self.commit_list.setCurrentRow(0)

    def _init_repo(self):
        try:
            git_init_repo(self.root_folder)
            self._refresh()
        except Exception as err:
            QMessageBox.warning(self, "Git Init Failed", str(err))

    def _create_checkpoint(self):
        msg, ok = QInputDialog.getText(self, "Create Checkpoint", "Checkpoint message:")
        if not ok:
            return
        try:
            created = git_create_checkpoint(self.root_folder, msg)
            if not created:
                QMessageBox.information(self, "No Changes", "Nothing changed since the last checkpoint.")
            self._refresh()
        except Exception as err:
            QMessageBox.warning(self, "Checkpoint Failed", str(err))

    def _on_commit_selected(self, cur, _prev):
        if not cur:
            self.diff_view.clear()
            return
        rev = cur.data(Qt.UserRole)
        self.diff_view.setPlainText(git_commit_diff(self.root_folder, rev))

    def _restore_current(self):
        cur = self.commit_list.currentItem()
        if not cur or not self.current_rel:
            return
        rev = cur.data(Qt.UserRole)
        ans = QMessageBox.question(
            self, "Restore File",
            f"Restore '{self.current_rel}' from checkpoint {rev}?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if ans != QMessageBox.Yes:
            return
        try:
            git_restore_file(self.root_folder, rev, self.current_rel)
            if self.on_changed:
                self.on_changed(self.current_rel)
            self._refresh()
        except Exception as err:
            QMessageBox.warning(self, "Restore Failed", str(err))
