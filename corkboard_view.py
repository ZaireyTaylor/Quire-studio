import os

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QScrollArea, QSizePolicy, QTextEdit, QVBoxLayout, QWidget,
)

from formatting import strip_inline_markers
from modes import get_mode_cfg
from tracker import count_words


def _first_preview_line(full_path):
    try:
        with open(full_path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                s = strip_inline_markers(line).strip()
                if not s or s.startswith(("#", "---", "***", "```")):
                    continue
                return s[:160]
    except OSError:
        pass
    return ""


class CorkboardWidget(QWidget):
    """Bird's-eye index-card corkboard showing synopsis, stage, folder, and word count."""

    def __init__(self, parent=None, on_open_file=None, on_close=None, on_order_changed=None, on_create_first=None):
        super().__init__(parent)
        self.setMinimumWidth(0)
        self._on_open_file = on_open_file
        self._on_close = on_close
        self._on_order_changed = on_order_changed
        self._on_create_first = on_create_first
        self._tracker = None
        self._root_folder = None
        self._theme = None
        self._app_mode = "book"
        self._cards = []

        root_lay = QVBoxLayout(self)
        root_lay.setContentsMargins(8, 6, 8, 6)
        root_lay.setSpacing(6)

        bar = QHBoxLayout()
        bar.setSpacing(6)
        title_lbl = QLabel("<b>Corkboard</b>")
        bar.addWidget(title_lbl)

        self.folder_cb = QComboBox()
        self.folder_cb.setMinimumWidth(0)
        self.folder_cb.addItem("All Folders", "")
        self.folder_cb.currentIndexChanged.connect(self._render_cards)
        bar.addWidget(self.folder_cb)

        self.stage_cb = QComboBox()
        self.stage_cb.setMinimumWidth(0)
        self.stage_cb.addItem("All Stages", "")
        self.stage_cb.currentIndexChanged.connect(self._render_cards)
        bar.addWidget(self.stage_cb)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Filter cards...")
        self.search_edit.setMinimumWidth(0)
        self.search_edit.textChanged.connect(self._render_cards)
        bar.addWidget(self.search_edit, 1)

        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self.reload)
        bar.addWidget(refresh_btn)

        if on_close is not None:
            back_btn = QPushButton("Back to Editor")
            back_btn.clicked.connect(on_close)
            bar.addWidget(back_btn)
        root_lay.addLayout(bar)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setMinimumWidth(0)
        self._grid_host = QWidget()
        self._grid_lay = QGridLayout(self._grid_host)
        self._grid_lay.setContentsMargins(4, 4, 4, 4)
        self._grid_lay.setSpacing(10)
        self.scroll.setWidget(self._grid_host)
        root_lay.addWidget(self.scroll, 1)

        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.setInterval(120)
        self._resize_timer.timeout.connect(self._render_cards)

    def load_project(self, tracker, theme=None, app_mode="book"):
        self._tracker = tracker
        self._root_folder = tracker.root_folder if tracker else None
        self._theme = theme
        self._app_mode = app_mode
        self.reload()

    def reload(self):
        self._cards = []
        folders = set()
        if self._tracker and self._root_folder and os.path.isdir(self._root_folder):
            rels = []
            for dp, dns, fns in os.walk(self._root_folder):
                dns[:] = sorted([d for d in dns if not d.startswith(".")])
                for fn in sorted(fns):
                    if fn.lower().endswith(".md") and not fn.startswith(".") and fn != "worldbuilding_notes.md":
                        rel_p = os.path.relpath(os.path.join(dp, fn), self._root_folder)
                        if not self._tracker.is_ignored(rel_p):
                            rels.append(rel_p)
            for rel_p in self._tracker.get_ordered_chapters(rels):
                full_p = os.path.join(self._root_folder, rel_p)
                rel_dir = os.path.dirname(rel_p) or "."
                if rel_dir != ".":
                    folders.add(rel_dir)
                wc = self._tracker.data.get("file_totals", {}).get(rel_p)
                if wc is None:
                    try:
                        with open(full_p, "r", encoding="utf-8", errors="replace") as f:
                            wc = count_words(f.read(), exclude_references=(self._app_mode in ("uni", "research")), exclude_cover=(self._app_mode in ("uni", "research")))
                    except OSError:
                        wc = 0
                syn = self._tracker.get_synopsis(rel_p)
                placeholder = _first_preview_line(full_p)
                self._cards.append({
                    "rel_path": rel_p,
                    "title": os.path.splitext(os.path.basename(rel_p))[0],
                    "folder": rel_dir,
                    "stage": self._tracker.get_status(rel_p),
                    "words": int(wc),
                    "synopsis": syn,
                    "placeholder": placeholder or "Short synopsis for this scene/section...",
                })

        prev_folder = self.folder_cb.currentData()
        self.folder_cb.blockSignals(True)
        self.folder_cb.clear()
        self.folder_cb.addItem("All Folders", "")
        for fdir in sorted(folders):
            self.folder_cb.addItem(fdir, fdir)
        idx = self.folder_cb.findData(prev_folder)
        if idx != -1:
            self.folder_cb.setCurrentIndex(idx)
        self.folder_cb.blockSignals(False)

        prev_stage = self.stage_cb.currentData()
        self.stage_cb.blockSignals(True)
        self.stage_cb.clear()
        self.stage_cb.addItem("All Stages", "")
        for st in get_mode_cfg(self._app_mode).get("stages", []):
            self.stage_cb.addItem(st, st)
        s_idx = self.stage_cb.findData(prev_stage)
        if s_idx != -1:
            self.stage_cb.setCurrentIndex(s_idx)
        self.stage_cb.blockSignals(False)
        self._render_cards()

    def _clear_grid(self):
        while self._grid_lay.count():
            item = self._grid_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _column_count(self):
        w = max(self.width(), self.scroll.viewport().width())
        if w >= 880:
            return 3
        if w >= 540:
            return 2
        return 1

    def move_card(self, rel_p, delta):
        order = [c["rel_path"] for c in self._cards]
        if rel_p not in order:
            return False
        idx = order.index(rel_p)
        target = idx + int(delta)
        if target < 0 or target >= len(order):
            return False
        order[idx], order[target] = order[target], order[idx]
        self._cards[idx], self._cards[target] = self._cards[target], self._cards[idx]
        if self._tracker:
            self._tracker.set_chapter_order(order)
        if self._on_order_changed is not None:
            self._on_order_changed()
        self._render_cards()
        return True

    def _render_cards(self):
        self._clear_grid()
        folder_filter = self.folder_cb.currentData() or ""
        stage_filter = self.stage_cb.currentData() or ""
        q = self.search_edit.text().strip().lower()
        shown = []
        for c in self._cards:
            if folder_filter and c["folder"] != folder_filter and not c["folder"].startswith(folder_filter + os.sep):
                continue
            if stage_filter and c["stage"] != stage_filter:
                continue
            if q:
                hay = f"{c['title']} {c['folder']} {c['stage']} {c['synopsis']} {c['placeholder']}".lower()
                if q not in hay:
                    continue
            shown.append(c)

        if not shown:
            empty_wrap = QWidget()
            el = QVBoxLayout(empty_wrap)
            el.setAlignment(Qt.AlignCenter)
            msg = "No documents in this project yet." if not self._cards else "No matching documents to display."
            empty = QLabel(msg)
            empty.setAlignment(Qt.AlignCenter)
            el.addWidget(empty)
            if not self._cards and self._on_create_first is not None:
                create_btn = QPushButton("+ Create First Document")
                create_btn.setMaximumWidth(210)
                create_btn.clicked.connect(self._on_create_first)
                el.addWidget(create_btn, 0, Qt.AlignHCenter)
            self._grid_lay.addWidget(empty_wrap, 0, 0)
            return

        t = self._theme or {}
        card_bg = t.get("bg_editor", "#1e1e2e")
        border_c = t.get("border", "#45475a")
        text_c = t.get("text", "#cdd6f4")
        muted_c = t.get("muted", "#6c7086")
        stages_map = t.get("stages", {})

        cols = self._column_count()
        for idx, info in enumerate(shown):
            card = QFrame()
            card.setFrameShape(QFrame.StyledPanel)
            card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            card.setMinimumHeight(148)
            card.setStyleSheet(
                f"QFrame {{ background: {card_bg}; border: 1px solid {border_c}; border-radius: 6px; }}"
                f"QLabel {{ border: none; background: transparent; color: {text_c}; }}"
                f"QTextEdit {{ border: 1px solid {border_c}; border-radius: 4px; background: transparent; color: {text_c}; }}"
            )
            cl = QVBoxLayout(card)
            cl.setContentsMargins(10, 8, 10, 8)
            cl.setSpacing(4)

            hdr = QHBoxLayout()
            hdr.setSpacing(6)
            ttl = QLabel(f"<b>{info['title']}</b>")
            ttl.setWordWrap(False)
            ttl.setFont(QFont("Sans", 10))
            hdr.addWidget(ttl, 1)
            rel_p = info["rel_path"]
            left_mv = QPushButton("◀")
            left_mv.setFixedWidth(22)
            left_mv.setStyleSheet("padding: 0px;")
            left_mv.setToolTip("Move card earlier")
            left_mv.clicked.connect(lambda checked=False, r=rel_p: self.move_card(r, -1))
            right_mv = QPushButton("▶")
            right_mv.setFixedWidth(22)
            right_mv.setStyleSheet("padding: 0px;")
            right_mv.setToolTip("Move card later")
            right_mv.clicked.connect(lambda checked=False, r=rel_p: self.move_card(r, 1))
            hdr.addWidget(left_mv)
            hdr.addWidget(right_mv)
            open_btn = QPushButton("Open")
            open_btn.setMaximumWidth(56)
            open_btn.clicked.connect(lambda checked=False, r=rel_p: self._on_open_file(r) if self._on_open_file else None)
            hdr.addWidget(open_btn)
            cl.addLayout(hdr)

            stage_color = stages_map.get(info["stage"], muted_c)
            meta = QLabel(
                f"<span style='color:{muted_c};'>{info['folder']}</span>  ·  "
                f"<span style='color:{stage_color}; font-weight:bold;'>{info['stage']}</span>  ·  "
                f"{info['words']:,} words"
            )
            meta.setFont(QFont("Sans", 8))
            cl.addWidget(meta)

            syn_ed = QTextEdit()
            syn_ed.setFont(QFont("Sans", 9))
            syn_ed.setFixedHeight(76)
            syn_ed.setPlaceholderText(info["placeholder"])
            syn_ed.setPlainText(info["synopsis"])
            syn_ed.textChanged.connect(lambda r=rel_p, ed=syn_ed, entry=info: self._on_synopsis_changed(r, ed, entry))
            cl.addWidget(syn_ed)

            self._grid_lay.addWidget(card, idx // cols, idx % cols)

        self._grid_lay.setRowStretch((len(shown) // cols) + 1, 1)

    def _on_synopsis_changed(self, rel_p, editor, entry):
        txt = editor.toPlainText()
        entry["synopsis"] = txt
        if self._tracker:
            self._tracker.set_synopsis(rel_p, txt)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._resize_timer.start()
