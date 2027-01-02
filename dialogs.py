import json
import os
import sys

from PySide6.QtCore import QDate, QEvent, QSize, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QKeySequence, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDateEdit, QDialog, QFileDialog, QFontComboBox, QFormLayout,
    QFrame, QGridLayout, QGroupBox, QHBoxLayout, QInputDialog, QKeySequenceEdit,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox,
    QPushButton, QScrollArea, QSpinBox, QSplitter, QTabWidget, QVBoxLayout,
    QWidget,
)

from backup import resolve_project_backup_target
from edition import PROFILE
from exporter import (
    DEFAULT_EXPORT_PRESETS, PAGE_SIZES, compile_export_markdown,
    preview_print, print_document,
)
from formatting import (
    CITATION_STYLES, DEFAULT_TEXT_STYLES, STYLE_PRESETS, format_apa7_intext,
    format_apa7_reference, format_intext_citation, format_reference_entry,
)
from modes import (
    CORE_MODES, EXTRA_MODES, MODE_DESCRIPTIONS, MODE_ORDER, MODES,
    get_mode_cfg,
)
from themes import THEMES

DEFAULT_SHORTCUTS = {
    "open_folder": "Ctrl+O",
    "save_now": "Ctrl+S",
    "new_item": "Ctrl+N",
    "export": "Ctrl+E",
    "backup_now": "Ctrl+B",
    "edit_goals": "Ctrl+G",
    "toggle_sprint": "Ctrl+T",
    "detailed_stats": "Ctrl+Shift+W",
    "history": "Ctrl+H",
    "find_in_doc": "Ctrl+F",
    "find_replace": "Ctrl+Shift+F",
    "lookup": "Ctrl+Shift+K",
    "insert_lookup": "Ctrl+Shift+L",
    "story_timeline": "Ctrl+Shift+T",
    "markers": "Ctrl+Shift+M",
    "source_library": "Ctrl+Shift+R",
    "antigravity_review": "Ctrl+Shift+A",
    "spellcheck_walkthrough": "Shift+F7",
    "grammar_check": "F7",
    "toggle_left": "Ctrl+Shift+S",
    "toggle_notes": "Ctrl+Shift+N",
    "split_view": "Ctrl+\\",
    "focus_mode": "F11",
    "fullscreen": "Shift+F11",
    "refresh_app": "Ctrl+R",
    "preferences": "Ctrl+,",
    "command_palette": "Ctrl+P",
    "help": "F1",
}


SHORTCUT_LABELS = [
    ("command_palette", "Command Palette (Quick Switcher)"),
    ("open_folder", "Open Project Folder"),
    ("save_now", "Save Current Chapter / Assignment"),
    ("new_item", "New Chapter / Assignment"),
    ("export", "Export Studio"),
    ("backup_now", "Backup to Cloud Now (global override)"),
    ("edit_goals", "Edit Word Goals"),
    ("toggle_sprint", "Start / Stop Writing Sprint"),
    ("detailed_stats", "Detailed Progress Report"),
    ("history", "Writing History & Streak Heatmap"),
    ("find_in_doc", "Find & Replace in Current Document"),
    ("find_replace", "Find & Replace Across Book"),
    ("lookup", "Continuity & Research Lookup"),
    ("insert_lookup", "Insert [[LOOKUP: ...]] Marker"),
    ("story_timeline", "Story Timeline (Characters & Chapters)"),
    ("markers", "Draft Markers & Comment Navigator"),
    ("source_library", "Lecture Notes & Source Library"),
    ("antigravity_review", "AI Deep Review / Prompt Builder"),
    ("spellcheck_walkthrough", "Spellcheck Walkthrough"),
    ("grammar_check", "Check Grammar, Tense & Craft"),
    ("toggle_left", "Toggle Left Sidebar (Chapters)"),
    ("toggle_notes", "Toggle Right Notes Pane"),
    ("split_view", "Side-by-Side Reference View"),
    ("focus_mode", "Focus Mode"),
    ("fullscreen", "Fullscreen Window"),
    ("refresh_app", "Full App Refresh"),
    ("preferences", "Preferences (Unified Settings)"),
    ("help", "User Guide"),
]


class APAHelperDialog(QDialog):
    def __init__(self, parent, on_insert_callback=None):
        super().__init__(parent)
        self.setWindowTitle("Citation & Reference Helper")
        self.resize(540, 460)
        self.on_insert_callback = on_insert_callback

        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.style_cb = QComboBox()
        self.style_cb.addItems(list(CITATION_STYLES))
        form.addRow("Citation Style:", self.style_cb)
        self.type_cb = QComboBox()
        self.type_cb.addItems(["Journal Article", "Book", "Edited Book Chapter", "Website / Report"])
        self.author_ed = QLineEdit()
        self.author_ed.setPlaceholderText("e.g. Smith, J.; Jones, K.")
        self.year_ed = QLineEdit("2024")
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
        self.cite_page_ed = QLineEdit()
        self.cite_page_ed.setPlaceholderText("Optional page for in-text cite")
        form.addRow("Source Type:", self.type_cb)
        form.addRow("Author(s):", self.author_ed)
        form.addRow("Year:", self.year_ed)
        form.addRow("Title:", self.title_ed)
        form.addRow("Journal / Publisher:", self.container_ed)
        form.addRow("Vol / Issue / Pages:", vip_row)
        form.addRow("DOI / URL:", self.doi_ed)
        form.addRow("In-Text Page:", self.cite_page_ed)
        lay.addLayout(form)

        self.cite_preview = QLabel("")
        self.ref_preview = QLabel("")
        self.ref_preview.setWordWrap(True)
        lay.addWidget(self.cite_preview)
        lay.addWidget(self.ref_preview)

        row = QHBoxLayout()
        cite_btn = QPushButton("Insert In-Text Cite")
        cite_btn.clicked.connect(self._insert_cite)
        ref_btn = QPushButton("Add to References")
        ref_btn.clicked.connect(self._insert_ref)
        both_btn = QPushButton("Insert Both")
        both_btn.clicked.connect(self._insert_both)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.reject)
        row.addWidget(cite_btn)
        row.addWidget(ref_btn)
        row.addWidget(both_btn)
        row.addStretch(1)
        row.addWidget(close_btn)
        lay.addLayout(row)

        for w in (self.author_ed, self.year_ed, self.title_ed, self.container_ed, self.vol_ed, self.iss_ed, self.pages_ed, self.doi_ed, self.cite_page_ed):
            w.textChanged.connect(self._update_preview)
        self.type_cb.currentIndexChanged.connect(self._update_preview)
        self.style_cb.currentIndexChanged.connect(self._update_preview)
        self._update_preview()

    def _get_cite(self):
        return format_intext_citation(
            self.style_cb.currentText(),
            self.author_ed.text(),
            self.year_ed.text(),
            self.cite_page_ed.text(),
        )

    def _get_ref(self):
        return format_reference_entry(
            self.style_cb.currentText(),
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

    def _update_preview(self):
        self.cite_preview.setText(f"In-Text: {self._get_cite()}")
        self.ref_preview.setText(f"Reference: {self._get_ref()}")

    def _insert_cite(self):
        if self.on_insert_callback:
            self.on_insert_callback(self._get_cite(), "")
            self.accept()

    def _insert_ref(self):
        if self.on_insert_callback:
            self.on_insert_callback("", self._get_ref())
            self.accept()

    def _insert_both(self):
        if self.on_insert_callback:
            self.on_insert_callback(self._get_cite(), self._get_ref())
            self.accept()


def _asset_path(filename):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "assets", filename)


def _load_app_icon():
    p = _asset_path(PROFILE["icon_filename"])
    if not os.path.exists(p):
        p = _asset_path("quire.svg")
    return QIcon(p) if os.path.exists(p) else QIcon()


def _load_build_info():
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    p = os.path.join(base, "build_info.json")
    if os.path.exists(p):
        try:
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
            return {
                "version": str(data.get("version", "dev")),
                "build_date": str(data.get("build_date", "unknown")),
            }
        except Exception:
            pass
    return {"version": "dev", "build_date": "source"}


class ShortcutsDialog(QDialog):
    def __init__(self, parent, shortcuts):
        super().__init__(parent)
        self.setWindowTitle("Keyboard Shortcuts")
        self.resize(480, 520)
        self._edits = {}
        lay = QVBoxLayout(self)
        form = QFormLayout()
        for key, label in SHORTCUT_LABELS:
            ed = QKeySequenceEdit(QKeySequence(shortcuts.get(key, DEFAULT_SHORTCUTS[key])))
            self._edits[key] = ed
            form.addRow(label + ":", ed)
        lay.addLayout(form)
        row = QHBoxLayout()
        reset_btn = QPushButton("Reset Defaults")
        reset_btn.clicked.connect(self._reset)
        row.addWidget(reset_btn)
        row.addStretch(1)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        ok_btn = QPushButton("Apply")
        ok_btn.clicked.connect(self.accept)
        row.addWidget(cancel_btn)
        row.addWidget(ok_btn)
        lay.addLayout(row)

    def _reset(self):
        for key, ed in self._edits.items():
            ed.setKeySequence(QKeySequence(DEFAULT_SHORTCUTS[key]))

    def get_shortcuts(self):
        return {key: ed.keySequence().toString(QKeySequence.PortableText) for key, ed in self._edits.items()}


def fuzzy_match_score(query, text):
    """Score query against text: higher is better, 0 means no match.

    Prioritizes prefix > exact substring > word-boundary > ordered subsequence.
    """
    q = (query or "").strip().lower()
    if not q:
        return 1
    t = (text or "").lower()
    if q in t:
        idx = t.find(q)
        if idx == 0:
            return 1000 - min(len(t), 200)
        if idx > 0 and t[idx - 1] in (" ", "/", "_", "-", "."):
            return 800 - min(idx, 200)
        return 600 - min(idx, 200)
    # Ordered subsequence match
    ti = 0
    score = 0
    prev_hit = -2
    for ch in q:
        found = t.find(ch, ti)
        if found == -1:
            return 0
        if found == prev_hit + 1:
            score += 18
        elif found == 0 or t[found - 1] in (" ", "/", "_", "-", "."):
            score += 14
        else:
            score += 6
        prev_hit = found
        ti = found + 1
    return max(1, score - min(len(t), 120) // 4)


class CommandPaletteDialog(QDialog):
    def __init__(self, parent, items):
        super().__init__(parent)
        self.setWindowTitle("Command Palette")
        self.resize(520, 400)
        self._items = items
        self.chosen_callback = None

        lay = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Jump to chapter, assessment, note tab, or command...")
        self.search.textChanged.connect(self._filter)
        self.search.installEventFilter(self)
        lay.addWidget(self.search)

        self.lst = QListWidget()
        self.lst.itemActivated.connect(self._activate)
        lay.addWidget(self.lst, 1)
        self._filter("")
        self.search.setFocus()

    def _filter(self, query):
        q = query.strip().lower()
        self.lst.clear()
        ranked = []
        for idx, (label, kind, cb) in enumerate(self._items):
            if not q:
                ranked.append((0, idx, label, kind, cb))
            else:
                s_lbl = fuzzy_match_score(q, label)
                s_kind = fuzzy_match_score(q, kind) // 2
                best = max(s_lbl, s_kind)
                if best > 0:
                    ranked.append((best, idx, label, kind, cb))
        if q:
            ranked.sort(key=lambda r: (-r[0], r[1]))
        for _score, _idx, label, kind, cb in ranked:
            it = QListWidgetItem(f"[{kind}]  {label}")
            it.setData(Qt.UserRole, cb)
            self.lst.addItem(it)
        if self.lst.count() > 0:
            self.lst.setCurrentRow(0)

    def _activate(self, item):
        if item:
            self.chosen_callback = item.data(Qt.UserRole)
            self.accept()

    def eventFilter(self, obj, event):
        if obj is self.search and event.type() == QEvent.KeyPress:
            if event.key() in (Qt.Key_Down, Qt.Key_Up):
                cur = self.lst.currentRow()
                nxt = min(self.lst.count() - 1, cur + 1) if event.key() == Qt.Key_Down else max(0, cur - 1)
                if self.lst.count() > 0:
                    self.lst.setCurrentRow(nxt)
                return True
            if event.key() in (Qt.Key_Return, Qt.Key_Enter):
                self._activate(self.lst.currentItem())
                return True
        return super().eventFilter(obj, event)


_QT_ALIGNS = {
    "left": Qt.AlignLeft,
    "center": Qt.AlignHCenter,
    "right": Qt.AlignRight,
    "justify": Qt.AlignJustify,
}


def _make_align_icon(align, color_hex, size=16):
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    pen = QPen(QColor(color_hex), 1.6)
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    rows = [
        (3, 12),
        (6.5, 8 if align != "justify" else 12),
        (10, 11 if align != "justify" else 12),
        (13.5, 6.5 if align != "justify" else 12),
    ]
    for y, w in rows:
        if align == "center":
            x = (size - w) / 2.0
        elif align == "right":
            x = size - 2.0 - w
        else:
            x = 2.0
        p.drawLine(int(round(x)), int(round(y)), int(round(x + w)), int(round(y)))
    p.end()
    return QIcon(pm)


class TextStylesDialog(QDialog):
    def __init__(self, parent, text_styles, max_width, book_paragraph_style="gap", line_spacing=1.5):
        super().__init__(parent)
        self.setWindowTitle("Text Styles & Page Width")
        self.resize(480, 560)
        self._controls = {}

        layout = QVBoxLayout(self)

        preset_row = QFormLayout()
        self.preset_cb = QComboBox()
        self.preset_cb.addItem("— Choose a preset —", None)
        for p_name in STYLE_PRESETS:
            self.preset_cb.addItem(p_name, p_name)
        self.preset_cb.currentIndexChanged.connect(self._on_preset_changed)
        preset_row.addRow("Style Preset:", self.preset_cb)
        layout.addLayout(preset_row)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll_body = QWidget()
        scroll_lay = QVBoxLayout(scroll_body)
        scroll_lay.setContentsMargins(0, 0, 4, 0)
        scroll_lay.setSpacing(6)
        for key, label, min_sz, max_sz, has_bi in [
            ("title", "Title (#)", 10, 48, True),
            ("subtitle", "Subtitle (##)", 9, 36, True),
            ("heading3", "Heading 3 (###)", 9, 32, True),
            ("body", "Main Text", 8, 28, False),
        ]:
            grp = QGroupBox(label)
            form = QFormLayout(grp)
            form.setContentsMargins(8, 6, 8, 6)
            form.setVerticalSpacing(4)
            sc = text_styles.get(key, DEFAULT_TEXT_STYLES[key])
            font_cb = QFontComboBox()
            font_cb.setCurrentFont(QFont(sc["family"]))
            size_sp = QSpinBox()
            size_sp.setRange(min_sz, max_sz)
            size_sp.setSuffix(" pt")
            size_sp.setValue(int(sc["size"]))
            form.addRow("Font:", font_cb)
            form.addRow("Size:", size_sp)
            bold_chk = None
            italic_chk = None
            if has_bi:
                bi_row = QHBoxLayout()
                bold_chk = QCheckBox("Bold")
                bold_chk.setChecked(bool(sc.get("bold", False)))
                italic_chk = QCheckBox("Italic")
                italic_chk.setChecked(bool(sc.get("italic", False)))
                bi_row.addWidget(bold_chk)
                bi_row.addWidget(italic_chk)
                bi_row.addStretch(1)
                form.addRow("Weight:", bi_row)
            self._controls[key] = (font_cb, size_sp, bold_chk, italic_chk)
            scroll_lay.addWidget(grp)
        scroll_lay.addStretch(1)
        scroll.setWidget(scroll_body)
        layout.addWidget(scroll, 1)

        width_row = QFormLayout()
        self.width_spin = QSpinBox()
        self.width_spin.setRange(450, 1800)
        self.width_spin.setSuffix(" px")
        self.width_spin.setValue(int(max_width))
        width_row.addRow("Max Editor Page Width:", self.width_spin)
        self.line_spacing_cb = QComboBox()
        for val, lbl in (
            (1.0, "1.0 (Single)"),
            (1.15, "1.15"),
            (1.25, "1.25"),
            (1.5, "1.5 (Comfortable)"),
            (1.75, "1.75"),
            (2.0, "2.0 (Double)"),
        ):
            self.line_spacing_cb.addItem(lbl, val)
        ls_idx = min(
            range(self.line_spacing_cb.count()),
            key=lambda i: abs(float(self.line_spacing_cb.itemData(i)) - float(line_spacing)),
        )
        self.line_spacing_cb.setCurrentIndex(ls_idx)
        width_row.addRow("Line Spacing:", self.line_spacing_cb)
        self.para_style_cb = QComboBox()
        self.para_style_cb.addItem("Paragraph Gap (Enter = clear gap, no indent)", "gap")
        self.para_style_cb.addItem("Print First-Line Indent (tight gap + indent)", "indent")
        p_idx = self.para_style_cb.findData(book_paragraph_style)
        if p_idx != -1:
            self.para_style_cb.setCurrentIndex(p_idx)
        width_row.addRow("Book Paragraph Style:", self.para_style_cb)
        layout.addLayout(width_row)

        btn_row = QHBoxLayout()
        reset_btn = QPushButton("Reset Defaults")
        reset_btn.clicked.connect(self._reset_defaults)
        btn_row.addWidget(reset_btn)
        btn_row.addStretch(1)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Apply")
        save_btn.clicked.connect(self.accept)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(save_btn)
        layout.addLayout(btn_row)

    def _on_preset_changed(self, _idx):
        name = self.preset_cb.currentData()
        if name and name in STYLE_PRESETS:
            self._apply_preset(name)

    def _apply_preset(self, name):
        preset = STYLE_PRESETS.get(name)
        if not preset:
            return
        for key, (font_cb, size_sp, bold_chk, italic_chk) in self._controls.items():
            d = preset.get(key, DEFAULT_TEXT_STYLES[key])
            font_cb.setCurrentFont(QFont(d["family"]))
            size_sp.setValue(int(d["size"]))
            if bold_chk is not None:
                bold_chk.setChecked(bool(d.get("bold", False)))
            if italic_chk is not None:
                italic_chk.setChecked(bool(d.get("italic", False)))
        target_ls = float(preset.get("line_spacing", 1.5))
        ls_idx = min(
            range(self.line_spacing_cb.count()),
            key=lambda i: abs(float(self.line_spacing_cb.itemData(i)) - target_ls),
        )
        self.line_spacing_cb.setCurrentIndex(ls_idx)

    def _reset_defaults(self):
        self.preset_cb.blockSignals(True)
        self.preset_cb.setCurrentIndex(0)
        self.preset_cb.blockSignals(False)
        for key, (font_cb, size_sp, bold_chk, italic_chk) in self._controls.items():
            d = DEFAULT_TEXT_STYLES[key]
            font_cb.setCurrentFont(QFont(d["family"]))
            size_sp.setValue(int(d["size"]))
            if bold_chk is not None:
                bold_chk.setChecked(bool(d["bold"]))
            if italic_chk is not None:
                italic_chk.setChecked(bool(d["italic"]))
        self.width_spin.setValue(760)
        self.para_style_cb.setCurrentIndex(0)
        ls_idx = self.line_spacing_cb.findData(1.5)
        if ls_idx != -1:
            self.line_spacing_cb.setCurrentIndex(ls_idx)

    def get_values(self):
        styles = {}
        for key, (font_cb, size_sp, bold_chk, italic_chk) in self._controls.items():
            styles[key] = {
                "family": font_cb.currentFont().family(),
                "size": int(size_sp.value()),
                "bold": bold_chk.isChecked() if bold_chk is not None else False,
                "italic": italic_chk.isChecked() if italic_chk is not None else False,
            }
        return (
            styles,
            int(self.width_spin.value()),
            self.para_style_cb.currentData() or "gap",
            float(self.line_spacing_cb.currentData() or 1.5),
        )


class FirstRunModesDialog(QDialog):
    """First-run wizard asking which writing modes the user wants enabled."""

    def __init__(self, parent=None, initial_modes=None):
        super().__init__(parent)
        self.setWindowTitle(f"Welcome to {PROFILE['app_name']} — Choose Your Modes")
        self.resize(740, 520)
        init = set(initial_modes) if initial_modes is not None else set(CORE_MODES)
        lay = QVBoxLayout(self)
        hdr = QLabel("<b>Which modes are you interested in?</b>")
        hdr.setFont(QFont("Sans", 13))
        lay.addWidget(hdr)
        sub = QLabel("Core modes are recommended and used daily. Extra modes are optional and can be toggled anytime in Preferences (Ctrl+,).")
        sub.setWordWrap(True)
        lay.addWidget(sub)
        lay.addSpacing(6)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        host = QWidget()
        host_lay = QVBoxLayout(host)
        host_lay.setSpacing(10)
        self._chks = {}

        def _make_mode_card(m_id):
            m_cfg = MODES[m_id]
            card = QFrame()
            card.setFrameShape(QFrame.StyledPanel)
            cl = QVBoxLayout(card)
            cl.setContentsMargins(8, 6, 8, 6)
            cl.setSpacing(2)
            chk = QCheckBox(m_cfg["menu_label"].replace(" Mode", ""))
            chk.setChecked(m_id in init)
            ic_p = _asset_path(f"mode_{m_id}.svg")
            if os.path.exists(ic_p):
                chk.setIcon(QIcon(ic_p))
                chk.setIconSize(QSize(18, 18))
            chk.setFont(QFont("Sans", 10, QFont.Bold))
            cl.addWidget(chk)
            d_lbl = QLabel(MODE_DESCRIPTIONS.get(m_id, ""))
            d_lbl.setWordWrap(True)
            cl.addWidget(d_lbl)
            self._chks[m_id] = chk
            return card

        core_grp = QGroupBox("Core Modes (Recommended)")
        core_grid = QGridLayout(core_grp)
        core_grid.setSpacing(8)
        for idx, m_id in enumerate(CORE_MODES):
            core_grid.addWidget(_make_mode_card(m_id), idx // 2, idx % 2)
        host_lay.addWidget(core_grp)

        extra_grp = QGroupBox("Extra Modes (Opt-In)")
        extra_lay = QVBoxLayout(extra_grp)
        extra_note = QLabel("Optional specialised workspaces you can enable anytime.")
        extra_note.setStyleSheet("color: gray;")
        extra_lay.addWidget(extra_note)
        extra_grid = QGridLayout()
        extra_grid.setSpacing(8)
        for idx, m_id in enumerate(EXTRA_MODES):
            extra_grid.addWidget(_make_mode_card(m_id), idx // 2, idx % 2)
        extra_lay.addLayout(extra_grid)
        host_lay.addWidget(extra_grp)
        host_lay.addStretch(1)

        scroll.setWidget(host)
        lay.addWidget(scroll, 1)

        btns = QHBoxLayout()
        core_btn = QPushButton("Core Only")
        core_btn.clicked.connect(lambda: [c.setChecked(m in CORE_MODES) for m, c in self._chks.items()])
        all_btn = QPushButton("Select All")
        all_btn.clicked.connect(lambda: [c.setChecked(True) for c in self._chks.values()])
        btns.addWidget(core_btn)
        btns.addWidget(all_btn)
        btns.addStretch(1)
        ok_btn = QPushButton("Continue")
        ok_btn.setDefault(True)
        ok_btn.clicked.connect(self._accept_checked)
        btns.addWidget(ok_btn)
        lay.addLayout(btns)

    def _accept_checked(self):
        if not self.get_selected_modes():
            QMessageBox.information(self, "Choose at least one mode", "Please keep at least one mode enabled.")
            return
        self.accept()

    def get_selected_modes(self):
        return [m for m in MODE_ORDER if self._chks[m].isChecked()]


FORMAT_BAR_ITEMS = (
    ("chapters_btn", "Chapters Sidebar Toggle"),
    ("headings", "Title / Subtitle / H3 / Main Text"),
    ("alignment", "Text Alignment (Left / Center / Right / Justify)"),
    ("inline_basic", "Bold / Italic / Strikethrough (B, I, S)"),
    ("inline_blocks", "Blockquote / Lists / Scene Break (”, •, 1., ―)"),
    ("read_btn", "Read / Preview Mode Toggle"),
    ("corkboard_btn", "Corkboard Toggle"),
    ("split_btn", "Split Reference Toggle"),
    ("styles_btn", "Aa Styles Button"),
    ("notes_btn", "Notes Pane Toggle"),
    ("timeline_btn", "Timeline Toggle"),
)


PANEL_LAYOUT_PRESETS = (
    ("classic", "Classic (Chapters Left, Notes Right)", {"chapters": "left", "notes": "right", "timeline": "bottom"}),
    ("swapped", "Swapped (Notes Left, Chapters Right)", {"chapters": "right", "notes": "left", "timeline": "bottom"}),
    ("wide", "Wide Editor (Chapters Left, Notes Bottom)", {"chapters": "left", "notes": "bottom", "timeline": "bottom"}),
    ("companion", "Dual Screen (Panels in Companion Window)", {"chapters": "companion", "notes": "companion", "timeline": "companion"}),
)


def match_panel_layout_preset(panel_layout):
    if not isinstance(panel_layout, dict):
        return "classic"
    cur = (
        panel_layout.get("chapters", "left"),
        panel_layout.get("notes", "right"),
        panel_layout.get("timeline", "bottom"),
    )
    for key, _label, layout in PANEL_LAYOUT_PRESETS:
        if (layout["chapters"], layout["notes"], layout["timeline"]) == cur:
            return key
    return "custom"


DEFAULT_FORMAT_BAR_ITEMS = {k: (k != "alignment") for k, _lbl in FORMAT_BAR_ITEMS}


MINIMAL_FORMAT_BAR_ITEMS = {
    k: (k in ("headings", "inline_basic", "read_btn", "styles_btn"))
    for k, _lbl in FORMAT_BAR_ITEMS
}


def _qt_amp(text):
    return str(text).replace("&", "&&")


class PreferencesDialog(QDialog):
    """Unified tabbed Preferences dialog consolidating all Quire settings."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(f"Preferences — {PROFILE['app_name']}")
        self.resize(640, 540)
        self._win = parent

        lay = QVBoxLayout(self)
        tabs = QTabWidget()

        # Tab 1: Appearance
        app_tab = QWidget()
        af = QFormLayout(app_tab)
        self.theme_cb = QComboBox()
        self.theme_cb.addItems(list(THEMES.keys()))
        self.theme_cb.setCurrentText(parent.current_theme)
        af.addRow("Theme:", self.theme_cb)

        self.para_cb = QComboBox()
        self.para_cb.addItem("Paragraph Gap (Enter = clear gap, no indent)", "gap")
        self.para_cb.addItem("Print First-Line Indent (tight gap + indent)", "indent")
        p_idx = self.para_cb.findData(parent.book_paragraph_style)
        if p_idx != -1:
            self.para_cb.setCurrentIndex(p_idx)
        af.addRow("Book Paragraph Style:", self.para_cb)

        width_row = QHBoxLayout()
        width_row.setContentsMargins(0, 0, 0, 0)
        width_row.setSpacing(4)
        self.width_sp = QSpinBox()
        self.width_sp.setRange(450, 1800)
        self.width_sp.setSuffix(" px")
        self.width_sp.setValue(int(parent.editor_max_width))
        width_row.addWidget(self.width_sp)
        for w_lbl, w_px in (("Narrow", 640), ("Standard", 760), ("Wide", 920), ("Full", 1120)):
            wb = QPushButton(w_lbl)
            wb.setStyleSheet("padding: 3px 8px; font-size: 11px;")
            wb.clicked.connect(lambda checked=False, px=w_px: self.width_sp.setValue(px))
            width_row.addWidget(wb)
        af.addRow("Reading Width:", width_row)

        fonts_btn = QPushButton("Customize Fonts && Heading Sizes...")
        fonts_btn.clicked.connect(parent.configure_typography)
        af.addRow("Typography:", fonts_btn)

        self.chk_inline_images = QCheckBox("Show inline image previews in the editor")
        self.chk_inline_images.setChecked(bool(getattr(parent, "show_inline_images", True)))
        af.addRow("", self.chk_inline_images)
        tabs.addTab(app_tab, "Appearance")

        # Tab 2: Writing & Panels
        wp_scroll = QScrollArea()
        wp_scroll.setWidgetResizable(True)
        wp_scroll.setFrameShape(QFrame.NoFrame)
        wp_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        wp_tab = QWidget()
        wf = QVBoxLayout(wp_tab)
        wf.setContentsMargins(8, 8, 12, 8)
        wf.setSpacing(6)
        self.chk_spell = QCheckBox("Live Spellcheck (NZ English)")
        self.chk_spell.setChecked(bool(getattr(parent, "spellcheck_enabled", True)))
        self.chk_delayed_spell = QCheckBox("Delay Spellcheck While Typing")
        self.chk_delayed_spell.setToolTip("Only underline words after you pause or leave the paragraph")
        self.chk_delayed_spell.setChecked(bool(getattr(parent, "delayed_spellcheck", False)))
        self.chk_smart = QCheckBox("Smart Punctuation (—, …, “ ”)")
        self.chk_smart.setChecked(parent.smart_punctuation)
        self.chk_minor_auto = QCheckBox("Auto-Fix Apostrophes && Capitalisation")
        self.chk_minor_auto.setToolTip("Automatically fixes contraction apostrophes (dont to don't) and capitalisation (i to I)")
        self.chk_minor_auto.setChecked(parent.auto_minor_correct)
        self.chk_auto_updates = QCheckBox("Check for Updates on Launch")
        self.chk_auto_updates.setToolTip("Checks GitHub Releases in the background when starting the app")
        self.chk_auto_updates.setChecked(parent.auto_check_updates)
        wf.addWidget(self.chk_spell)
        wf.addWidget(self.chk_delayed_spell)
        wf.addWidget(self.chk_smart)
        wf.addWidget(self.chk_minor_auto)
        wf.addWidget(self.chk_auto_updates)

        focus_grp = QGroupBox("Focus && Comfort")
        fg_lay = QVBoxLayout(focus_grp)
        fg_lay.setSpacing(4)
        self.chk_typewriter = QCheckBox("Typewriter Scrolling (keep active line centred)")
        self.chk_typewriter.setChecked(bool(getattr(parent, "typewriter_mode", False)))
        self.chk_dim_para = QCheckBox("Dim Inactive Paragraphs")
        self.chk_dim_para.setChecked(bool(getattr(parent, "dim_paragraphs", False)))
        self.chk_calm_bar = QCheckBox("Calm Focus Bar (hide word numbers in Focus Mode)")
        self.chk_calm_bar.setChecked(bool(getattr(parent, "calm_focus_bar", False)))
        self.chk_prompt_crumb = QCheckBox("Prompt Next Step on Switch / Close")
        self.chk_prompt_crumb.setChecked(bool(getattr(parent, "prompt_breadcrumb_on_close", False)))
        fg_lay.addWidget(self.chk_typewriter)
        fg_lay.addWidget(self.chk_dim_para)
        fg_lay.addWidget(self.chk_calm_bar)
        fg_lay.addWidget(self.chk_prompt_crumb)
        fp_row = QHBoxLayout()
        fp_row.addWidget(QLabel("Focus Preset:"))
        self.focus_preset_cb = QComboBox()
        for p in getattr(parent, "focus_presets", []):
            self.focus_preset_cb.addItem(p["name"], p["name"])
        active_fp = getattr(parent, "active_focus_preset", "")
        fp_idx = self.focus_preset_cb.findData(active_fp)
        if fp_idx != -1:
            self.focus_preset_cb.setCurrentIndex(fp_idx)
        fp_row.addWidget(self.focus_preset_cb, 1)
        fp_cfg_btn = QPushButton("Configure...")
        fp_cfg_btn.clicked.connect(parent.open_focus_presets_dialog)
        fp_row.addWidget(fp_cfg_btn)
        fg_lay.addLayout(fp_row)
        wf.addWidget(focus_grp)

        lp_row = QHBoxLayout()
        lp_row.addWidget(QLabel("Panel Layout:"))
        self.layout_preset_cb = QComboBox()
        for key, label, _layout in PANEL_LAYOUT_PRESETS:
            self.layout_preset_cb.addItem(label, key)
        cur_preset = match_panel_layout_preset(parent.panel_layout)
        if cur_preset == "custom":
            self.layout_preset_cb.addItem("Custom (Keep Saved Positions)", "custom")
        lp_idx = self.layout_preset_cb.findData(cur_preset)
        if lp_idx != -1:
            self.layout_preset_cb.setCurrentIndex(lp_idx)
        lp_row.addWidget(self.layout_preset_cb, 1)
        wf.addLayout(lp_row)

        modes_grp = QGroupBox("Enabled Modes")
        mg_outer = QVBoxLayout(modes_grp)
        mg_outer.setSpacing(4)
        self._mode_chks = {}
        cur_enabled = set(getattr(parent, "enabled_modes", MODE_ORDER))
        core_row = QHBoxLayout()
        core_row.addWidget(QLabel("<b>Core:</b>"))
        for m_id in CORE_MODES:
            chk = QCheckBox(MODES[m_id]["menu_label"].replace(" Mode", ""))
            chk.setChecked(m_id in cur_enabled)
            core_row.addWidget(chk)
            self._mode_chks[m_id] = chk
        core_row.addStretch(1)
        mg_outer.addLayout(core_row)
        mg_outer.addWidget(QLabel("<b>Extra:</b>"))
        extra_grid = QGridLayout()
        extra_grid.setSpacing(4)
        for idx, m_id in enumerate(EXTRA_MODES):
            chk = QCheckBox(MODES[m_id]["menu_label"].replace(" Mode", ""))
            chk.setChecked(m_id in cur_enabled)
            extra_grid.addWidget(chk, idx // 2, idx % 2)
            self._mode_chks[m_id] = chk
        mg_outer.addLayout(extra_grid)
        wf.addWidget(modes_grp)
        wf.addStretch(1)
        wp_scroll.setWidget(wp_tab)
        tabs.addTab(wp_scroll, "Writing && Panels")

        # Tab 2b: Format Bar
        fb_tab = QWidget()
        fbl = QVBoxLayout(fb_tab)
        self.chk_fmt_min = QCheckBox("Minimize Format Bar")
        self.chk_fmt_min.setToolTip("Hover over the top strip to reveal, or click to pin open")
        self.chk_fmt_min.setChecked(bool(getattr(parent, "format_bar_minimized", False)))
        fbl.addWidget(self.chk_fmt_min)

        fb_grp = QGroupBox("Visible Format Bar Controls")
        fb_grid = QGridLayout(fb_grp)
        fb_grid.setSpacing(6)
        self._fmt_item_chks = {}
        cur_fmt = getattr(parent, "format_bar_items", DEFAULT_FORMAT_BAR_ITEMS)
        for idx, (key, label) in enumerate(FORMAT_BAR_ITEMS):
            chk = QCheckBox(label)
            chk.setChecked(bool(cur_fmt.get(key, True)))
            fb_grid.addWidget(chk, idx // 2, idx % 2)
            self._fmt_item_chks[key] = chk
        fbl.addWidget(fb_grp)

        fb_btns = QHBoxLayout()
        fb_all_btn = QPushButton("Show All")
        fb_all_btn.clicked.connect(lambda: [c.setChecked(True) for c in self._fmt_item_chks.values()])
        fb_min_btn = QPushButton("Minimal")
        fb_min_btn.clicked.connect(
            lambda: [c.setChecked(bool(MINIMAL_FORMAT_BAR_ITEMS.get(k, False))) for k, c in self._fmt_item_chks.items()]
        )
        fb_btns.addWidget(fb_all_btn)
        fb_btns.addWidget(fb_min_btn)
        fb_btns.addStretch(1)
        fbl.addLayout(fb_btns)
        fbl.addStretch(1)
        tabs.addTab(fb_tab, "Format Bar")

        # Tab 3: Autosave & Cloud
        ac_tab = QWidget()
        acf = QFormLayout(ac_tab)
        self.idle_save_sp = QSpinBox()
        self.idle_save_sp.setRange(0, 60)
        self.idle_save_sp.setSuffix(" s (0 = off)")
        self.idle_save_sp.setValue(int(round(parent.autosave_idle_seconds)))
        acf.addRow("Autosave Idle Delay:", self.idle_save_sp)

        self.periodic_sp = QSpinBox()
        self.periodic_sp.setRange(0, 600)
        self.periodic_sp.setSuffix(" s (0 = off)")
        self.periodic_sp.setValue(int(round(parent.autosave_interval_seconds)))
        acf.addRow("Periodic Autosave Interval:", self.periodic_sp)

        self.idle_timeout_sp = QSpinBox()
        self.idle_timeout_sp.setRange(5, 300)
        self.idle_timeout_sp.setSuffix(" s")
        self.idle_timeout_sp.setValue(int(round(parent.idle_timeout_seconds)))
        acf.addRow("Activity Clock Idle Pause:", self.idle_timeout_sp)

        remote_row = QHBoxLayout()
        self.remote_ed = QLineEdit(parent.backup_remote or "")
        self.remote_ed.setPlaceholderText(PROFILE["cloud_placeholder"])
        remote_row.addWidget(self.remote_ed, 1)
        self.reconnect_btn = QPushButton("Reconnect Account")
        self.reconnect_btn.setToolTip("Re-authenticate your rclone cloud account in the browser")
        self.reconnect_btn.clicked.connect(
            lambda: parent._reconnect_cloud_remote(
                self.remote_ed.text().strip() or self.proj_remote_ed.text().strip(),
                retry_backup=False,
            )
        )
        remote_row.addWidget(self.reconnect_btn)
        self.dry_run_btn = QPushButton("Preview Upload")
        self.dry_run_btn.setToolTip("Run rclone --dry-run to preview what would be uploaded")
        self.dry_run_btn.clicked.connect(
            lambda: parent.preview_cloud_backup_dry_run(
                resolve_project_backup_target(
                    self.remote_ed.text().strip(),
                    parent.tracker.root_folder if getattr(parent, "tracker", None) else "",
                    per_project_subfolder=self.bkp_sub_chk.isChecked(),
                    override_remote=self.proj_remote_ed.text().strip(),
                )
            )
        )
        remote_row.addWidget(self.dry_run_btn)
        acf.addRow("rclone Remote Path:", remote_row)

        self.bkp_sub_chk = QCheckBox("Separate cloud subfolder per project (recommended)")
        self.bkp_sub_chk.setChecked(bool(getattr(parent, "backup_per_project_subfolder", True)))
        acf.addRow("", self.bkp_sub_chk)

        proj_root = parent.tracker.root_folder if getattr(parent, "tracker", None) else ""
        proj_overrides = getattr(parent, "project_backup_remotes", {}) or {}
        init_override = proj_overrides.get(os.path.abspath(proj_root), "") if proj_root else ""
        self.proj_remote_ed = QLineEdit(init_override)
        if proj_root:
            self.proj_remote_ed.setPlaceholderText("Optional custom path for this project only")
        else:
            self.proj_remote_ed.setEnabled(False)
            self.proj_remote_ed.setPlaceholderText("Open a project to set a per-project path")
        acf.addRow("This Project Override:", self.proj_remote_ed)

        self.bkp_preview_lbl = QLabel("")
        muted_col = THEMES.get(parent.current_theme, {}).get("muted", "#9399b2")
        self.bkp_preview_lbl.setStyleSheet(f"color: {muted_col}; font-size: 11px;")
        self.bkp_preview_lbl.setWordWrap(True)
        acf.addRow("", self.bkp_preview_lbl)

        def _update_bkp_preview():
            eff = resolve_project_backup_target(
                self.remote_ed.text().strip(),
                proj_root,
                per_project_subfolder=self.bkp_sub_chk.isChecked(),
                override_remote=self.proj_remote_ed.text().strip(),
            )
            self.bkp_preview_lbl.setText(f"Effective destination: {eff}" if eff else "Effective destination: Not configured")

        self.remote_ed.textChanged.connect(_update_bkp_preview)
        self.proj_remote_ed.textChanged.connect(_update_bkp_preview)
        self.bkp_sub_chk.toggled.connect(_update_bkp_preview)
        _update_bkp_preview()

        self.bkp_exit_chk = QCheckBox(f"Auto-backup to cloud when closing {PROFILE['app_name']}")
        self.bkp_exit_chk.setChecked(bool(parent.backup_on_exit))
        acf.addRow("", self.bkp_exit_chk)
        tabs.addTab(ac_tab, "Autosave && Cloud")

        # Tab 4: Shortcuts
        sc_scroll = QScrollArea()
        sc_scroll.setWidgetResizable(True)
        sc_inner = QWidget()
        scf = QFormLayout(sc_inner)
        self._sc_edits = {}
        for key, label in SHORTCUT_LABELS:
            ed = QKeySequenceEdit(QKeySequence(parent.shortcuts.get(key, DEFAULT_SHORTCUTS[key])))
            self._sc_edits[key] = ed
            scf.addRow(_qt_amp(label) + ":", ed)
        reset_sc_btn = QPushButton("Reset Default Shortcuts")
        reset_sc_btn.clicked.connect(self._reset_shortcuts)
        scf.addRow("", reset_sc_btn)
        sc_scroll.setWidget(sc_inner)
        tabs.addTab(sc_scroll, "Shortcuts")

        lay.addWidget(tabs, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        ok_btn = QPushButton("Save && Apply")
        ok_btn.clicked.connect(self.accept)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(ok_btn)
        lay.addLayout(btn_row)

    def _reset_shortcuts(self):
        for key, ed in self._sc_edits.items():
            ed.setKeySequence(QKeySequence(DEFAULT_SHORTCUTS[key]))

    def get_values(self):
        preset_key = self.layout_preset_cb.currentData() or "custom"
        if preset_key == "custom":
            layout_val = dict(self._win.panel_layout)
        else:
            layout_val = dict(next(l for k, _lbl, l in PANEL_LAYOUT_PRESETS if k == preset_key))
        return {
            "theme": self.theme_cb.currentText(),
            "book_paragraph_style": self.para_cb.currentData() or "gap",
            "editor_max_width": int(self.width_sp.value()),
            "show_inline_images": self.chk_inline_images.isChecked(),
            "spellcheck": self.chk_spell.isChecked(),
            "delayed_spellcheck": self.chk_delayed_spell.isChecked(),
            "smart_punctuation": self.chk_smart.isChecked(),
            "auto_minor_correct": self.chk_minor_auto.isChecked(),
            "auto_check_updates": self.chk_auto_updates.isChecked(),
            "format_bar_minimized": self.chk_fmt_min.isChecked(),
            "format_bar_items": {k: c.isChecked() for k, c in self._fmt_item_chks.items()},
            "typewriter_mode": self.chk_typewriter.isChecked(),
            "dim_paragraphs": self.chk_dim_para.isChecked(),
            "calm_focus_bar": self.chk_calm_bar.isChecked(),
            "prompt_breadcrumb_on_close": self.chk_prompt_crumb.isChecked(),
            "active_focus_preset": self.focus_preset_cb.currentData() or getattr(self._win, "active_focus_preset", ""),
            "panel_layout": layout_val,
            "enabled_modes": [m for m in MODE_ORDER if self._mode_chks[m].isChecked()] or list(MODE_ORDER),
            "autosave_idle_seconds": float(self.idle_save_sp.value()),
            "autosave_interval_seconds": float(self.periodic_sp.value()),
            "idle_timeout_seconds": float(self.idle_timeout_sp.value()),
            "backup_remote": self.remote_ed.text().strip(),
            "backup_on_exit": self.bkp_exit_chk.isChecked(),
            "backup_per_project_subfolder": self.bkp_sub_chk.isChecked(),
            "project_backup_remote": self.proj_remote_ed.text().strip(),
            "shortcuts": {k: ed.keySequence().toString(QKeySequence.PortableText) for k, ed in self._sc_edits.items()},
        }


class ExportDialog(QDialog):
    def __init__(self, parent, root_folder, arcs, current_chapter_rel=None, default_scope="book", default_arc="", cfg_loader=None, cfg_saver=None):
        super().__init__(parent)
        self.setWindowTitle("Export Studio")
        self.resize(520, 440)
        self.root_folder = root_folder
        self.current_chapter_rel = current_chapter_rel
        self.is_uni = getattr(parent, "app_mode", "book") in ("uni", "research")
        self._load_cfg = cfg_loader or (lambda: {})
        self._save_cfg = cfg_saver or (lambda _d: None)
        self.presets = dict(DEFAULT_EXPORT_PRESETS)
        saved_presets = self._load_cfg().get("export_presets", {})
        if isinstance(saved_presets, dict):
            self.presets.update(saved_presets)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        preset_row = QHBoxLayout()
        self.preset_combo = QComboBox()
        self.preset_combo.addItem("(Custom / Manual)", None)
        for p_name in self.presets:
            self.preset_combo.addItem(p_name, p_name)
        save_preset_btn = QPushButton("Save Preset...")
        save_preset_btn.clicked.connect(self._save_preset)
        preset_row.addWidget(self.preset_combo, 1)
        preset_row.addWidget(save_preset_btn)
        form.addRow("Export Preset:", preset_row)

        self.scope_combo = QComboBox()
        app_mode = getattr(parent, "app_mode", "book")
        if app_mode == "uni":
            if current_chapter_rel:
                self.scope_combo.addItem(f"Current Assignment ({os.path.basename(current_chapter_rel)})", "chapter")
            if arcs:
                self.scope_combo.addItem("Single Course / Paper Folder", "arc")
            self.scope_combo.addItem("All Coursework Folders", "book")
        elif app_mode == "campaign":
            self.scope_combo.addItem("Full Campaign (All Arcs)", "book")
            if arcs:
                self.scope_combo.addItem("Single Arc / Region", "arc")
            if current_chapter_rel:
                self.scope_combo.addItem(f"Current Session ({os.path.basename(current_chapter_rel)})", "chapter")
        elif app_mode == "journal":
            self.scope_combo.addItem("Full Journal (All Entries)", "book")
            if arcs:
                self.scope_combo.addItem("Single Month / Topic Folder", "arc")
            if current_chapter_rel:
                self.scope_combo.addItem(f"Current Entry ({os.path.basename(current_chapter_rel)})", "chapter")
        else:
            m_cfg = get_mode_cfg(app_mode)
            pk = m_cfg["palette_kind"]
            self.scope_combo.addItem(f"Full {m_cfg['kind_label']}", "book")
            if arcs:
                self.scope_combo.addItem("Single Folder / Section", "arc")
            if current_chapter_rel:
                self.scope_combo.addItem(f"Current {pk} ({os.path.basename(current_chapter_rel)})", "chapter")
        idx = self.scope_combo.findData("chapter" if self.is_uni and current_chapter_rel else default_scope)
        if idx != -1:
            self.scope_combo.setCurrentIndex(idx)
        form.addRow("What to Export:", self.scope_combo)

        self.arc_combo = QComboBox()
        self.arc_combo.addItems(arcs)
        if default_arc and default_arc in arcs:
            self.arc_combo.setCurrentText(default_arc)
        form.addRow("Folder / Arc:", self.arc_combo)

        self.fmt_combo = QComboBox()
        self.fmt_combo.addItem("PDF Document (.pdf)", ".pdf")
        self.fmt_combo.addItem("EPUB eBook (.epub)", ".epub")
        self.fmt_combo.addItem("LibreOffice Writer (.odt)", ".odt")
        self.fmt_combo.addItem("Microsoft Word (.docx)", ".docx")
        self.fmt_combo.addItem("Combined Markdown (.md)", ".md")
        form.addRow("File Format:", self.fmt_combo)

        self.page_combo = QComboBox()
        self.page_combo.addItems(list(PAGE_SIZES.keys()))
        if self.is_uni:
            self.page_combo.setCurrentText("A4 (Standard)")
        form.addRow("PDF Page Size:", self.page_combo)

        self.headings_chk = QCheckBox("Include titles as headings")
        self.headings_chk.setChecked(True)
        form.addRow("", self.headings_chk)

        self.breaks_chk = QCheckBox("Start each section on a new page")
        self.breaks_chk.setChecked(True)
        form.addRow("", self.breaks_chk)

        self.academic_chk = QCheckBox(_qt_amp(PROFILE["academic_export_label"]))
        self.academic_chk.setChecked(self.is_uni)
        form.addRow("", self.academic_chk)

        self.manuscript_chk = QCheckBox("Standard Manuscript Format (Word .docx — 12pt Times New Roman, double-spaced)")
        self.manuscript_chk.setChecked(False)
        form.addRow("", self.manuscript_chk)

        self.academic_chk.toggled.connect(lambda c: self.manuscript_chk.setChecked(False) if c else None)
        self.manuscript_chk.toggled.connect(lambda c: self.academic_chk.setChecked(False) if c else None)

        saved_ms = self._load_cfg().get("manuscript_meta", {}) if isinstance(self._load_cfg().get("manuscript_meta"), dict) else {}
        self.ms_author_lbl = QLabel("Author Name:")
        self.ms_author_edit = QLineEdit(saved_ms.get("author", ""))
        self.ms_author_edit.setPlaceholderText("Full name for title page and header")
        self.ms_contact_lbl = QLabel("Contact / Email:")
        self.ms_contact_edit = QLineEdit(saved_ms.get("contact", ""))
        self.ms_contact_edit.setPlaceholderText("Email or address for title page (optional)")
        self.ms_short_title_lbl = QLabel("Header Short Title:")
        self.ms_short_title_edit = QLineEdit(saved_ms.get("short_title", ""))
        self.ms_short_title_edit.setPlaceholderText("Short title shown in running header")
        form.addRow(self.ms_author_lbl, self.ms_author_edit)
        form.addRow(self.ms_contact_lbl, self.ms_contact_edit)
        form.addRow(self.ms_short_title_lbl, self.ms_short_title_edit)

        self.handout_chk = QCheckBox("Player Handout (Strip [[GM: ...]] && [[SECRET: ...]] blocks)")
        self.handout_chk.setChecked(False)
        self.handout_chk.setVisible(bool(parent and getattr(parent, "app_mode", "") == "campaign"))
        form.addRow("", self.handout_chk)

        saved_m = self._load_cfg().get("massey_meta", {})
        self.m_inst_edit = QLineEdit(saved_m.get("institution", PROFILE["default_institution"]))
        self.m_inst_edit.setPlaceholderText("University / Institution Name (optional)")
        self.m_name_edit = QLineEdit(saved_m.get("name", ""))
        self.m_name_edit.setPlaceholderText("Your Full Name")
        self.m_id_edit = QLineEdit(saved_m.get("student_id", ""))
        self.m_id_edit.setPlaceholderText("e.g. 24012345")
        self.m_paper_edit = QLineEdit(saved_m.get("paper", ""))
        self.m_paper_edit.setPlaceholderText(PROFILE["paper_placeholder"])
        self.m_lect_edit = QLineEdit(saved_m.get("lecturer", ""))
        self.m_lect_edit.setPlaceholderText("Lecturer or Tutor Name")
        form.addRow("Institution:", self.m_inst_edit)
        form.addRow("Student Name:", self.m_name_edit)
        form.addRow("Student ID:", self.m_id_edit)
        form.addRow("Paper Code && Name:", self.m_paper_edit)
        form.addRow("Lecturer / Tutor:", self.m_lect_edit)

        cover_row = QHBoxLayout()
        self.epub_cover_edit = QLineEdit()
        self.epub_cover_edit.setPlaceholderText("Optional cover image (.png, .jpg, .webp)")
        self.epub_cover_btn = QPushButton("Browse...")
        self.epub_cover_btn.clicked.connect(self._browse_epub_cover)
        cover_row.addWidget(self.epub_cover_edit, 1)
        cover_row.addWidget(self.epub_cover_btn)
        self.epub_cover_row_lbl = QLabel("EPUB Cover Image:")
        self.epub_cover_wrap = QWidget()
        self.epub_cover_wrap.setLayout(cover_row)
        cover_row.setContentsMargins(0, 0, 0, 0)
        form.addRow(self.epub_cover_row_lbl, self.epub_cover_wrap)

        ref_row = QHBoxLayout()
        self.ref_doc_edit = QLineEdit()
        self.ref_doc_edit.setPlaceholderText("Optional custom style template (.docx / .odt)")
        self.ref_doc_btn = QPushButton("Browse...")
        self.ref_doc_btn.clicked.connect(self._browse_ref_doc)
        ref_row.addWidget(self.ref_doc_edit, 1)
        ref_row.addWidget(self.ref_doc_btn)
        self.ref_doc_row_lbl = QLabel("Reference Template:")
        self.ref_doc_wrap = QWidget()
        self.ref_doc_wrap.setLayout(ref_row)
        ref_row.setContentsMargins(0, 0, 0, 0)
        form.addRow(self.ref_doc_row_lbl, self.ref_doc_wrap)

        path_row = QHBoxLayout()
        self.path_edit = QLineEdit()
        browse_btn = QPushButton("Browse...")
        browse_btn.clicked.connect(self._browse_path)
        path_row.addWidget(self.path_edit, 1)
        path_row.addWidget(browse_btn)
        form.addRow("Save Location:", path_row)

        layout.addLayout(form)
        btn_row = QHBoxLayout()
        preview_btn = QPushButton("Print Preview...")
        preview_btn.clicked.connect(self._on_preview)
        print_btn = QPushButton("Print...")
        print_btn.clicked.connect(self._on_print)
        btn_row.addWidget(preview_btn)
        btn_row.addWidget(print_btn)
        btn_row.addStretch(1)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        export_btn = QPushButton("Export Now")
        export_btn.clicked.connect(self.accept)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(export_btn)
        layout.addLayout(btn_row)

        self.preset_combo.currentIndexChanged.connect(self._apply_preset)
        self.scope_combo.currentIndexChanged.connect(self._sync_ui)
        self.arc_combo.currentIndexChanged.connect(self._sync_ui)
        self.fmt_combo.currentIndexChanged.connect(self._sync_ui)
        self.manuscript_chk.toggled.connect(self._sync_ui)
        self._sync_ui()

    def _apply_preset(self):
        name = self.preset_combo.currentData()
        if not name or name not in self.presets:
            return
        p = self.presets[name]
        s_idx = self.scope_combo.findData(p.get("scope", "book"))
        if s_idx != -1:
            self.scope_combo.setCurrentIndex(s_idx)
        f_idx = self.fmt_combo.findData(p.get("fmt", ".pdf"))
        if f_idx != -1:
            self.fmt_combo.setCurrentIndex(f_idx)
        if p.get("page_size") in PAGE_SIZES:
            self.page_combo.setCurrentText(p["page_size"])
        self.academic_chk.setChecked(bool(p.get("academic", False)))
        self.manuscript_chk.setChecked(bool(p.get("manuscript", False)))
        self.headings_chk.setChecked(bool(p.get("headings", True)))
        self.breaks_chk.setChecked(bool(p.get("breaks", True)))

    def _save_preset(self):
        name, ok = QInputDialog.getText(self, "Save Export Preset", "Preset name:")
        if not ok or not name.strip():
            return
        name = name.strip()
        p = {
            "scope": self.scope_combo.currentData(),
            "fmt": self.fmt_combo.currentData(),
            "page_size": self.page_combo.currentText(),
            "academic": self.academic_chk.isChecked(),
            "manuscript": self.manuscript_chk.isChecked(),
            "headings": self.headings_chk.isChecked(),
            "breaks": self.breaks_chk.isChecked(),
        }
        self.presets[name] = p
        cfg_presets = self._load_cfg().get("export_presets", {})
        if not isinstance(cfg_presets, dict):
            cfg_presets = {}
        cfg_presets[name] = p
        self._save_cfg({"export_presets": cfg_presets})
        if self.preset_combo.findData(name) == -1:
            self.preset_combo.addItem(name, name)
        self.preset_combo.setCurrentIndex(self.preset_combo.findData(name))

    def _compile_current_md(self):
        meta = {
            "institution": self.m_inst_edit.text().strip(),
            "name": self.m_name_edit.text().strip(),
            "student_id": self.m_id_edit.text().strip(),
            "paper": self.m_paper_edit.text().strip(),
            "lecturer": self.m_lect_edit.text().strip(),
        }
        parent = self.parent()
        refs = parent.note_editors["general"].toPlainText() if (parent and getattr(parent, "app_mode", "") in ("uni", "research")) else ""
        ms_meta = {
            "author": self.ms_author_edit.text().strip(),
            "contact": self.ms_contact_edit.text().strip(),
            "short_title": self.ms_short_title_edit.text().strip(),
        }
        return compile_export_markdown(
            self.root_folder,
            scope=self.scope_combo.currentData(),
            arc_name=self.arc_combo.currentText(),
            chapter_rel=self.current_chapter_rel or "",
            page_breaks=self.breaks_chk.isChecked(),
            include_headings=self.headings_chk.isChecked(),
            academic_style=self.academic_chk.isChecked(),
            references_text=refs,
            massey_meta=meta,
            strip_gm=self.handout_chk.isChecked(),
            manuscript_style=self.manuscript_chk.isChecked(),
            manuscript_meta=ms_meta,
        )

    def _on_preview(self):
        parent = self.parent()
        styles = getattr(parent, "text_styles", None)
        pstyle = getattr(parent, "book_paragraph_style", "gap")
        preview_print(self, self._compile_current_md(), self.page_combo.currentText(), self.academic_chk.isChecked(), text_styles=styles, book_paragraph_style=pstyle)

    def _on_print(self):
        parent = self.parent()
        styles = getattr(parent, "text_styles", None)
        pstyle = getattr(parent, "book_paragraph_style", "gap")
        print_document(self, self._compile_current_md(), self.page_combo.currentText(), self.academic_chk.isChecked(), text_styles=styles, book_paragraph_style=pstyle)

    def _default_filename(self):
        sc = self.scope_combo.currentData()
        ext = self.fmt_combo.currentData()
        if sc == "chapter" and self.current_chapter_rel:
            base = os.path.splitext(os.path.basename(self.current_chapter_rel))[0]
        elif sc == "arc":
            base = self.arc_combo.currentText() or "Folder"
        else:
            base = os.path.basename(self.root_folder) or "Full_Export"
        return os.path.join(self.root_folder, f"{base}{ext}")

    def _sync_ui(self):
        sc = self.scope_combo.currentData()
        ext = self.fmt_combo.currentData()
        self.arc_combo.setEnabled(sc == "arc")
        self.page_combo.setEnabled(ext == ".pdf")
        self.breaks_chk.setEnabled(sc != "chapter")
        is_epub = (ext == ".epub")
        is_office = ext in (".docx", ".odt")
        is_ms = self.manuscript_chk.isChecked() and ext == ".docx"
        self.epub_cover_row_lbl.setVisible(is_epub)
        self.epub_cover_wrap.setVisible(is_epub)
        self.ref_doc_row_lbl.setVisible(is_office)
        self.ref_doc_wrap.setVisible(is_office)
        self.manuscript_chk.setEnabled(ext == ".docx")
        for w in (
            self.ms_author_lbl, self.ms_author_edit,
            self.ms_contact_lbl, self.ms_contact_edit,
            self.ms_short_title_lbl, self.ms_short_title_edit,
        ):
            w.setVisible(is_ms)
        self.path_edit.setText(self._default_filename())

    def _browse_epub_cover(self):
        fp, _ = QFileDialog.getOpenFileName(
            self, "Choose EPUB Cover Image", self.root_folder,
            "Images (*.png *.jpg *.jpeg *.webp)",
        )
        if fp:
            self.epub_cover_edit.setText(fp)

    def _browse_ref_doc(self):
        fp, _ = QFileDialog.getOpenFileName(
            self, "Choose Reference Template", self.root_folder,
            "Templates (*.docx *.odt)",
        )
        if fp:
            self.ref_doc_edit.setText(fp)

    def _browse_path(self):
        ext = self.fmt_combo.currentData()
        out, _ = QFileDialog.getSaveFileName(self, "Choose Export Location", self.path_edit.text(), f"Export File (*{ext})")
        if out:
            if not out.lower().endswith(ext):
                out += ext
            self.path_edit.setText(out)


class CompanionPanelsWindow(QMainWindow):
    """Modeless second-screen window grouping any combination of Chapters, Notes & Timeline."""

    def __init__(self, parent, arrangement="split", on_dock_all=None, on_arrangement_changed=None, on_save_geometry=None):
        super().__init__(parent)
        self.setWindowTitle(f"{PROFILE['app_name']} — Companion Panels")
        self.setMinimumSize(360, 320)
        self.arrangement = arrangement if arrangement in ("split", "tabs") else "split"
        self._on_dock_all = on_dock_all
        self._on_arrangement_changed = on_arrangement_changed
        self._on_save_geometry = on_save_geometry
        self._closing_for_app_exit = False
        self._panels = []
        self._holder = QWidget(self)
        self._holder.setVisible(False)

        central = QWidget()
        self.setCentralWidget(central)
        lay = QVBoxLayout(central)
        lay.setContentsMargins(6, 4, 6, 6)
        lay.setSpacing(4)

        bar = QWidget()
        bar.setFixedHeight(32)
        bar_lay = QHBoxLayout(bar)
        bar_lay.setContentsMargins(2, 0, 2, 0)
        bar_lay.setSpacing(6)
        self.title_lbl = QLabel("COMPANION PANELS (2ND SCREEN)")
        self.title_lbl.setStyleSheet("font-weight: bold; font-size: 11px;")
        bar_lay.addWidget(self.title_lbl, 1)

        self.split_mode_btn = QPushButton("Side-by-Side")
        self.split_mode_btn.setCheckable(True)
        self.split_mode_btn.setFocusPolicy(Qt.NoFocus)
        self.split_mode_btn.clicked.connect(lambda: self.set_arrangement("split"))
        self.tabs_mode_btn = QPushButton("Tabbed")
        self.tabs_mode_btn.setCheckable(True)
        self.tabs_mode_btn.setFocusPolicy(Qt.NoFocus)
        self.tabs_mode_btn.clicked.connect(lambda: self.set_arrangement("tabs"))
        self.dock_all_btn = QPushButton("Dock All Back")
        self.dock_all_btn.setFocusPolicy(Qt.NoFocus)
        self.dock_all_btn.clicked.connect(lambda: self._on_dock_all() if self._on_dock_all else None)
        bar_lay.addWidget(self.split_mode_btn)
        bar_lay.addWidget(self.tabs_mode_btn)
        bar_lay.addWidget(self.dock_all_btn)
        lay.addWidget(bar)

        self.split_view = QSplitter(Qt.Horizontal)
        self.tab_view = QTabWidget()
        self.tab_view.setUsesScrollButtons(True)
        self.tab_view.setElideMode(Qt.ElideRight)
        lay.addWidget(self.split_view, 1)
        lay.addWidget(self.tab_view, 1)
        self._sync_arr_buttons()

    def _sync_arr_buttons(self):
        self.split_mode_btn.setChecked(self.arrangement == "split")
        self.tabs_mode_btn.setChecked(self.arrangement == "tabs")

    def detach_all(self):
        while self.tab_view.count() > 0:
            w = self.tab_view.widget(0)
            self.tab_view.removeTab(0)
            if w is not None:
                w.setParent(self._holder)
        while self.split_view.count() > 0:
            w = self.split_view.widget(0)
            if w is not None:
                w.setParent(self._holder)
        self._panels = []

    def set_panels(self, panels):
        self.detach_all()
        self._panels = list(panels)
        self._mount_panels()

    def _mount_panels(self):
        use_tabs = (self.arrangement == "tabs")
        self.split_view.setVisible(not use_tabs)
        self.tab_view.setVisible(use_tabs)
        if use_tabs:
            for _key, title, w in self._panels:
                w.setVisible(True)
                self.tab_view.addTab(w, _qt_amp(title))
        else:
            for i, (_key, _title, w) in enumerate(self._panels):
                self.split_view.addWidget(w)
                self.split_view.setStretchFactor(i, 1)
                w.setVisible(True)
        self._sync_arr_buttons()

    def set_arrangement(self, arr, notify=True):
        if arr not in ("split", "tabs"):
            return
        if self.arrangement == arr and (self.split_view.count() > 0 or self.tab_view.count() > 0 or not self._panels):
            self._sync_arr_buttons()
            return
        self.arrangement = arr
        saved = list(self._panels)
        self.detach_all()
        self._panels = saved
        self._mount_panels()
        if notify and self._on_arrangement_changed:
            self._on_arrangement_changed(arr)

    def closeEvent(self, event):
        if self._on_save_geometry:
            self._on_save_geometry()
        if not self._closing_for_app_exit and self._on_dock_all:
            event.ignore()
            self._on_dock_all()
            return
        event.accept()


class GoalsDialog(QDialog):
    """Dialog for daily/weekly/project word goals and writing days per week."""

    def __init__(self, parent, daily_goal=500, weekly_goal=2500, book_goal=100000, writing_days=5, streak_min_words=50, grace_days_per_week=0, finish_date="", current_book_words=0):
        super().__init__(parent)
        self.setWindowTitle("Word Goals & Schedule")
        self.resize(460, 380)
        self._syncing = False
        self._current_book_words = max(0, int(current_book_words or 0))

        lay = QVBoxLayout(self)
        form = QFormLayout()

        self.days_spin = QSpinBox()
        self.days_spin.setRange(1, 7)
        self.days_spin.setSuffix(" days/week")
        self.days_spin.setValue(max(1, min(7, int(writing_days))))
        form.addRow("Writing Schedule:", self.days_spin)

        self.daily_spin = QSpinBox()
        self.daily_spin.setRange(0, 100000)
        self.daily_spin.setSingleStep(100)
        self.daily_spin.setSuffix(" words")
        self.daily_spin.setValue(max(0, int(daily_goal)))
        form.addRow("Daily Goal:", self.daily_spin)

        self.sync_chk = QCheckBox("Auto-calculate weekly goal (daily × days)")
        self.sync_chk.setChecked(int(weekly_goal) == int(daily_goal) * max(1, min(7, int(writing_days))))
        form.addRow("", self.sync_chk)

        self.weekly_spin = QSpinBox()
        self.weekly_spin.setRange(0, 500000)
        self.weekly_spin.setSingleStep(500)
        self.weekly_spin.setSuffix(" words")
        self.weekly_spin.setValue(max(0, int(weekly_goal)))
        form.addRow("Weekly Goal:", self.weekly_spin)

        self.book_spin = QSpinBox()
        self.book_spin.setRange(0, 2000000)
        self.book_spin.setSingleStep(5000)
        self.book_spin.setSuffix(" words")
        self.book_spin.setValue(max(0, int(book_goal)))
        form.addRow("Project Goal:", self.book_spin)

        self.streak_min_spin = QSpinBox()
        self.streak_min_spin.setRange(1, 5000)
        self.streak_min_spin.setSingleStep(25)
        self.streak_min_spin.setSuffix(" words/day")
        self.streak_min_spin.setToolTip(
            "Minimum combined words written across all Quire projects for a day to count toward your streak."
        )
        self.streak_min_spin.setValue(max(1, int(streak_min_words)))
        form.addRow("Streak Day Minimum:", self.streak_min_spin)

        self.grace_days_spin = QSpinBox()
        self.grace_days_spin.setRange(0, 2)
        self.grace_days_spin.setSuffix(" days/week")
        self.grace_days_spin.setToolTip(
            "Allow 1 or 2 missed days per week without resetting your streak to zero."
        )
        self.grace_days_spin.setValue(max(0, min(2, int(grace_days_per_week or 0))))
        form.addRow("Streak Grace Days:", self.grace_days_spin)

        fd_row = QHBoxLayout()
        fd_row.setContentsMargins(0, 0, 0, 0)
        self.finish_date_chk = QCheckBox("Finish by")
        self.finish_date_edit = QDateEdit()
        self.finish_date_edit.setCalendarPopup(True)
        self.finish_date_edit.setDisplayFormat("yyyy-MM-dd")
        parsed_fd = QDate.fromString((finish_date or "").strip(), "yyyy-MM-dd")
        if parsed_fd.isValid():
            self.finish_date_chk.setChecked(True)
            self.finish_date_edit.setDate(parsed_fd)
        else:
            self.finish_date_chk.setChecked(False)
            self.finish_date_edit.setDate(QDate.currentDate().addDays(60))
        self.finish_date_edit.setEnabled(self.finish_date_chk.isChecked())
        self.finish_date_chk.toggled.connect(self.finish_date_edit.setEnabled)
        self.finish_date_chk.toggled.connect(self._update_summary)
        self.finish_date_edit.dateChanged.connect(self._update_summary)
        fd_row.addWidget(self.finish_date_chk)
        fd_row.addWidget(self.finish_date_edit, 1)
        form.addRow("Target Finish Date:", fd_row)

        lay.addLayout(form)

        self.summary_lbl = QLabel("")
        self.summary_lbl.setWordWrap(True)
        lay.addWidget(self.summary_lbl)
        lay.addStretch(1)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Save Goals")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self.accept)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(save_btn)
        lay.addLayout(btn_row)

        self.days_spin.valueChanged.connect(self._on_rate_changed)
        self.daily_spin.valueChanged.connect(self._on_rate_changed)
        self.weekly_spin.valueChanged.connect(self._on_weekly_changed)
        self.book_spin.valueChanged.connect(self._update_summary)
        self.sync_chk.toggled.connect(self._on_sync_toggled)
        self._update_summary()

    def _on_rate_changed(self):
        if self.sync_chk.isChecked():
            self._syncing = True
            self.weekly_spin.setValue(self.daily_spin.value() * self.days_spin.value())
            self._syncing = False
        self._update_summary()

    def _on_weekly_changed(self):
        if not self._syncing and self.sync_chk.isChecked():
            self.sync_chk.setChecked(False)
        self._update_summary()

    def _on_sync_toggled(self, checked):
        if checked:
            self._on_rate_changed()

    def get_finish_date(self):
        if self.finish_date_chk.isChecked():
            return self.finish_date_edit.date().toString("yyyy-MM-dd")
        return ""

    def _update_summary(self):
        days = self.days_spin.value()
        weekly = self.weekly_spin.value()
        daily = self.daily_spin.value()
        book = self.book_spin.value()
        per_day = int(round(weekly / days)) if weekly > 0 else daily
        txt = f"Plan: {days} day(s)/week at ~{per_day:,} words/writing day ({weekly:,} words/week)."
        if self.finish_date_chk.isChecked() and book > 0:
            qtarget = self.finish_date_edit.date()
            days_left = QDate.currentDate().daysTo(qtarget)
            remaining = max(0, book - self._current_book_words)
            if remaining == 0:
                txt += f" Target finish date ({qtarget.toString('yyyy-MM-dd')}): project goal reached."
            elif days_left <= 0:
                txt += f" Target date ({qtarget.toString('yyyy-MM-dd')}) has passed ({remaining:,} words left)."
            else:
                wd_left = max(1, int(round(days_left * days / 7.0)))
                wpwd = (remaining + wd_left - 1) // wd_left
                txt += (
                    f" To finish by {qtarget.toString('yyyy-MM-dd')}: "
                    f"{wpwd:,} words/writing day ({wd_left} writing day(s) left, {remaining:,} words left)."
                )
        elif weekly > 0 and book > 0:
            weeks = (book + weekly - 1) // weekly
            txt += f" Full goal takes ~{weeks:,} week(s) from zero."
        self.summary_lbl.setText(txt)

    def get_values(self):
        return (
            int(self.daily_spin.value()),
            int(self.weekly_spin.value()),
            int(self.book_spin.value()),
            int(self.days_spin.value()),
            int(self.streak_min_spin.value()),
        )

    def get_grace_days(self):
        return int(self.grace_days_spin.value())


