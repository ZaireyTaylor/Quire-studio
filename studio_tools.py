import datetime
import difflib
import html
import os
import re
from PySide6.QtCore import Qt, QTimer
from edition import IS_PUBLIC, atomic_write_json, atomic_write_text, load_json_file, read_text_file
from PySide6.QtGui import QColor, QFont, QTextBlockFormat, QTextCursor
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
    QSplitter, QTableWidget, QTableWidgetItem, QTabWidget, QTextEdit, QVBoxLayout, QWidget
)
from checker import add_custom_word, analyze_prose, check_word_capitalization, find_misspelled_words, get_suggestions, is_unknown_word
from feature_pack import decrypt_text, encrypt_text, is_encrypted_text
from formatting import extract_inline_markers, format_apa7_intext, format_apa7_reference, parse_block
from modes import estimate_syllables

AUTO_SNAPSHOT_LABEL = "auto"
DEFAULT_MAX_AUTO_SNAPSHOTS = 14
_AUTO_SNAP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}_auto(?:_\d+)?\.md$")


def is_auto_snapshot_name(filename):
    return bool(_AUTO_SNAP_RE.match(os.path.basename(filename or "")))


def _snapshot_dir(root_folder, chapter_rel):
    safe_name = chapter_rel.replace("/", "__").replace(chr(92), "__")
    return os.path.join(root_folder, ".snapshots", safe_name)


def has_auto_snapshot_for_day(root_folder, chapter_rel, day=None):
    snap_dir = _snapshot_dir(root_folder, chapter_rel)
    if not os.path.isdir(snap_dir):
        return False
    prefix = (day or datetime.date.today()).isoformat() + "_"
    try:
        for fn in os.listdir(snap_dir):
            if fn.startswith(prefix) and is_auto_snapshot_name(fn):
                return True
    except OSError:
        return False
    return False


def prune_auto_snapshots(root_folder, chapter_rel, max_auto=DEFAULT_MAX_AUTO_SNAPSHOTS):
    """Delete oldest automatic daily snapshots beyond `max_auto`. Never deletes manual snapshots."""
    snap_dir = _snapshot_dir(root_folder, chapter_rel)
    if not os.path.isdir(snap_dir):
        return []
    keep = max(1, int(max_auto))
    try:
        autos = sorted(fn for fn in os.listdir(snap_dir) if is_auto_snapshot_name(fn))
    except OSError:
        return []
    removed = []
    while len(autos) > keep:
        oldest = autos.pop(0)
        fp = os.path.join(snap_dir, oldest)
        try:
            os.remove(fp)
            removed.append(fp)
        except OSError:
            pass
    return removed


def create_chapter_snapshot(root_folder, chapter_rel, text, label="", passphrase=None, timestamp=None):
    """Save a timestamped backup snapshot of a chapter under .snapshots/.

    Pass the file's passphrase for a locked chapter so the snapshot is encrypted too.
    """
    if passphrase and not is_encrypted_text(text):
        text = encrypt_text(text, passphrase)
    snap_dir = _snapshot_dir(root_folder, chapter_rel)
    os.makedirs(snap_dir, exist_ok=True)
    dt = timestamp if isinstance(timestamp, datetime.datetime) else datetime.datetime.now()
    ts = dt.strftime("%Y-%m-%d_%H-%M-%S")
    safe_label = re.sub(r"[^\w.\-]+", "_", label).strip("_") if label else ""
    suffix = ("_" + safe_label) if safe_label else ""
    snap_path = os.path.join(snap_dir, f"{ts}{suffix}.md")
    if os.path.exists(snap_path):
        idx = 1
        while os.path.exists(os.path.join(snap_dir, f"{ts}{suffix}_{idx}.md")):
            idx += 1
        snap_path = os.path.join(snap_dir, f"{ts}{suffix}_{idx}.md")
    atomic_write_text(snap_path, text)
    return snap_path


def maybe_create_daily_auto_snapshot(
    root_folder, chapter_rel, original_text, passphrase=None,
    max_auto=DEFAULT_MAX_AUTO_SNAPSHOTS, day=None,
):
    """Create one automatic snapshot per chapter per day before its first saved edit."""
    if original_text is None:
        return None
    target_day = day or datetime.date.today()
    if has_auto_snapshot_for_day(root_folder, chapter_rel, day=target_day):
        return None
    ts = datetime.datetime.combine(target_day, datetime.time(0, 0, 0)) if day is not None else None
    snap_path = create_chapter_snapshot(
        root_folder, chapter_rel, original_text,
        label=AUTO_SNAPSHOT_LABEL, passphrase=passphrase, timestamp=ts,
    )
    prune_auto_snapshots(root_folder, chapter_rel, max_auto=max_auto)
    return snap_path

class FindReplaceDialog(QDialog):
    def __init__(self, parent, root_folder, on_done_callback):
        super().__init__(parent)
        self.setWindowTitle("Find & Replace Across Manuscript")
        self.resize(680, 440)
        self.root_folder = root_folder
        self.on_done_callback = on_done_callback

        layout = QVBoxLayout(self)
        row1 = QHBoxLayout()
        row1.addWidget(QLabel("Find:"))
        self.find_edit = QLineEdit()
        row1.addWidget(self.find_edit, 1)
        row1.addWidget(QLabel("Replace:"))
        self.repl_edit = QLineEdit()
        row1.addWidget(self.repl_edit, 1)
        layout.addLayout(row1)

        opts = QHBoxLayout()
        self.case_chk = QCheckBox("Case sensitive")
        self.word_chk = QCheckBox("Whole words only")
        search_btn = QPushButton("Find All")
        search_btn.clicked.connect(self.run_search)
        repl_btn = QPushButton("Replace All Across Book")
        repl_btn.clicked.connect(self.run_replace)
        opts.addWidget(self.case_chk)
        opts.addWidget(self.word_chk)
        opts.addStretch(1)
        opts.addWidget(search_btn)
        opts.addWidget(repl_btn)
        layout.addLayout(opts)

        self.results_tbl = QTableWidget()
        self.results_tbl.setColumnCount(3)
        self.results_tbl.setHorizontalHeaderLabels(["Chapter", "Matches", "Preview"])
        self.results_tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.results_tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.results_tbl.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.results_tbl.setEditTriggers(QTableWidget.NoEditTriggers)
        layout.addWidget(self.results_tbl)

        self.status_lbl = QLabel("Enter a search term and click Find All.")
        layout.addWidget(self.status_lbl)

    def _build_pattern(self):
        term = self.find_edit.text()
        if not term:
            return None
        esc = re.escape(term)
        if self.word_chk.isChecked():
            esc = r"\b" + esc + r"\b"
        flags = 0 if self.case_chk.isChecked() else re.IGNORECASE
        return re.compile(esc, flags)

    def _iter_chapter_files(self):
        for dirpath, dirnames, filenames in os.walk(self.root_folder):
            dirnames[:] = sorted([d for d in dirnames if not d.startswith(".")])
            for fn in sorted(filenames):
                if fn.lower().endswith(".md") and not fn.startswith(".") and fn != "worldbuilding_notes.md":
                    yield os.path.join(dirpath, fn)

    def run_search(self):
        pat = self._build_pattern()
        if not pat:
            return
        rows = []
        total_hits = 0
        locked = 0
        for fp in self._iter_chapter_files():
            try:
                text = read_text_file(fp)
            except OSError:
                continue
            if is_encrypted_text(text):
                locked += 1
                continue
            matches = list(pat.finditer(text))
            if matches:
                total_hits += len(matches)
                m = matches[0]
                snippet = text[max(0, m.start() - 25):min(len(text), m.end() + 35)].replace("\n", " ")
                rows.append((os.path.relpath(fp, self.root_folder), str(len(matches)), f"...{snippet}..."))
        self.results_tbl.setRowCount(len(rows))
        for r, (rel, cnt, prev) in enumerate(rows):
            self.results_tbl.setItem(r, 0, QTableWidgetItem(rel))
            c_item = QTableWidgetItem(cnt)
            c_item.setTextAlignment(Qt.AlignCenter)
            self.results_tbl.setItem(r, 1, c_item)
            self.results_tbl.setItem(r, 2, QTableWidgetItem(prev))
        self.status_lbl.setText(f"Found {total_hits} match(es) across {len(rows)} chapter(s)." + self._locked_note(locked))

    @staticmethod
    def _locked_note(count):
        return f" Skipped {count} locked file(s)." if count else ""

    def run_replace(self):
        pat = self._build_pattern()
        if not pat:
            return
        repl = self.repl_edit.text()
        ans = QMessageBox.question(
            self, "Confirm Whole-Book Replace",
            f"Replace all occurrences of \x27{self.find_edit.text()}\x27 with \x27{repl}\x27 across every chapter?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if ans != QMessageBox.Yes:
            return
        changed_files = 0
        total_repls = 0
        locked = 0
        for fp in self._iter_chapter_files():
            try:
                text = read_text_file(fp)
            except OSError:
                continue
            # Editing ciphertext would make the file impossible to unlock
            if is_encrypted_text(text):
                locked += 1
                continue
            new_text, count = pat.subn(lambda _: repl, text)
            if count > 0:
                rel = os.path.relpath(fp, self.root_folder)
                create_chapter_snapshot(self.root_folder, rel, text, label="before_bulk_replace")
                atomic_write_text(fp, new_text)
                changed_files += 1
                total_repls += count
        self.run_search()
        self.status_lbl.setText(f"Replaced {total_repls} occurrence(s) across {changed_files} chapter(s) (backup snapshots saved)." + self._locked_note(locked))
        if self.on_done_callback:
            self.on_done_callback()


class SnapshotDialog(QDialog):
    def __init__(self, parent, root_folder, chapter_rel, current_text, on_restore_callback, passphrase=None):
        super().__init__(parent)
        self.setWindowTitle(f"Snapshots — {chapter_rel}")
        self.resize(880, 540)
        self.root_folder = root_folder
        self.chapter_rel = chapter_rel
        self.current_text = current_text
        self.on_restore_callback = on_restore_callback
        self._passphrase = passphrase

        safe_name = chapter_rel.replace("/", "__").replace(chr(92), "__")
        self.snap_dir = os.path.join(root_folder, ".snapshots", safe_name)
        os.makedirs(self.snap_dir, exist_ok=True)

        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        take_btn = QPushButton("+ Take Snapshot Now")
        take_btn.clicked.connect(self.take_snapshot)
        restore_btn = QPushButton("Restore Selected Snapshot")
        restore_btn.clicked.connect(self.restore_selected)
        top.addWidget(take_btn)
        top.addWidget(restore_btn)
        top.addStretch(1)
        layout.addLayout(top)

        split = QSplitter(Qt.Horizontal)
        self.list_widget = QListWidget()
        self.list_widget.currentItemChanged.connect(self.preview_snapshot)
        split.addWidget(self.list_widget)

        self.view_tabs = QTabWidget()
        self.preview = QTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setFont(QFont("Georgia", 11))
        self.view_tabs.addTab(self.preview, "Preview")

        diff_wrap = QWidget()
        diff_lay = QVBoxLayout(diff_wrap)
        diff_lay.setContentsMargins(0, 4, 0, 0)
        self.diff_summary_lbl = QLabel("Select a snapshot to compare with current text.")
        diff_lay.addWidget(self.diff_summary_lbl)
        diff_split = QSplitter(Qt.Horizontal)
        left_box = QWidget()
        l_lay = QVBoxLayout(left_box)
        l_lay.setContentsMargins(0, 0, 0, 0)
        l_lay.addWidget(QLabel("Selected Snapshot"))
        self.diff_left = QTextEdit()
        self.diff_left.setReadOnly(True)
        self.diff_left.setFont(QFont("Monospace", 10))
        l_lay.addWidget(self.diff_left)
        right_box = QWidget()
        r_lay = QVBoxLayout(right_box)
        r_lay.setContentsMargins(0, 0, 0, 0)
        r_lay.addWidget(QLabel("Current Chapter"))
        self.diff_right = QTextEdit()
        self.diff_right.setReadOnly(True)
        self.diff_right.setFont(QFont("Monospace", 10))
        r_lay.addWidget(self.diff_right)
        diff_split.addWidget(left_box)
        diff_split.addWidget(right_box)
        diff_lay.addWidget(diff_split, 1)
        # Sync vertical scrollbars
        self.diff_left.verticalScrollBar().valueChanged.connect(self.diff_right.verticalScrollBar().setValue)
        self.diff_right.verticalScrollBar().valueChanged.connect(self.diff_left.verticalScrollBar().setValue)
        self.view_tabs.addTab(diff_wrap, "Side-by-Side Diff")

        split.addWidget(self.view_tabs)
        split.setSizes([240, 620])
        layout.addWidget(split, 1)

        self.refresh_list()

    def refresh_list(self):
        self.list_widget.clear()
        files = sorted([f for f in os.listdir(self.snap_dir) if f.lower().endswith(".md")], reverse=True)
        for fn in files:
            item = QListWidgetItem(os.path.splitext(fn)[0])
            item.setData(Qt.UserRole, os.path.join(self.snap_dir, fn))
            self.list_widget.addItem(item)
        if files:
            self.list_widget.setCurrentRow(0)
        else:
            self.preview.setPlainText("No snapshots yet. Click \x27+ Take Snapshot Now\x27 before major edits.")
            self.diff_left.clear()
            self.diff_right.setPlainText(self.current_text)
            self.diff_summary_lbl.setText("No snapshots to diff yet.")

    def take_snapshot(self, checked=False, auto_label=None):
        label = auto_label
        if not label:
            txt, ok = QInputDialog.getText(self, "Snapshot Label", "Optional note (e.g. Before scene cut):")
            if not ok:
                return
            label = txt.strip()
        create_chapter_snapshot(self.root_folder, self.chapter_rel, self.current_text, label=label, passphrase=self._passphrase)
        self.refresh_list()

    def _populate_diff(self, snap_text, cur_text):
        snap_lines = snap_text.splitlines()
        cur_lines = cur_text.splitlines()
        sm = difflib.SequenceMatcher(None, snap_lines, cur_lines)
        self.diff_left.clear()
        self.diff_right.clear()
        lc = QTextCursor(self.diff_left.document())
        rc = QTextCursor(self.diff_right.document())
        added = 0
        removed = 0
        first = True

        def _append_pair(l_text, r_text, l_bg=None, r_bg=None):
            nonlocal first
            lbf = QTextBlockFormat()
            rbf = QTextBlockFormat()
            if l_bg is not None:
                lbf.setBackground(l_bg)
            if r_bg is not None:
                rbf.setBackground(r_bg)
            if first:
                lc.setBlockFormat(lbf)
                rc.setBlockFormat(rbf)
                first = False
            else:
                lc.insertBlock(lbf)
                rc.insertBlock(rbf)
            lc.insertText(l_text)
            rc.insertText(r_text)

        del_bg = QColor(243, 139, 168, 55)
        add_bg = QColor(166, 227, 161, 55)
        chg_bg = QColor(249, 226, 175, 55)
        pad_bg = QColor(127, 132, 156, 28)

        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal":
                for k in range(i2 - i1):
                    _append_pair(snap_lines[i1 + k], cur_lines[j1 + k])
            elif tag == "delete":
                for k in range(i1, i2):
                    _append_pair(snap_lines[k], "", del_bg, pad_bg)
                    removed += 1
            elif tag == "insert":
                for k in range(j1, j2):
                    _append_pair("", cur_lines[k], pad_bg, add_bg)
                    added += 1
            elif tag == "replace":
                span = max(i2 - i1, j2 - j1)
                for k in range(span):
                    has_l = (i1 + k) < i2
                    has_r = (j1 + k) < j2
                    if has_l:
                        removed += 1
                    if has_r:
                        added += 1
                    _append_pair(
                        snap_lines[i1 + k] if has_l else "",
                        cur_lines[j1 + k] if has_r else "",
                        chg_bg if has_l else pad_bg,
                        chg_bg if has_r else pad_bg,
                    )

        self.diff_summary_lbl.setText(f"Diff (Snapshot → Current):  +{added} added / -{removed} removed line(s)")

    def preview_snapshot(self, cur, prev):
        if not cur:
            return
        fp = cur.data(Qt.UserRole)
        if fp and os.path.exists(fp):
            snap_text = self._read_snapshot(fp)
            if snap_text is None:
                self.preview.setPlainText("This snapshot is locked with a different passphrase.")
                self.diff_left.clear()
                self.diff_right.clear()
                self.diff_summary_lbl.setText("Can't compare a locked snapshot.")
                return
            self.preview.setPlainText(snap_text)
            self._populate_diff(snap_text, self.current_text)

    def _read_snapshot(self, fp):
        """Return the snapshot's text, or None if it can't be unlocked."""
        text = read_text_file(fp)
        if is_encrypted_text(text):
            try:
                return decrypt_text(text, self._passphrase)
            except ValueError:
                return None
        return text

    def restore_selected(self):
        cur = self.list_widget.currentItem()
        if not cur:
            return
        fp = cur.data(Qt.UserRole)
        if not fp or not os.path.exists(fp):
            return
        restored_text = self._read_snapshot(fp)
        if restored_text is None:
            QMessageBox.warning(self, "Snapshot Locked", "This snapshot is locked with a different passphrase.")
            return
        ans = QMessageBox.question(
            self, "Restore Snapshot?",
            "Replace current chapter text with this snapshot? (A backup snapshot of your current text will be saved first.)",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if ans == QMessageBox.Yes and fp:
            self.take_snapshot(auto_label="auto_before_restore")
            if self.on_restore_callback:
                self.on_restore_callback(restored_text)
            self.accept()


def discover_sibling_vault_dirs(root_folder):
    """In Quire Personal, detect sibling Characters/, Assorted notes/, Images/ folders."""
    if IS_PUBLIC or not root_folder or not os.path.isdir(root_folder):
        return {}
    parent = os.path.dirname(os.path.abspath(root_folder))
    found = {}
    for name in ("Characters", "Assorted notes", "Images"):
        cand = os.path.join(parent, name)
        if os.path.isdir(cand):
            found[name] = cand
    return found


_CHAR_YAML_KEYS = {
    "birthdate", "eye colour", "hair colour", "skin colour",
    "proficiency", "race", "allegiance", "birthplace", "sacred tree",
}
_HEX_COLOR_RE = re.compile(r"\b([0-9A-Fa-f]{6})\b")


def render_character_card_html(md_text, md_path="", images_dirs=None, theme=None):
    """Render structured YAML character sheets as a styled HTML card with portrait & color swatches."""
    if not md_text or not md_text.startswith("---"):
        return None
    end_idx = md_text.find("\n---", 3)
    if end_idx == -1:
        return None
    fm_raw = md_text[3:end_idx]
    body_raw = md_text[end_idx + 4:].lstrip("\r\n")
    meta = {}
    for line in fm_raw.splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        key = k.strip()
        val = v.strip().strip("'").strip('"').strip("$").strip()
        if key:
            meta[key] = val
    hits = sum(1 for k in meta if k.lower() in _CHAR_YAML_KEYS)
    if hits < 2:
        return None

    t = theme or {}
    bg_panel = t.get("bg_panel", "#1e1e2e")
    bg_bar = t.get("bg_bar", "#181825")
    text_col = t.get("text", "#cdd6f4")
    muted_col = t.get("muted", "#a6adc8")
    accent_col = t.get("accent", "#e69524")
    border_col = t.get("border", "#313244")

    name = meta.get("title") or (os.path.splitext(os.path.basename(md_path))[0] if md_path else "Character")
    if name.lower() == "none" and md_path:
        name = os.path.splitext(os.path.basename(md_path))[0]
    subtitle = meta.get("subtitle", "")
    if subtitle.lower() == "none":
        subtitle = ""

    img_html = ""
    img_name = meta.get("image", "").strip()
    if img_name and img_name.lower() != "none":
        search_dirs = list(images_dirs or [])
        if md_path:
            search_dirs.append(os.path.dirname(os.path.abspath(md_path)))
        for sd in search_dirs:
            cand = os.path.join(sd, img_name)
            if os.path.isfile(cand):
                img_url = "file://" + cand.replace(" ", "%20")
                img_html = f'<img src="{html.escape(img_url)}" width="110" style="border-radius:8px;border:1px solid {border_col};margin-right:12px;" />'
                break

    rows_html = []
    skip_keys = {"title", "subtitle", "image", "tags"}
    for k, v in meta.items():
        if k.lower() in skip_keys or not v or v.lower() == "none":
            continue
        val_html = html.escape(v)
        if k.lower() in ("skin colour", "eye colour", "hair colour"):
            hm = _HEX_COLOR_RE.search(v)
            if hm:
                hx = f"#{hm.group(1)}"
                swatch = f'<span style="background-color:{hx};color:{hx};border:1px solid {border_col};">&nbsp;&nbsp;&nbsp;&nbsp;</span> '
                val_html = swatch + val_html
        rows_html.append(
            f'<tr><td style="color:{muted_col};padding:3px 10px 3px 0;font-weight:bold;">{html.escape(k)}</td>'
            f'<td style="color:{text_col};padding:3px 0;">{val_html}</td></tr>'
        )

    body_lines = []
    for ln in body_raw.splitlines():
        st = ln.strip()
        if st.startswith("## "):
            body_lines.append(f'<h3 style="color:{accent_col};margin:12px 0 4px 0;">{html.escape(st[3:])}</h3>')
        elif st.startswith(("+ ", "- ", "* ")):
            body_lines.append(f'<div style="margin-left:10px;">• {html.escape(st[2:])}</div>')
        elif st:
            body_lines.append(f'<div style="margin:2px 0;">{html.escape(st)}</div>')

    tags_val = meta.get("tags", "")
    tags_html = f'<div style="color:{muted_col};font-size:10px;margin-top:4px;">Tags: {html.escape(tags_val)}</div>' if tags_val else ""
    sub_html = f'<div style="color:{muted_col};font-style:italic;">{html.escape(subtitle)}</div>' if subtitle else ""

    return (
        f'<div style="background:{bg_panel};color:{text_col};padding:8px;">'
        f'<table style="width:100%;border-collapse:collapse;"><tr>'
        f'{f"<td style=\"vertical-align:top;width:120px;\">{img_html}</td>" if img_html else ""}'
        f'<td style="vertical-align:top;">'
        f'<h2 style="color:{accent_col};margin:0;">{html.escape(name)}</h2>'
        f'{sub_html}{tags_html}'
        f'<table style="margin-top:8px;border-collapse:collapse;background:{bg_bar};padding:6px;border:1px solid {border_col};">'
        f'{"".join(rows_html)}'
        f'</table></td></tr></table>'
        f'{"".join(body_lines)}'
        f'</div>'
    )


def extract_lookup_terms(root_folder):
    """Extract character/term/date/tag entries from project notes (and Personal sibling vault) for offline cross-reference."""
    terms = {}
    notes_dir = os.path.join(root_folder, ".notes")
    scan_roots = [(notes_dir, None)] if os.path.isdir(notes_dir) else []
    for vname, vpath in discover_sibling_vault_dirs(root_folder).items():
        if vname in ("Characters", "Assorted notes"):
            scan_roots.append((vpath, vname))
    tag_re = re.compile(r"(?<!\w)([#@][A-Za-z][A-Za-z0-9_\-]{1,})")
    date_re = re.compile(r"\b(\d{4}-\d{2}-\d{2}|\b(?:1[3-9]\d{2}|20\d{2})\b)")
    for sdir, fixed_src in scan_roots:
        for dp, dns, fns in os.walk(sdir):
            dns[:] = sorted([d for d in dns if not d.startswith(".")])
            for fn in sorted(fns):
                if not fn.lower().endswith(".md") or fn.startswith("."):
                    continue
                stem = os.path.splitext(fn)[0]
                src = fixed_src or stem.capitalize()
                if fixed_src:
                    terms.setdefault(stem, fixed_src)
                fp = os.path.join(dp, fn)
                try:
                    with open(fp, "r", encoding="utf-8", errors="replace") as f:
                        text = f.read()
                except Exception:
                    continue
                for line in text.splitlines():
                    s = line.strip()
                    if not s or s == "---":
                        continue
                    if s.startswith(("#", "-", "*")):
                        cleaned = s.lstrip("#-* ").strip()
                        head = re.split(r"[:\-—–(]", cleaned, maxsplit=1)[0].strip()
                        if 2 <= len(head) <= 40:
                            terms.setdefault(head, src)
                    elif ":" in s:
                        head = s.split(":", 1)[0].strip()
                        if 2 <= len(head) <= 40 and len(head.split()) <= 4:
                            terms.setdefault(head, src)
                    for m in tag_re.finditer(s):
                        terms.setdefault(m.group(1), f"{src} Tag")
                    for m in date_re.finditer(s):
                        terms.setdefault(m.group(1), "Date")
    for src_item in load_source_library(root_folder):
        au = str(src_item.get("author", "")).strip()
        if au:
            terms.setdefault(au, "Source")
        ti = str(src_item.get("title", "")).strip()
        if 2 <= len(ti) <= 45:
            terms.setdefault(ti, "Source")
        for q in src_item.get("quotes", []):
            for tag in q.get("tags", []):
                if tag.strip():
                    terms.setdefault(tag.strip(), "Quote Tag")
    return dict(sorted(terms.items(), key=lambda kv: kv[0].lower()))


def load_source_library(root_folder):
    lib_p = os.path.join(root_folder, ".notes", "source_library.json")
    if os.path.exists(lib_p):
        try:
            data = load_json_file(lib_p, expect=list)
            if isinstance(data, list):
                return data
        except Exception:
            pass
    return []


def save_source_library(root_folder, sources):
    notes_dir = os.path.join(root_folder, ".notes")
    lib_p = os.path.join(notes_dir, "source_library.json")
    atomic_write_json(lib_p, sources, indent=2)


class MarkerNavigatorDialog(QDialog):
    def __init__(self, parent, root_folder, on_jump_callback=None):
        super().__init__(parent)
        self.setWindowTitle("Draft Markers & Comment Navigator")
        self.resize(700, 440)
        self.root_folder = root_folder
        self.on_jump_callback = on_jump_callback
        self._rows = []

        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel("Filter:"))
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("Filter [[TODO]], [[CHECK]], notes...")
        self.filter_edit.textChanged.connect(self._render)
        top.addWidget(self.filter_edit, 1)
        lay.addLayout(top)

        self.tbl = QTableWidget()
        self.tbl.setColumnCount(3)
        self.tbl.setHorizontalHeaderLabels(["File", "Line", "Marker"])
        self.tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.tbl.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.tbl.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl.setSelectionBehavior(QTableWidget.SelectRows)
        self.tbl.setSelectionMode(QTableWidget.SingleSelection)
        self.tbl.cellDoubleClicked.connect(self._on_jump)
        lay.addWidget(self.tbl, 1)

        self.status_lbl = QLabel()
        lay.addWidget(self.status_lbl)
        self._scan()

    def _scan(self):
        self._rows = []
        for dp, dns, fns in os.walk(self.root_folder):
            dns[:] = sorted([d for d in dns if not d.startswith(".")])
            for fn in sorted(fns):
                if fn.lower().endswith(".md") and not fn.startswith("."):
                    fp = os.path.join(dp, fn)
                    rel = os.path.relpath(fp, self.root_folder)
                    try:
                        with open(fp, "r", encoding="utf-8", errors="replace") as f:
                            txt = f.read()
                    except Exception:
                        continue
                    for ln, _col, full_m, _inner in extract_inline_markers(txt):
                        self._rows.append((rel, ln, full_m))
        self._render("")

    def _render(self, needle):
        low = needle.strip().lower()
        filtered = [r for r in self._rows if not low or low in r[0].lower() or low in r[2].lower()]
        self.tbl.setRowCount(len(filtered))
        for idx, (rel, ln, marker) in enumerate(filtered):
            f_it = QTableWidgetItem(rel)
            f_it.setData(Qt.UserRole, (rel, ln))
            l_it = QTableWidgetItem(str(ln))
            l_it.setTextAlignment(Qt.AlignCenter)
            self.tbl.setItem(idx, 0, f_it)
            self.tbl.setItem(idx, 1, l_it)
            self.tbl.setItem(idx, 2, QTableWidgetItem(marker))
        self.status_lbl.setText(f"{len(filtered)} marker(s) shown (double-click to jump; auto-stripped on export).")

    def _on_jump(self, row, _col):
        it = self.tbl.item(row, 0)
        if it and self.on_jump_callback:
            rel, ln = it.data(Qt.UserRole)
            cb = self.on_jump_callback
            self.accept()
            QTimer.singleShot(0, lambda r=rel, l=ln: cb(r, l))


class SourceLibraryDialog(QDialog):
    def __init__(self, parent, root_folder, on_insert_callback=None):
        super().__init__(parent)
        self.setWindowTitle("Lecture Notes & Research Source Library")
        self.resize(920, 620)
        self.root_folder = root_folder
        self.on_insert_callback = on_insert_callback
        self.sources = load_source_library(root_folder)
        self._cur_idx = -1

        main_lay = QVBoxLayout(self)
        split = QSplitter(Qt.Horizontal)

        # Left pane: filter + source cards
        left = QWidget()
        l_lay = QVBoxLayout(left)
        l_lay.setContentsMargins(0, 0, 0, 0)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Filter by course, author, title, #tag...")
        self.search_edit.textChanged.connect(self._refresh_list)
        l_lay.addWidget(self.search_edit)
        self.src_list = QListWidget()
        self.src_list.currentItemChanged.connect(self._on_select_source)
        l_lay.addWidget(self.src_list, 1)
        l_btns = QHBoxLayout()
        add_btn = QPushButton("+ New Source")
        add_btn.clicked.connect(self._new_source)
        del_btn = QPushButton("Delete")
        del_btn.clicked.connect(self._delete_source)
        bib_btn = QPushButton("Import BibTeX...")
        bib_btn.setToolTip("Import citations from a .bib file into the Source Library")
        bib_btn.clicked.connect(self._import_bibtex)
        l_btns.addWidget(add_btn)
        l_btns.addWidget(del_btn)
        l_btns.addWidget(bib_btn)
        l_lay.addLayout(l_btns)
        split.addWidget(left)

        # Right pane: metadata + lecture notes + tagged quotes + APA preview
        right = QWidget()
        r_lay = QVBoxLayout(right)
        r_lay.setContentsMargins(4, 0, 0, 0)
        form = QFormLayout()
        self.course_ed = QLineEdit()
        self.course_ed.setPlaceholderText("e.g. 230.111")
        self.type_cb = QComboBox()
        self.type_cb.addItems(["Journal Article", "Book", "Edited Book Chapter", "Website / Report"])
        self.author_ed = QLineEdit()
        self.author_ed.setPlaceholderText("e.g. Smith, J.; Jones, K.")
        self.year_ed = QLineEdit()
        self.year_ed.setPlaceholderText("2024")
        self.title_ed = QLineEdit()
        self.container_ed = QLineEdit()
        self.container_ed.setPlaceholderText("Journal name or publisher")
        vip_row = QHBoxLayout()
        self.vol_ed = QLineEdit()
        self.vol_ed.setPlaceholderText("Vol")
        self.iss_ed = QLineEdit()
        self.iss_ed.setPlaceholderText("Issue")
        self.pages_ed = QLineEdit()
        self.pages_ed.setPlaceholderText("pp. 12-30")
        vip_row.addWidget(self.vol_ed)
        vip_row.addWidget(self.iss_ed)
        vip_row.addWidget(self.pages_ed)
        self.doi_ed = QLineEdit()
        self.doi_ed.setPlaceholderText("DOI or URL")
        form.addRow("Course / Paper:", self.course_ed)
        form.addRow("Source Type:", self.type_cb)
        form.addRow("Author(s):", self.author_ed)
        form.addRow("Year:", self.year_ed)
        form.addRow("Title:", self.title_ed)
        form.addRow("Journal / Publisher:", self.container_ed)
        form.addRow("Vol / Issue / Pages:", vip_row)
        form.addRow("DOI / URL:", self.doi_ed)
        r_lay.addLayout(form)

        r_lay.addWidget(QLabel("Lecture / Reading Notes:"))
        self.notes_ed = QTextEdit()
        self.notes_ed.setMaximumHeight(110)
        r_lay.addWidget(self.notes_ed)

        q_hdr = QHBoxLayout()
        q_hdr.addWidget(QLabel("Tagged Quotes:"))
        q_hdr.addStretch(1)
        add_q_btn = QPushButton("+ Add Quote")
        add_q_btn.clicked.connect(self._add_quote)
        rm_q_btn = QPushButton("Remove Quote")
        rm_q_btn.clicked.connect(self._remove_quote)
        q_hdr.addWidget(add_q_btn)
        q_hdr.addWidget(rm_q_btn)
        r_lay.addLayout(q_hdr)
        self.quotes_list = QListWidget()
        self.quotes_list.setMaximumHeight(115)
        r_lay.addWidget(self.quotes_list)

        self.apa_preview = QLabel("")
        self.apa_preview.setWordWrap(True)
        r_lay.addWidget(self.apa_preview)

        act_row = QHBoxLayout()
        save_btn = QPushButton("Save Source")
        save_btn.clicked.connect(self._save_current_fields)
        ins_q_btn = QPushButton("Insert Quote + Cite")
        ins_q_btn.clicked.connect(self._insert_quote_and_cite)
        ins_c_btn = QPushButton("Insert In-Text Cite")
        ins_c_btn.clicked.connect(self._insert_intext_cite)
        ins_r_btn = QPushButton("Add Ref to Essay")
        ins_r_btn.clicked.connect(self._insert_ref_only)
        act_row.addWidget(save_btn)
        act_row.addStretch(1)
        act_row.addWidget(ins_q_btn)
        act_row.addWidget(ins_c_btn)
        act_row.addWidget(ins_r_btn)
        r_lay.addLayout(act_row)

        for w in (self.author_ed, self.year_ed, self.title_ed, self.container_ed, self.vol_ed, self.iss_ed, self.pages_ed, self.doi_ed):
            w.textChanged.connect(self._update_apa_preview)
        self.type_cb.currentIndexChanged.connect(self._update_apa_preview)

        split.addWidget(right)
        split.setSizes([250, 650])
        main_lay.addWidget(split, 1)

        self._refresh_list("")
        self._update_apa_preview()

    def _import_bibtex(self):
        fp, _ = QFileDialog.getOpenFileName(self, "Import BibTeX File", self.root_folder, "BibTeX Files (*.bib *.txt);;All Files (*)")
        if not fp:
            return
        try:
            with open(fp, "r", encoding="utf-8", errors="replace") as f:
                raw = f.read()
        except Exception as err:
            QMessageBox.warning(self, "Import Failed", str(err))
            return
        imported = parse_bibtex_entries(raw)
        if not imported:
            QMessageBox.information(self, "Import BibTeX", "No valid BibTeX entries found in that file.")
            return
        existing = {(s.get("title", "").strip().lower(), s.get("year", "").strip()) for s in self.sources}
        added = 0
        for rec in imported:
            key = (rec.get("title", "").strip().lower(), rec.get("year", "").strip())
            if key not in existing:
                self.sources.append(rec)
                existing.add(key)
                added += 1
        save_source_library(self.root_folder, self.sources)
        self._refresh_list(self.search_edit.text())
        QMessageBox.information(self, "BibTeX Imported", f"Imported {added} new source(s) ({len(imported) - added} duplicate(s) skipped).")

    def _current_apa_ref(self):
        return format_apa7_reference(
            self.type_cb.currentText(),
            self.author_ed.text(),
            self.year_ed.text(),
            self.title_ed.text(),
            self.container_ed.text(),
            self.vol_ed.text(),
            self.iss_ed.text(),
            self.pages_ed.text(),
            self.doi_ed.text(),
        )

    def _update_apa_preview(self):
        ref = self._current_apa_ref()
        self.apa_preview.setText(f"APA 7th Preview: {ref}" if ref else "")

    def _refresh_list(self, needle=""):
        low = needle.strip().lower()
        self.src_list.blockSignals(True)
        self.src_list.clear()
        sel_row = -1
        for i, src in enumerate(self.sources):
            blob = " ".join([
                str(src.get("course", "")), str(src.get("author", "")),
                str(src.get("title", "")), str(src.get("notes", "")),
                " ".join(" ".join(q.get("tags", [])) for q in src.get("quotes", [])),
            ]).lower()
            if not low or low in blob:
                label = f"{src.get('author') or 'Untitled'} ({src.get('year') or 'n.d.'}) — {src.get('title') or 'New Source'}"
                it = QListWidgetItem(label)
                it.setData(Qt.UserRole, i)
                self.src_list.addItem(it)
                if i == self._cur_idx:
                    sel_row = self.src_list.count() - 1
        self.src_list.blockSignals(False)
        if sel_row != -1:
            self.src_list.setCurrentRow(sel_row)
        elif self.src_list.count() > 0 and self._cur_idx == -1:
            self.src_list.setCurrentRow(0)

    def _on_select_source(self, cur, _prev):
        if not cur:
            return
        idx = cur.data(Qt.UserRole)
        if idx is None or idx < 0 or idx >= len(self.sources):
            return
        self._cur_idx = idx
        src = self.sources[idx]
        self.course_ed.setText(src.get("course", ""))
        ti = self.type_cb.findText(src.get("type", "Journal Article"))
        if ti != -1:
            self.type_cb.setCurrentIndex(ti)
        self.author_ed.setText(src.get("author", ""))
        self.year_ed.setText(src.get("year", ""))
        self.title_ed.setText(src.get("title", ""))
        self.container_ed.setText(src.get("container", ""))
        self.vol_ed.setText(src.get("volume", ""))
        self.iss_ed.setText(src.get("issue", ""))
        self.pages_ed.setText(src.get("pages", ""))
        self.doi_ed.setText(src.get("doi_or_url", ""))
        self.notes_ed.setPlainText(src.get("notes", ""))
        self._refresh_quotes()
        self._update_apa_preview()

    def _refresh_quotes(self):
        self.quotes_list.clear()
        if self._cur_idx < 0 or self._cur_idx >= len(self.sources):
            return
        for qi, q in enumerate(self.sources[self._cur_idx].get("quotes", [])):
            pg = f" (p. {q['page']})" if q.get("page") else ""
            tg = f"  [{' '.join(q.get('tags', []))}]" if q.get("tags") else ""
            it = QListWidgetItem(f"\"{q.get('text', '')}\"{pg}{tg}")
            it.setData(Qt.UserRole, qi)
            self.quotes_list.addItem(it)

    def _new_source(self):
        self.sources.append({
            "course": "", "type": "Journal Article", "author": "", "year": "",
            "title": "New Source", "container": "", "volume": "", "issue": "",
            "pages": "", "doi_or_url": "", "notes": "", "quotes": [],
        })
        self._cur_idx = len(self.sources) - 1
        save_source_library(self.root_folder, self.sources)
        self._refresh_list(self.search_edit.text())
        self._on_select_source(self.src_list.currentItem(), None)

    def _delete_source(self):
        if self._cur_idx < 0 or self._cur_idx >= len(self.sources):
            return
        del self.sources[self._cur_idx]
        self._cur_idx = -1
        save_source_library(self.root_folder, self.sources)
        self._refresh_list(self.search_edit.text())

    def _save_current_fields(self):
        if self._cur_idx < 0 or self._cur_idx >= len(self.sources):
            self._new_source()
        src = self.sources[self._cur_idx]
        src.update({
            "course": self.course_ed.text().strip(),
            "type": self.type_cb.currentText(),
            "author": self.author_ed.text().strip(),
            "year": self.year_ed.text().strip(),
            "title": self.title_ed.text().strip(),
            "container": self.container_ed.text().strip(),
            "volume": self.vol_ed.text().strip(),
            "issue": self.iss_ed.text().strip(),
            "pages": self.pages_ed.text().strip(),
            "doi_or_url": self.doi_ed.text().strip(),
            "notes": self.notes_ed.toPlainText(),
        })
        save_source_library(self.root_folder, self.sources)
        self._refresh_list(self.search_edit.text())

    def _add_quote(self):
        if self._cur_idx < 0 or self._cur_idx >= len(self.sources):
            self._save_current_fields()
        qt, ok1 = QInputDialog.getMultiLineText(self, "Add Quote", "Quote text:")
        if not ok1 or not qt.strip():
            return
        pg, ok2 = QInputDialog.getText(self, "Page Number", "Page (optional):")
        if not ok2:
            return
        tg_str, ok3 = QInputDialog.getText(self, "Tags", "Tags (space-separated, e.g. #theme #essay1):")
        if not ok3:
            return
        tags = [t if t.startswith("#") else f"#{t}" for t in tg_str.split() if t.strip()]
        self.sources[self._cur_idx].setdefault("quotes", []).append({
            "text": qt.strip(), "page": pg.strip(), "tags": tags,
        })
        save_source_library(self.root_folder, self.sources)
        self._refresh_quotes()

    def _remove_quote(self):
        if self._cur_idx < 0 or self._cur_idx >= len(self.sources):
            return
        cur = self.quotes_list.currentItem()
        if not cur:
            return
        qi = cur.data(Qt.UserRole)
        quotes = self.sources[self._cur_idx].get("quotes", [])
        if 0 <= qi < len(quotes):
            del quotes[qi]
            save_source_library(self.root_folder, self.sources)
            self._refresh_quotes()

    def _insert_quote_and_cite(self):
        if self._cur_idx < 0 or self._cur_idx >= len(self.sources):
            return
        cur = self.quotes_list.currentItem()
        if not cur:
            QMessageBox.information(self, "Quote", "Select a quote first.")
            return
        q = self.sources[self._cur_idx]["quotes"][cur.data(Qt.UserRole)]
        cite = format_apa7_intext(self.author_ed.text(), self.year_ed.text(), q.get("page", ""))
        snippet = f"\"{q['text']}\" {cite}"
        if self.on_insert_callback:
            self.on_insert_callback(snippet, self._current_apa_ref())
            self.accept()

    def _insert_intext_cite(self):
        pg, _ = QInputDialog.getText(self, "Page", "Page number (optional):")
        cite = format_apa7_intext(self.author_ed.text(), self.year_ed.text(), pg)
        if self.on_insert_callback:
            self.on_insert_callback(cite, self._current_apa_ref())
            self.accept()

    def _insert_ref_only(self):
        ref = self._current_apa_ref()
        if self.on_insert_callback and ref:
            self.on_insert_callback("", ref)
            self.accept()


class ProseCheckDialog(QDialog):
    def __init__(self, parent, chapter_title, text, academic_mode=False, on_jump_line=None, on_send_antigravity=None):
        super().__init__(parent)
        self.setWindowTitle(f"Prose, Tense & Craft Check — {chapter_title}")
        self.resize(760, 520)
        self.on_jump_line = on_jump_line
        self.on_send_antigravity = on_send_antigravity
        self.report = analyze_prose(text, academic_mode=academic_mode)
        st = self.report["stats"]

        lay = QVBoxLayout(self)
        rep_str = ", ".join(f"{w} ({c})" for w, c in st["top_repeated"][:5]) if st["top_repeated"] else "None"
        summary = (
            f"Tense: {st['dominant_tense']}   •   "
            f"Avg Sentence: {st['avg_sentence_len']}w   •   "
            f"Long (>35w): {st['long_sentence_count']}   •   "
            f"Dialogue: {st['dialogue_pct']}%\n"
            f"Top repeated words: {rep_str}"
        )
        sum_lbl = QLabel(summary)
        sum_lbl.setWordWrap(True)
        lay.addWidget(sum_lbl)

        self.tabs = QTabWidget()
        self._tab_tables = {}
        for key, label in [
            ("grammar_issues", "Grammar & Tone"),
            ("tense_issues", "Tense & POV"),
            ("craft_issues", "Prose & Craft"),
        ]:
            rows = self.report[key]
            tbl = QTableWidget()
            tbl.setColumnCount(2)
            tbl.setHorizontalHeaderLabels(["Line", "Issue (double-click to jump)"])
            tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
            tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
            tbl.setEditTriggers(QTableWidget.NoEditTriggers)
            tbl.setSelectionBehavior(QTableWidget.SelectRows)
            tbl.setSelectionMode(QTableWidget.SingleSelection)
            tbl.setRowCount(len(rows))
            for r, (ln, msg) in enumerate(rows):
                l_it = QTableWidgetItem(str(ln))
                l_it.setTextAlignment(Qt.AlignCenter)
                l_it.setData(Qt.UserRole, ln)
                tbl.setItem(r, 0, l_it)
                tbl.setItem(r, 1, QTableWidgetItem(msg))
            tbl.cellDoubleClicked.connect(lambda row, _col, t=tbl: self._jump(t, row))
            self._tab_tables[key] = tbl
            self.tabs.addTab(tbl, f"{label} ({len(rows)})")
        if not IS_PUBLIC and not academic_mode:
            cl_widget = QWidget()
            cl_lay = QVBoxLayout(cl_widget)
            cl_lay.setSpacing(6)
            cl_lay.addWidget(QLabel("<b>10-Minute End-of-Chapter Checklist (Arc 1 Craft Guide)</b>"))
            from edition import load_personal_overlay
            _extra_cl = load_personal_overlay().get("craft_checklist") or (
                "Setting, timeline, and worldbuilding continuity verified against project notes.",
            )
            for item_txt in (
                "Dialogue punctuation: commas inside quotes & lowercase speech tags ('...,' he said.)",
                "Action beats separated with periods & capitalized next sentence.",
                "Stray spaces before punctuation removed (e.g. 'rigging ,' -> 'rigging,').",
                "Doubled words removed (e.g. 'the the') and lowercase sentence starts fixed.",
                "Grounded sensory details (sight, sound, smell, heat/sea air) in opening & key beats.",
                *_extra_cl,
            ):
                cl_lay.addWidget(QCheckBox(item_txt))
            cl_lay.addStretch(1)
            self.tabs.addTab(cl_widget, "Craft Checklist")
        lay.addWidget(self.tabs, 1)

        btn_row = QHBoxLayout()
        if on_send_antigravity is not None:
            agy_btn = QPushButton("AI Deep Review...")
            agy_btn.clicked.connect(self._send_to_agy)
            btn_row.addWidget(agy_btn)
        btn_row.addStretch(1)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(close_btn)
        lay.addLayout(btn_row)

    def _jump(self, tbl, row):
        it = tbl.item(row, 0)
        if it and self.on_jump_line:
            ln = int(it.data(Qt.UserRole))
            cb = self.on_jump_line
            self.accept()
            QTimer.singleShot(0, lambda l=ln: cb(l))

    def _send_to_agy(self):
        self.accept()
        if self.on_send_antigravity:
            self.on_send_antigravity()


class ContinuityLookupDialog(QDialog):
    def __init__(self, parent, root_folder, on_jump_callback=None):
        super().__init__(parent)
        self.setWindowTitle("Continuity & Research Lookup")
        self.resize(760, 500)
        self.root_folder = root_folder
        self.on_jump_callback = on_jump_callback
        self._terms = extract_lookup_terms(root_folder)

        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel("Lookup term:"))
        self.query_edit = QLineEdit()
        self.query_edit.setPlaceholderText("Character name, date, #tag, or phrase...")
        self.query_edit.textChanged.connect(self._filter_terms)
        self.query_edit.returnPressed.connect(self.run_lookup)
        top.addWidget(self.query_edit, 1)
        go_btn = QPushButton("Find References")
        go_btn.clicked.connect(self.run_lookup)
        top.addWidget(go_btn)
        layout.addLayout(top)

        split = QSplitter(Qt.Horizontal)
        self.terms_list = QListWidget()
        self.terms_list.currentItemChanged.connect(self._on_term_picked)
        split.addWidget(self.terms_list)

        self.results_tbl = QTableWidget()
        self.results_tbl.setColumnCount(3)
        self.results_tbl.setHorizontalHeaderLabels(["File", "Line", "Context"])
        self.results_tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.results_tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.results_tbl.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.results_tbl.setEditTriggers(QTableWidget.NoEditTriggers)
        self.results_tbl.setSelectionBehavior(QTableWidget.SelectRows)
        self.results_tbl.setSelectionMode(QTableWidget.SingleSelection)
        self.results_tbl.cellDoubleClicked.connect(self._on_result_activated)
        split.addWidget(self.results_tbl)
        split.setSizes([220, 520])
        layout.addWidget(split, 1)

        self.status_lbl = QLabel("Pick a term from your notes or type one above.")
        layout.addWidget(self.status_lbl)
        self._filter_terms("")

    def _filter_terms(self, needle):
        low = needle.strip().lower()
        self.terms_list.clear()
        for term, src in self._terms.items():
            if not low or low in term.lower() or low in src.lower():
                it = QListWidgetItem(f"{term}  [{src}]")
                it.setData(Qt.UserRole, term)
                self.terms_list.addItem(it)

    def _on_term_picked(self, cur, _prev):
        if cur:
            term = cur.data(Qt.UserRole)
            self.query_edit.blockSignals(True)
            self.query_edit.setText(term)
            self.query_edit.blockSignals(False)
            self.run_lookup()

    def _iter_md_files(self):
        for dp, dns, fns in os.walk(self.root_folder):
            dns[:] = sorted([d for d in dns if not d.startswith(".")])
            for fn in sorted(fns):
                if fn.lower().endswith(".md") and not fn.startswith("."):
                    fp = os.path.join(dp, fn)
                    yield fp, os.path.relpath(fp, self.root_folder), os.path.relpath(fp, self.root_folder)
        for vname, vpath in discover_sibling_vault_dirs(self.root_folder).items():
            if vname in ("Characters", "Assorted notes"):
                for dp, dns, fns in os.walk(vpath):
                    dns[:] = sorted([d for d in dns if not d.startswith(".")])
                    for fn in sorted(fns):
                        if fn.lower().endswith(".md") and not fn.startswith("."):
                            fp = os.path.join(dp, fn)
                            label = f"{vname}/{os.path.relpath(fp, vpath)}"
                            yield fp, label, f"ABS:{fp}"

    def run_lookup(self):
        term = self.query_edit.text().strip()
        if not term:
            self.results_tbl.setRowCount(0)
            self.status_lbl.setText("Enter a term to cross-reference.")
            return
        pat = re.compile(re.escape(term), re.IGNORECASE)
        rows = []
        for fp, label, target_ref in self._iter_md_files():
            try:
                with open(fp, "r", encoding="utf-8", errors="replace") as f:
                    text = f.read()
            except Exception:
                continue
            for idx, line in enumerate(text.splitlines(), 1):
                if pat.search(line):
                    rows.append((label, target_ref, idx, line.strip()[:140]))
                    if len(rows) >= 200:
                        break
            if len(rows) >= 200:
                break
        self.results_tbl.setRowCount(len(rows))
        for r, (label, target_ref, ln, snippet) in enumerate(rows):
            f_it = QTableWidgetItem(label)
            f_it.setData(Qt.UserRole, (target_ref, ln))
            l_it = QTableWidgetItem(str(ln))
            l_it.setTextAlignment(Qt.AlignCenter)
            self.results_tbl.setItem(r, 0, f_it)
            self.results_tbl.setItem(r, 1, l_it)
            self.results_tbl.setItem(r, 2, QTableWidgetItem(snippet))
        self.status_lbl.setText(f"{len(rows)} match(es) for '{term}' across project Markdown files (double-click to jump).")

    def _on_result_activated(self, row, _col):
        it = self.results_tbl.item(row, 0)
        if not it:
            return
        rel, ln = it.data(Qt.UserRole)
        if self.on_jump_callback:
            cb = self.on_jump_callback
            self.accept()
            QTimer.singleShot(0, lambda r=rel, l=ln: cb(r, l))


class SpellCheckDialog(QDialog):
    """Interactive pop-out spellcheck walkthrough that steps through each misspelled word."""

    def __init__(self, parent, editor, highlighter=None):
        super().__init__(parent)
        self.setWindowTitle("Spellcheck Walkthrough (NZ English)")
        self.resize(540, 400)
        self.editor = editor
        self.highlighter = highlighter
        self._ignored_words = set()
        self._scan_pos = (0, 0)
        self._current_hit = None
        self._replaced_count = 0

        lay = QVBoxLayout(self)
        self.progress_lbl = QLabel("")
        f_hdr = QFont("Sans", 10)
        f_hdr.setBold(True)
        self.progress_lbl.setFont(f_hdr)
        lay.addWidget(self.progress_lbl)

        self.context_view = QTextEdit()
        self.context_view.setReadOnly(True)
        self.context_view.setMaximumHeight(78)
        self.context_view.setFont(QFont("Georgia", 11))
        lay.addWidget(self.context_view)

        repl_row = QHBoxLayout()
        repl_row.addWidget(QLabel("Replace with:"))
        self.repl_edit = QLineEdit()
        self.repl_edit.returnPressed.connect(self.replace_current)
        repl_row.addWidget(self.repl_edit, 1)
        lay.addLayout(repl_row)

        mid_row = QHBoxLayout()
        sug_col = QVBoxLayout()
        sug_col.addWidget(QLabel("Suggestions (double-click to replace):"))
        self.sug_list = QListWidget()
        self.sug_list.currentTextChanged.connect(self._on_suggestion_selected)
        self.sug_list.itemDoubleClicked.connect(self._on_suggestion_double_clicked)
        sug_col.addWidget(self.sug_list, 1)
        mid_row.addLayout(sug_col, 1)

        btn_col = QVBoxLayout()
        btn_col.addSpacing(20)
        self.btn_replace = QPushButton("Replace")
        self.btn_replace.clicked.connect(self.replace_current)
        self.btn_replace_all = QPushButton("Replace All")
        self.btn_replace_all.clicked.connect(self.replace_all_current)
        self.btn_ignore = QPushButton("Ignore Once")
        self.btn_ignore.clicked.connect(self.ignore_once)
        self.btn_ignore_all = QPushButton("Ignore All")
        self.btn_ignore_all.clicked.connect(self.ignore_all)
        self.btn_add_dict = QPushButton("Add to Dictionary")
        self.btn_add_dict.clicked.connect(self.add_current_to_dict)
        self.btn_close = QPushButton("Close")
        self.btn_close.clicked.connect(self.accept)
        for b in (
            self.btn_replace, self.btn_replace_all, self.btn_ignore,
            self.btn_ignore_all, self.btn_add_dict
        ):
            b.setMinimumWidth(135)
            btn_col.addWidget(b)
        btn_col.addStretch(1)
        btn_col.addWidget(self.btn_close)
        mid_row.addLayout(btn_col)
        lay.addLayout(mid_row, 1)

        self._advance_to_next()

    def _on_suggestion_selected(self, text):
        if text:
            self.repl_edit.setText(text)

    def _on_suggestion_double_clicked(self, item):
        if item:
            self.repl_edit.setText(item.text())
            self.replace_current()

    def _set_controls_enabled(self, enabled):
        for w in (
            self.repl_edit, self.sug_list, self.btn_replace,
            self.btn_replace_all, self.btn_ignore, self.btn_ignore_all, self.btn_add_dict
        ):
            w.setEnabled(enabled)

    def _select_in_editor(self, blk_idx, col, length):
        blk = self.editor.document().findBlockByNumber(blk_idx)
        if not blk.isValid():
            return None
        cur = QTextCursor(blk)
        cur.setPosition(blk.position() + col)
        cur.setPosition(blk.position() + col + length, QTextCursor.KeepAnchor)
        self.editor.setTextCursor(cur)
        self.editor.ensureCursorVisible()
        return cur

    def _advance_to_next(self):
        hits = find_misspelled_words(self.editor.toPlainText(), ignore_words=self._ignored_words)
        remaining = [h for h in hits if (h[0], h[1]) >= self._scan_pos]
        if not remaining:
            self._current_hit = None
            self._set_controls_enabled(False)
            self.sug_list.clear()
            self.repl_edit.clear()
            if self._replaced_count:
                self.progress_lbl.setText(f"✓ Spellcheck complete! ({self._replaced_count} word(s) replaced)")
                self.context_view.setPlainText("No more misspelled words found in this document.")
            else:
                self.progress_lbl.setText("✓ No misspelled words found!")
                self.context_view.setPlainText("Everything in this document matches the NZ English & custom dictionary.")
            return

        self._set_controls_enabled(True)
        hit = remaining[0]
        self._current_hit = hit
        blk_idx, col, length, raw_word, line_text = hit
        _style, _align, inner, pre_len, _suf_len = parse_block(line_text)
        token = raw_word.strip("\x27\u2019").replace("\u2019", "\x27")
        cap_fix = check_word_capitalization(token, inner, col - pre_len)
        label = "Capitalisation" if (cap_fix and not is_unknown_word(token)) else "Misspelled word"
        self.progress_lbl.setText(f"{label} ({len(remaining)} remaining)  •  Line {blk_idx + 1}:  '{raw_word}'")

        before = html.escape(line_text[:col])
        target = html.escape(line_text[col:col + length])
        after = html.escape(line_text[col + length:])
        self.context_view.setHtml(
            f'<div style="line-height: 1.4;">{before}'
            f'<span style="background: rgba(243, 139, 168, 0.30); color: #f38ba8; font-weight: bold; padding: 0 2px; border-radius: 3px;">{target}</span>'
            f'{after}</div>'
        )
        self._select_in_editor(blk_idx, col, length)

        sugs = get_suggestions(raw_word, expected_cap=cap_fix)
        self.sug_list.blockSignals(True)
        self.sug_list.clear()
        for s in sugs:
            self.sug_list.addItem(s)
        if sugs:
            self.sug_list.setCurrentRow(0)
            self.repl_edit.setText(sugs[0])
        else:
            self.repl_edit.setText(raw_word)
        self.sug_list.blockSignals(False)

    def replace_current(self):
        if not self._current_hit:
            return
        repl = self.repl_edit.text().strip()
        if not repl:
            return
        blk_idx, col, length, _raw, _line = self._current_hit
        cur = self._select_in_editor(blk_idx, col, length)
        if cur is not None:
            cur.beginEditBlock()
            cur.insertText(repl)
            cur.endEditBlock()
            self._replaced_count += 1
        self._scan_pos = (blk_idx, col + len(repl))
        self._advance_to_next()

    def replace_all_current(self):
        if not self._current_hit:
            return
        repl = self.repl_edit.text().strip()
        if not repl:
            return
        target_raw = self._current_hit[3]
        target_low = target_raw.lower()
        exact_case = (target_low == repl.lower())
        hits = [
            h for h in find_misspelled_words(self.editor.toPlainText(), ignore_words=self._ignored_words)
            if (h[3] == target_raw if exact_case else h[3].lower() == target_low)
        ]
        if not hits:
            self._advance_to_next()
            return
        # Replace bottom-to-top so earlier block/column positions stay valid
        doc = self.editor.document()
        master_cur = QTextCursor(doc)
        master_cur.beginEditBlock()
        for blk_idx, col, length, raw_w, _line in reversed(hits):
            blk = doc.findBlockByNumber(blk_idx)
            if not blk.isValid():
                continue
            cur = QTextCursor(blk)
            cur.setPosition(blk.position() + col)
            cur.setPosition(blk.position() + col + length, QTextCursor.KeepAnchor)
            adj = repl.capitalize() if (raw_w and raw_w[0].isupper() and repl[0].islower()) else repl
            cur.insertText(adj)
            self._replaced_count += 1
        master_cur.endEditBlock()
        self._advance_to_next()

    def ignore_once(self):
        if not self._current_hit:
            return
        blk_idx, col, length, _raw, _line = self._current_hit
        self._scan_pos = (blk_idx, col + length)
        self._advance_to_next()

    def ignore_all(self):
        if not self._current_hit:
            return
        self._ignored_words.add(self._current_hit[3].lower())
        self._advance_to_next()

    def add_current_to_dict(self):
        if not self._current_hit:
            return
        add_custom_word(self._current_hit[3])
        self.highlighter.rehighlight() if self.highlighter else None
        self._advance_to_next()


def parse_bibtex_entries(raw):
    """Parse common BibTeX entries (@article, @book, @inproceedings, etc.) into Source Library dicts."""
    type_map = {
        "article": "Journal Article",
        "book": "Book",
        "inproceedings": "Conference Paper",
        "incollection": "Book Chapter",
        "phdthesis": "Thesis",
        "mastersthesis": "Thesis",
        "misc": "Web / Report",
    }
    entries = []
    for m in re.finditer(r"@(\w+)\s*\{[^,]+,(.*?)\n\s*\}", raw or "", re.DOTALL):
        entry_type = m.group(1).lower()
        if entry_type in ("comment", "preamble", "string"):
            continue
        body = m.group(2)
        fields = {}
        for fm in re.finditer(r"(\w+)\s*=\s*(?:\{((?:[^{}]|\{[^{}]*\})*)\}|\"([^\"]*)\"|(\w+))", body, re.DOTALL):
            k = fm.group(1).lower()
            val = fm.group(2) if fm.group(2) is not None else (fm.group(3) if fm.group(3) is not None else fm.group(4))
            val = re.sub(r"\s+", " ", (val or "").replace("{", "").replace("}", "")).strip()
            fields[k] = val
        if not fields.get("title") and not fields.get("author"):
            continue
        entries.append({
            "type": type_map.get(entry_type, "Journal Article"),
            "author": fields.get("author", "").replace(" and ", "; "),
            "year": fields.get("year", ""),
            "title": fields.get("title", ""),
            "container": fields.get("journal") or fields.get("booktitle") or fields.get("publisher", ""),
            "volume": fields.get("volume", ""),
            "issue": fields.get("number", ""),
            "pages": fields.get("pages", "").replace("--", "-"),
            "doi": fields.get("doi", ""),
            "course": "",
            "notes": "",
            "quotes": [],
        })
    return entries


def find_backlinks(root_folder, target_rel):
    """Return list of (rel_path, line_no, snippet) for all .md files linking [[stem]]."""
    if not root_folder or not target_rel or not os.path.isdir(root_folder):
        return []
    stem = os.path.splitext(os.path.basename(target_rel))[0].lower()
    if not stem:
        return []
    pat = re.compile(r"\[\[\s*" + re.escape(stem) + r"\s*\]\]", re.IGNORECASE)
    target_norm = target_rel.replace("\\", "/").lower()
    hits = []
    for dp, dns, fns in os.walk(root_folder):
        dns[:] = sorted([d for d in dns if not d.startswith(".")])
        for fn in sorted(fns):
            if not fn.lower().endswith(".md") or fn.startswith("."):
                continue
            fp = os.path.join(dp, fn)
            rel = os.path.relpath(fp, root_folder)
            if rel.replace("\\", "/").lower() == target_norm:
                continue
            try:
                with open(fp, "r", encoding="utf-8", errors="replace") as f:
                    for ln, line in enumerate(f, 1):
                        if pat.search(line):
                            hits.append((rel, ln, line.strip()[:140]))
            except Exception:
                continue
    return hits


_TAG_RE = re.compile(r"(?<![\w&/])#([A-Za-z][A-Za-z0-9_\-/]{1,36})")


def collect_project_tags(root_folder):
    """Scan project .md files for #tags (ignoring Markdown headings and hex colors)."""
    tag_map = {}
    if not root_folder or not os.path.isdir(root_folder):
        return tag_map
    for dp, dns, fns in os.walk(root_folder):
        dns[:] = sorted([d for d in dns if not d.startswith(".")])
        for fn in sorted(fns):
            if not fn.lower().endswith(".md") or fn.startswith("."):
                continue
            fp = os.path.join(dp, fn)
            rel = os.path.relpath(fp, root_folder)
            try:
                with open(fp, "r", encoding="utf-8", errors="replace") as f:
                    for ln, line in enumerate(f, 1):
                        if line.lstrip().startswith("#"):
                            continue
                        for m in _TAG_RE.finditer(line):
                            tag = f"#{m.group(1).lower()}"
                            tag_map.setdefault(tag, []).append((rel, ln, line.strip()[:140]))
            except Exception:
                continue
    return tag_map


class BacklinksTagsDialog(QDialog):
    """Clickable Backlinks (for the active document) and project-wide #Tag Browser."""

    def __init__(self, parent, root_folder, current_rel=None, on_jump_callback=None):
        super().__init__(parent)
        self.setWindowTitle("Backlinks & #Tags Browser")
        self.resize(740, 480)
        self.root_folder = root_folder
        self.current_rel = current_rel
        self.on_jump_callback = on_jump_callback
        self._tag_map = collect_project_tags(root_folder)

        lay = QVBoxLayout(self)
        tabs = QTabWidget()

        # Tab 1: Backlinks
        bl_tab = QWidget()
        bl_lay = QVBoxLayout(bl_tab)
        lbl = QLabel(f"Files linking to <b>{current_rel or '(no active file)'}</b> (double-click to jump):")
        bl_lay.addWidget(lbl)
        self.bl_tbl = QTableWidget(0, 3)
        self.bl_tbl.setHorizontalHeaderLabels(["File", "Line", "Snippet"])
        self.bl_tbl.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.bl_tbl.setEditTriggers(QTableWidget.NoEditTriggers)
        self.bl_tbl.setSelectionBehavior(QTableWidget.SelectRows)
        self.bl_tbl.cellDoubleClicked.connect(self._jump_backlink)
        self._bl_rows = find_backlinks(root_folder, current_rel) if current_rel else []
        self.bl_tbl.setRowCount(len(self._bl_rows))
        for r, (rel, ln, snip) in enumerate(self._bl_rows):
            self.bl_tbl.setItem(r, 0, QTableWidgetItem(rel))
            self.bl_tbl.setItem(r, 1, QTableWidgetItem(str(ln)))
            self.bl_tbl.setItem(r, 2, QTableWidgetItem(snip))
        bl_lay.addWidget(self.bl_tbl, 1)
        tabs.addTab(bl_tab, f"Backlinks ({len(self._bl_rows)})")

        # Tab 2: #Tags
        tg_tab = QWidget()
        tg_lay = QHBoxLayout(tg_tab)
        self.tag_list = QListWidget()
        self.tag_list.setMaximumWidth(210)
        for tag in sorted(self._tag_map):
            it = QListWidgetItem(f"{tag} ({len(self._tag_map[tag])})")
            it.setData(Qt.UserRole, tag)
            self.tag_list.addItem(it)
        self.tag_list.currentItemChanged.connect(self._on_tag_selected)
        self.tag_tbl = QTableWidget(0, 3)
        self.tag_tbl.setHorizontalHeaderLabels(["File", "Line", "Snippet"])
        self.tag_tbl.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.tag_tbl.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tag_tbl.setSelectionBehavior(QTableWidget.SelectRows)
        self.tag_tbl.cellDoubleClicked.connect(self._jump_tag_hit)
        self._cur_tag_rows = []
        tg_lay.addWidget(self.tag_list)
        tg_lay.addWidget(self.tag_tbl, 1)
        tabs.addTab(tg_tab, f"#Tags ({len(self._tag_map)})")
        if self.tag_list.count() > 0:
            self.tag_list.setCurrentRow(0)

        lay.addWidget(tabs, 1)
        close_b = QPushButton("Close")
        close_b.clicked.connect(self.accept)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(close_b)
        lay.addLayout(row)

    def _on_tag_selected(self, cur, _prev):
        self.tag_tbl.setRowCount(0)
        self._cur_tag_rows = []
        if not cur:
            return
        tag = cur.data(Qt.UserRole)
        rows = self._tag_map.get(tag, [])
        self._cur_tag_rows = rows
        self.tag_tbl.setRowCount(len(rows))
        for r, (rel, ln, snip) in enumerate(rows):
            self.tag_tbl.setItem(r, 0, QTableWidgetItem(rel))
            self.tag_tbl.setItem(r, 1, QTableWidgetItem(str(ln)))
            self.tag_tbl.setItem(r, 2, QTableWidgetItem(snip))

    def _jump_backlink(self, row, _col):
        if 0 <= row < len(self._bl_rows) and self.on_jump_callback:
            rel, ln, _snip = self._bl_rows[row]
            self.on_jump_callback(rel, ln)
            self.accept()

    def _jump_tag_hit(self, row, _col):
        if 0 <= row < len(self._cur_tag_rows) and self.on_jump_callback:
            rel, ln, _snip = self._cur_tag_rows[row]
            self.on_jump_callback(rel, ln)
            self.accept()


def _submissions_path(root_folder):
    return os.path.join(root_folder, ".notes", "submissions.json")


def load_submissions(root_folder):
    fp = _submissions_path(root_folder)
    if os.path.isfile(fp):
        try:
            raw = load_json_file(fp, expect=list)
            if isinstance(raw, list):
                return raw
        except Exception:
            pass
    return []


def save_submissions(root_folder, rows):
    atomic_write_json(_submissions_path(root_folder), rows, indent=2)


class SubmissionsDialog(QDialog):
    """Lightweight short-story / contest submission tracker."""

    def __init__(self, parent, root_folder, default_story=""):
        super().__init__(parent)
        self.setWindowTitle("Submissions Tracker")
        self.resize(700, 400)
        self.root_folder = root_folder
        self.default_story = default_story
        self.rows = load_submissions(root_folder)
        self._syncing = False

        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        add_b = QPushButton("+ Entry")
        add_b.clicked.connect(self.add_entry)
        rem_b = QPushButton("Remove")
        rem_b.clicked.connect(self.remove_entry)
        top.addWidget(QLabel("Track magazine, anthology & contest submissions:"))
        top.addStretch(1)
        top.addWidget(add_b)
        top.addWidget(rem_b)
        lay.addLayout(top)

        self.tbl = QTableWidget(0, 5)
        self.tbl.setHorizontalHeaderLabels(["Story", "Market / Contest", "Date Sent", "Status", "Notes"])
        self.tbl.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.tbl.cellChanged.connect(self._on_edited)
        lay.addWidget(self.tbl, 1)
        self._rebuild()

        close_b = QPushButton("Close")
        close_b.clicked.connect(self.accept)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(close_b)
        lay.addLayout(row)

    def _rebuild(self):
        self._syncing = True
        self.tbl.setRowCount(len(self.rows))
        cols = ("story", "market", "date_sent", "status", "notes")
        for r, rec in enumerate(self.rows):
            for c, key in enumerate(cols):
                self.tbl.setItem(r, c, QTableWidgetItem(str(rec.get(key, ""))))
        self._syncing = False

    def add_entry(self, _checked=False, story=None, market="", status="Submitted", notes=""):
        self.rows.append({
            "story": self.default_story if story is None else story,
            "market": market,
            "date_sent": datetime.date.today().isoformat(),
            "status": status,
            "notes": notes,
        })
        save_submissions(self.root_folder, self.rows)
        self._rebuild()

    def remove_entry(self):
        r = self.tbl.currentRow()
        if 0 <= r < len(self.rows):
            self.rows.pop(r)
            save_submissions(self.root_folder, self.rows)
            self._rebuild()

    def _on_edited(self, row, col):
        if self._syncing or not (0 <= row < len(self.rows)):
            return
        cols = ("story", "market", "date_sent", "status", "notes")
        if 0 <= col < len(cols):
            it = self.tbl.item(row, col)
            self.rows[row][cols[col]] = it.text() if it else ""
            save_submissions(self.root_folder, self.rows)


class SyllableBreakdownDialog(QDialog):
    """Per-line syllable breakdown table for Poetry / Lyric mode."""

    def __init__(self, parent, text, title="Syllable Breakdown"):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(560, 420)
        lay = QVBoxLayout(self)
        lines = (text or "").splitlines()
        tbl = QTableWidget(len(lines), 3)
        tbl.setHorizontalHeaderLabels(["Line", "Syllables", "Text"])
        tbl.setColumnWidth(0, 56)
        tbl.setColumnWidth(1, 80)
        tbl.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        tbl.setEditTriggers(QTableWidget.NoEditTriggers)
        total = 0
        for i, ln in enumerate(lines):
            sc = estimate_syllables(ln) if ln.strip() else 0
            total += sc
            tbl.setItem(i, 0, QTableWidgetItem(str(i + 1)))
            tbl.setItem(i, 1, QTableWidgetItem(str(sc) if sc else "—"))
            tbl.setItem(i, 2, QTableWidgetItem(ln))
        lay.addWidget(QLabel(f"Total estimated syllables: <b>{total}</b>"))
        lay.addWidget(tbl, 1)
        close_b = QPushButton("Close")
        close_b.clicked.connect(self.accept)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(close_b)
        lay.addLayout(row)


def search_project_text(root_folder, query, case_sensitive=False, include_world_vault=True, max_hits=300):
    """Search across all project .md files (and optionally .notes/world/) and return line snippet hits."""
    q = query or ""
    if not root_folder or not os.path.isdir(root_folder) or not q:
        return []
    needle = q if case_sensitive else q.lower()
    hits = []

    def _scan_dir(base_dir, source):
        for dp, dns, fns in os.walk(base_dir):
            dns[:] = sorted([d for d in dns if not d.startswith(".")])
            for fn in sorted(fns):
                if not fn.lower().endswith(".md") or fn.startswith(".") or fn == "worldbuilding_notes.md":
                    continue
                fp = os.path.join(dp, fn)
                rel_p = os.path.relpath(fp, base_dir)
                try:
                    with open(fp, "r", encoding="utf-8", errors="replace") as f:
                        for line_no, line in enumerate(f, 1):
                            hay = line if case_sensitive else line.lower()
                            pos = hay.find(needle)
                            if pos != -1:
                                raw_l = line.rstrip("\r\n")
                                start = max(0, pos - 35)
                                end = min(len(raw_l), pos + len(q) + 55)
                                snip = ("…" if start > 0 else "") + raw_l[start:end].strip() + ("…" if end < len(raw_l) else "")
                                hits.append({
                                    "source": source,
                                    "rel_path": rel_p,
                                    "line_no": line_no,
                                    "line_text": raw_l,
                                    "snippet": snip,
                                })
                                if len(hits) >= max_hits:
                                    return
                except OSError:
                    continue

    _scan_dir(root_folder, "project")
    if include_world_vault and len(hits) < max_hits:
        wv_dir = os.path.join(root_folder, ".notes", "world")
        if os.path.isdir(wv_dir):
            _scan_dir(wv_dir, "world")
    return hits


class ProjectSearchDialog(QDialog):
    """Fast full-text search browser across project files and nested Worldbuilding notes."""

    def __init__(self, parent, root_folder, on_jump_callback=None):
        super().__init__(parent)
        self.setWindowTitle("Search Across Project")
        self.resize(680, 440)
        self.root_folder = root_folder
        self._on_jump = on_jump_callback
        self._hits = []

        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.query_edit = QLineEdit()
        self.query_edit.setPlaceholderText("Search text across all chapters, pages & worldbuilding notes...")
        top.addWidget(self.query_edit, 1)
        self.case_chk = QCheckBox("Case sensitive")
        self.world_chk = QCheckBox("Include Worldbuilding")
        self.world_chk.setChecked(True)
        top.addWidget(self.case_chk)
        top.addWidget(self.world_chk)
        lay.addLayout(top)

        self.count_lbl = QLabel("Type to search...")
        lay.addWidget(self.count_lbl)

        self.results_list = QListWidget()
        self.results_list.itemDoubleClicked.connect(self._jump_to_item)
        self.results_list.itemClicked.connect(self._jump_to_item)
        lay.addWidget(self.results_list, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(close_btn)
        lay.addLayout(btn_row)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(180)
        self._timer.timeout.connect(self._run_search)
        self.query_edit.textChanged.connect(lambda _t: self._timer.start())
        self.case_chk.toggled.connect(lambda _c: self._run_search())
        self.world_chk.toggled.connect(lambda _c: self._run_search())

    def _run_search(self):
        q = self.query_edit.text()
        self.results_list.clear()
        self._hits = []
        if len(q.strip()) < 2:
            self.count_lbl.setText("Type at least 2 characters to search...")
            return
        hits = search_project_text(
            self.root_folder,
            q,
            case_sensitive=self.case_chk.isChecked(),
            include_world_vault=self.world_chk.isChecked(),
        )
        self._hits = hits
        self.count_lbl.setText(f"{len(hits)} match(es)" + (" (capped at 300)" if len(hits) >= 300 else ""))
        for h in hits:
            prefix = "[World] " if h["source"] == "world" else ""
            it = QListWidgetItem(f"{prefix}{h['rel_path']}:{h['line_no']}  —  {h['snippet']}")
            it.setData(Qt.UserRole, (h["source"], h["rel_path"], h["line_no"]))
            self.results_list.addItem(it)

    def _jump_to_item(self, item):
        data = item.data(Qt.UserRole) if item else None
        if data and self._on_jump:
            self._on_jump(data[0], data[1], data[2])
