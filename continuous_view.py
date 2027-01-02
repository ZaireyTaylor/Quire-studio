import os
import shutil

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
    QMessageBox, QPushButton, QScrollArea, QSizePolicy, QTextEdit,
    QVBoxLayout, QWidget,
)

from checker import SpellHighlighter
from edition import atomic_write_text, read_text_file
from feature_pack import decrypt_text, encrypt_text, is_encrypted_text
from inline_images import MarkdownImageTextEdit, save_qimage_to_project
from studio_tools import create_chapter_snapshot, has_auto_snapshot_for_day, maybe_create_daily_auto_snapshot
from tracker import count_words


class _AutoHeightTextEdit(MarkdownImageTextEdit):
    """Borderless QTextEdit that grows vertically to fit its entire document."""

    focused = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.NoFrame)
        self.setAcceptRichText(False)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.document().setDocumentMargin(8)
        self.document().documentLayout().documentSizeChanged.connect(self._sync_height)
        self._sync_height()

    def _sync_height(self, _size=None):
        doc_h = self.document().documentLayout().documentSize().height()
        target = max(96, int(doc_h) + 28)
        if self.height() != target or self.minimumHeight() != target:
            self.setFixedHeight(target)
            self.updateGeometry()
            parent = self.parentWidget()
            if parent is not None:
                if hasattr(parent, "_sync_block_height"):
                    parent._sync_block_height()
                else:
                    parent.updateGeometry()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._sync_height()

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.focused.emit()


class _SectionBlock(QFrame):
    """Editable block representing a single .md file inside ContinuousViewWidget."""

    section_focused = Signal(str)
    section_saved = Signal(str, int)
    open_solo_requested = Signal(str)
    external_conflict = Signal(str)

    def __init__(
        self,
        root_folder,
        rel_p,
        tracker=None,
        theme=None,
        app_mode="book",
        show_folder_prefix=True,
        editor_font=None,
        spellcheck_enabled=True,
        session_passphrases=None,
        inline_images_enabled=True,
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("ContinuousSectionBlock")
        self.root_folder = root_folder
        self.rel_p = rel_p.replace("\\", "/")
        self.full_path = os.path.join(root_folder, rel_p)
        self._tracker = tracker
        self._theme = dict(theme or {})
        self._app_mode = app_mode
        self._show_folder_prefix = show_folder_prefix
        self._editor_font = editor_font
        self._spellcheck_enabled = bool(spellcheck_enabled)
        self._inline_images_enabled = bool(inline_images_enabled)
        self._session_passphrases = session_passphrases if session_passphrases is not None else {}
        self._dirty = False
        self._loading = False
        self._locked = False
        self._passphrase = None
        self._disk_mtime = None
        self.editor = None
        self._highlighter = None
        self._locked_bar = None

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(1200)
        self._save_timer.timeout.connect(self.save_if_dirty)

        self._root_lay = QVBoxLayout(self)
        self._root_lay.setContentsMargins(1, 1, 1, 1)
        self._root_lay.setSpacing(0)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        # Slim header bar
        self.header = QFrame()
        self.header.setObjectName("ContinuousSectionHeader")
        self.header.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.header.setFixedHeight(34)
        hdr_lay = QHBoxLayout(self.header)
        hdr_lay.setContentsMargins(12, 6, 10, 6)
        hdr_lay.setSpacing(8)

        title = self._display_title()
        self.title_lbl = QLabel(f"<b>{title}</b>")
        self.title_lbl.setMinimumWidth(0)
        hdr_lay.addWidget(self.title_lbl, 1)

        self.dirty_lbl = QLabel("●")
        self.dirty_lbl.setToolTip("Unsaved changes")
        self.dirty_lbl.setVisible(False)
        hdr_lay.addWidget(self.dirty_lbl)

        self.wc_lbl = QLabel("0 w")
        hdr_lay.addWidget(self.wc_lbl)

        self.stage_lbl = QLabel("")
        self.stage_lbl.setVisible(False)
        hdr_lay.addWidget(self.stage_lbl)

        self.solo_btn = QPushButton("Open Solo")
        self.solo_btn.setFocusPolicy(Qt.NoFocus)
        self.solo_btn.setToolTip(f"Open {self.rel_p} alone in the main editor")
        self.solo_btn.clicked.connect(lambda: self.open_solo_requested.emit(self.rel_p))
        hdr_lay.addWidget(self.solo_btn)

        self._root_lay.addWidget(self.header)

        self._body_lay = QVBoxLayout()
        self._body_lay.setContentsMargins(0, 0, 0, 0)
        self._root_lay.addLayout(self._body_lay)

        self._load_from_disk()
        self.apply_theme(self._theme)

    def _display_title(self):
        stem = os.path.splitext(os.path.basename(self.rel_p))[0]
        if self._show_folder_prefix:
            parent_dir = os.path.dirname(self.rel_p)
            if parent_dir and parent_dir != ".":
                return f"{parent_dir} / {stem}"
        return stem

    def _read_raw_disk(self):
        try:
            self._disk_mtime = os.stat(self.full_path).st_mtime_ns
            return read_text_file(self.full_path)
        except OSError:
            self._disk_mtime = None
            return ""

    def _changed_on_disk(self):
        if self._disk_mtime is None:
            return False
        try:
            return os.stat(self.full_path).st_mtime_ns != self._disk_mtime
        except OSError:
            return False

    def reload_if_changed(self):
        """Pick up an outside edit when this section has no unsaved changes."""
        if self._dirty or not self._changed_on_disk():
            return False
        self._load_from_disk()
        self.apply_theme(self._theme)
        return True

    def _note_unlocked_words(self, text):
        # The locked file's stored count may be stale; unlocking is not writing
        if self._tracker is not None:
            self._tracker.data.setdefault("file_totals", {})[self.rel_p] = count_words(
                text,
                exclude_references=(self._app_mode in ("uni", "research")),
                exclude_cover=(self._app_mode in ("uni", "research")),
            )

    def _load_from_disk(self):
        self._passphrase = None
        raw = self._read_raw_disk()
        if is_encrypted_text(raw):
            pw = self._session_passphrases.get(self.rel_p)
            if pw:
                try:
                    text = decrypt_text(raw, pw)
                    self._passphrase = pw
                    self._note_unlocked_words(text)
                    self._mount_editor(text)
                    return
                except Exception:
                    pass
            self._mount_locked_card()
            return
        self._mount_editor(raw)

    def _clear_body(self):
        while self._body_lay.count():
            item = self._body_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self.editor = None
        self._highlighter = None
        self._locked_bar = None

    def _mount_locked_card(self):
        self._clear_body()
        self._locked = True
        bar = QFrame()
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(14, 16, 14, 16)
        lay.setSpacing(10)
        lbl = QLabel("🔒 <b>Encrypted file</b> — unlock to edit inside Continuous View.")
        lbl.setWordWrap(True)
        lay.addWidget(lbl, 1)
        unlock_btn = QPushButton("Unlock...")
        unlock_btn.setFocusPolicy(Qt.NoFocus)
        unlock_btn.clicked.connect(self._prompt_unlock)
        lay.addWidget(unlock_btn)
        self._body_lay.addWidget(bar)
        self._locked_bar = bar
        self.wc_lbl.setText("Locked")
        self._update_stage_badge()
        self._sync_block_height()

    def _prompt_unlock(self):
        pw, ok = QInputDialog.getText(
            self, "Unlock Encrypted File",
            f"Passphrase for '{os.path.basename(self.rel_p)}':",
            QLineEdit.Password,
        )
        if not ok or not pw:
            return
        if not self._unlock_with_passphrase(pw):
            QMessageBox.warning(self, "Unlock Failed", "Incorrect passphrase or corrupted encrypted file.")

    def _unlock_with_passphrase(self, passphrase):
        raw = self._read_raw_disk()
        if not is_encrypted_text(raw):
            self._mount_editor(raw)
            return True
        try:
            text = decrypt_text(raw, passphrase)
        except Exception:
            return False
        self._session_passphrases[self.rel_p] = passphrase
        self._passphrase = passphrase
        self._note_unlocked_words(text)
        self._mount_editor(text)
        self.apply_theme(self._theme)
        self.section_focused.emit(self.rel_p)
        return True

    def _mount_editor(self, text):
        self._clear_body()
        self._locked = False
        ed = _AutoHeightTextEdit()
        ed.set_image_context(base_dir=os.path.dirname(self.full_path), root_folder=self.root_folder)
        ed.set_inline_images_enabled(self._inline_images_enabled)
        ed.set_image_paste_handlers(
            paste_image_cb=self._insert_pasted_qimage,
            paste_file_cb=self._insert_pasted_file,
        )
        ed.inline_margins_needed.connect(self._sync_inline_margins)
        if self._editor_font is not None:
            ed.setFont(QFont(self._editor_font))
        else:
            ed.setFont(QFont("Sans", 11))
        self._loading = True
        ed.setPlainText(text)
        ed.sync_inline_image_margins()
        self._loading = False
        ed.textChanged.connect(self._on_text_changed)
        ed.focused.connect(lambda: self.section_focused.emit(self.rel_p))
        self._body_lay.addWidget(ed)
        self.editor = ed
        if self._spellcheck_enabled:
            self._highlighter = SpellHighlighter(
                ed.document(),
                muted_color=self._theme.get("muted", "#6c7086"),
                bg_color=self._theme.get("bg_editor", self._theme.get("bg_panel", "#1e1e2e")),
            )
        wc = count_words(
            text,
            exclude_references=(self._app_mode in ("uni", "research")),
            exclude_cover=(self._app_mode in ("uni", "research")),
        )
        self.wc_lbl.setText(f"{wc:,} w")
        self._update_stage_badge()
        ed._sync_height()
        self._sync_block_height()

    def _sync_inline_margins(self):
        if self.editor is None:
            return
        prev = self._loading
        self._loading = True
        try:
            self.editor.sync_inline_image_margins()
        finally:
            self._loading = prev
        self.editor._sync_height()
        self._sync_block_height()

    def set_inline_images_enabled(self, enabled):
        self._inline_images_enabled = bool(enabled)
        if self.editor is not None:
            self.editor.set_inline_images_enabled(self._inline_images_enabled)
            self._sync_inline_margins()

    def _insert_pasted_qimage(self, qimage):
        if self.editor is None or qimage is None or qimage.isNull():
            return None
        dst_path, rel_link = save_qimage_to_project(
            qimage, self.root_folder, base_dir=os.path.dirname(self.full_path)
        )
        if not dst_path:
            return None
        self.editor.textCursor().insertText(f"![Pasted image]({rel_link})")
        self._sync_inline_margins()
        self.editor.viewport().update()
        return dst_path

    def _insert_pasted_file(self, src_path):
        if self.editor is None or not src_path or not os.path.isfile(src_path):
            return None
        img_dir = os.path.join(self.root_folder, "images")
        os.makedirs(img_dir, exist_ok=True)
        fname = os.path.basename(src_path)
        dst_path = os.path.join(img_dir, fname)
        if os.path.abspath(src_path) != os.path.abspath(dst_path):
            stem, ext = os.path.splitext(fname)
            n = 2
            while os.path.exists(dst_path):
                dst_path = os.path.join(img_dir, f"{stem}_{n}{ext}")
                n += 1
            shutil.copy2(src_path, dst_path)
        rel_link = os.path.relpath(dst_path, os.path.dirname(self.full_path)).replace("\\", "/")
        alt = os.path.splitext(os.path.basename(dst_path))[0].replace("_", " ").replace("-", " ")
        self.editor.textCursor().insertText(f"![{alt}]({rel_link})")
        self._sync_inline_margins()
        self.editor.viewport().update()
        return dst_path

    def _sync_block_height(self):
        hdr_h = max(32, self.header.sizeHint().height())
        if self.editor is not None:
            body_h = self.editor.height()
        elif self._locked_bar is not None:
            body_h = max(56, self._locked_bar.sizeHint().height())
        else:
            body_h = 56
        total_h = hdr_h + body_h + 2
        if self.minimumHeight() != total_h or self.maximumHeight() != total_h:
            self.setFixedHeight(total_h)
            self.updateGeometry()
            if self.parentWidget() is not None:
                self.parentWidget().updateGeometry()

    def _update_stage_badge(self):
        stage = ""
        if self._tracker is not None:
            try:
                stage = self._tracker.get_status(self.rel_p) or ""
            except Exception:
                stage = ""
        if not stage:
            self.stage_lbl.setVisible(False)
            return
        stages_map = self._theme.get("stages") or {}
        color = stages_map.get(stage, self._theme.get("accent", "#89b4fa"))
        self.stage_lbl.setText(stage)
        self.stage_lbl.setStyleSheet(
            f"QLabel {{ background: {color}; color: #11111b; border-radius: 4px; "
            f"padding: 1px 6px; font-size: 10px; font-weight: bold; }}"
        )
        self.stage_lbl.setVisible(True)

    def _on_text_changed(self):
        if self._loading or self.editor is None:
            return
        self._dirty = True
        self.dirty_lbl.setVisible(True)
        txt = self.editor.toPlainText()
        if "![" in txt or getattr(self.editor, "_has_inline_image_margins", False):
            self._sync_inline_margins()
        wc = count_words(
            txt,
            exclude_references=(self._app_mode in ("uni", "research")),
            exclude_cover=(self._app_mode in ("uni", "research")),
        )
        self.wc_lbl.setText(f"{wc:,} w")
        self._save_timer.start()

    def is_dirty(self):
        return bool(self._dirty and self.editor is not None)

    def current_word_count(self):
        if self._locked or self.editor is None:
            if self._tracker is not None:
                return int(self._tracker.data.get("file_totals", {}).get(self.rel_p, 0) or 0)
            return 0
        return count_words(
            self.editor.toPlainText(),
            exclude_references=(self._app_mode in ("uni", "research")),
            exclude_cover=(self._app_mode in ("uni", "research")),
        )

    def save_if_dirty(self):
        self._save_timer.stop()
        if not self._dirty or self.editor is None:
            return False
        text = self.editor.toPlainText()
        out_text = text
        pw = self._session_passphrases.get(self.rel_p) or self._passphrase
        if pw:
            out_text = encrypt_text(text, pw)
        conflict = self._changed_on_disk()
        if conflict:
            # Keep the other version as a snapshot before writing ours
            create_chapter_snapshot(
                self.root_folder, self.rel_p, read_text_file(self.full_path), label="changed_outside_quire",
            )
        elif os.path.isfile(self.full_path) and not has_auto_snapshot_for_day(self.root_folder, self.rel_p):
            prior_raw = read_text_file(self.full_path)
            maybe_create_daily_auto_snapshot(self.root_folder, self.rel_p, prior_raw, passphrase=pw)
        atomic_write_text(self.full_path, out_text)
        try:
            self._disk_mtime = os.stat(self.full_path).st_mtime_ns
        except OSError:
            self._disk_mtime = None
        wc = count_words(
            text,
            exclude_references=(self._app_mode in ("uni", "research")),
            exclude_cover=(self._app_mode in ("uni", "research")),
        )
        self._dirty = False
        self.dirty_lbl.setVisible(False)
        self.wc_lbl.setText(f"{wc:,} w")
        if self._tracker is not None:
            self._tracker.update_chapter_words(self.rel_p, wc)
        self.section_saved.emit(self.rel_p, wc)
        if conflict:
            self.external_conflict.emit(self.rel_p)
        return True

    def apply_theme(self, theme):
        self._theme = dict(theme or {})
        bg_editor = self._theme.get("bg_editor", self._theme.get("bg_panel", "#1e1e2e"))
        bg_bar = self._theme.get("bg_bar", self._theme.get("bg_panel", "#181825"))
        border = self._theme.get("border", "#313244")
        text = self._theme.get("text", "#cdd6f4")
        muted = self._theme.get("muted", "#a6adc8")
        accent = self._theme.get("accent", "#f9e2af")
        btn = self._theme.get("btn", bg_bar)
        btn_hover = self._theme.get("btn_hover", border)

        self.setStyleSheet(
            f"QFrame#ContinuousSectionBlock {{ background: {bg_editor}; border: 1px solid {border}; border-radius: 6px; }}"
        )
        self.header.setStyleSheet(
            f"QFrame#ContinuousSectionHeader {{ background: {bg_bar}; border: none; "
            f"border-bottom: 1px solid {border}; border-top-left-radius: 6px; border-top-right-radius: 6px; }}"
        )
        self.title_lbl.setStyleSheet(f"color: {text}; font-size: 12px; border: none; background: transparent;")
        self.wc_lbl.setStyleSheet(f"color: {muted}; font-size: 11px; border: none; background: transparent;")
        self.dirty_lbl.setStyleSheet(f"color: {accent}; font-size: 11px; font-weight: bold; border: none; background: transparent;")
        self.solo_btn.setStyleSheet(
            f"QPushButton {{ background: {btn}; color: {text}; border: 1px solid {border}; "
            f"border-radius: 4px; padding: 2px 8px; font-size: 11px; }}"
            f"QPushButton:hover {{ background: {btn_hover}; border-color: {accent}; }}"
        )
        if self.editor is not None:
            self.editor.setStyleSheet(
                f"QTextEdit {{ background: {bg_editor}; color: {text}; border: none; "
                f"border-bottom-left-radius: 6px; border-bottom-right-radius: 6px; padding: 6px 10px; }}"
            )
            self.editor.set_inline_image_theme(border, bg_bar, muted)
            self._sync_inline_margins()
            if self._highlighter is not None:
                self._highlighter.muted_color = muted
                self._highlighter.bg_color = bg_editor
                prev_loading = self._loading
                self._loading = True
                try:
                    self._highlighter.rehighlight()
                finally:
                    self._loading = prev_loading
        if self._locked_bar is not None:
            self._locked_bar.setStyleSheet(
                f"QFrame {{ background: {bg_editor}; border: none; border-bottom-left-radius: 6px; border-bottom-right-radius: 6px; }} "
                f"QLabel {{ color: {muted}; border: none; background: transparent; }}"
            )
        self._update_stage_badge()


class ContinuousViewWidget(QWidget):
    """Editable multi-file Scrivenings view stacking chapter editors in one scroll."""

    def __init__(
        self,
        parent=None,
        on_open_solo=None,
        on_close=None,
        on_section_focused=None,
        on_section_saved=None,
        on_create_first=None,
        on_external_conflict=None,
    ):
        super().__init__(parent)
        self.setMinimumWidth(0)
        self._on_open_solo = on_open_solo
        self._on_close = on_close
        self._on_section_focused = on_section_focused
        self._on_section_saved = on_section_saved
        self._on_create_first = on_create_first
        self._on_external_conflict = on_external_conflict
        self._find_matches = []  # list of (block, start, end)
        self._find_idx = -1
        self._tracker = None
        self._theme = {}
        self._app_mode = "book"
        self._editor_font = None
        self._spellcheck_enabled = True
        self._inline_images_enabled = True
        self._session_passphrases = {}
        self._all_rels = []
        self._blocks = []
        self._blocks_by_rel = {}

        root_lay = QVBoxLayout(self)
        root_lay.setContentsMargins(8, 6, 8, 6)
        root_lay.setSpacing(6)

        bar = QHBoxLayout()
        bar.setSpacing(6)
        bar.addWidget(QLabel("<b>Continuous View</b>"))

        self.folder_cb = QComboBox()
        self.folder_cb.setMinimumWidth(0)
        self.folder_cb.addItem("All Folders", "")
        self.folder_cb.currentIndexChanged.connect(self._render_sections)
        bar.addWidget(self.folder_cb)

        self.summary_lbl = QLabel("0 sections • 0 words")
        self.summary_lbl.setMinimumWidth(0)
        bar.addWidget(self.summary_lbl, 1)

        self.save_all_btn = QPushButton("Save All")
        self.save_all_btn.setFocusPolicy(Qt.NoFocus)
        self.save_all_btn.clicked.connect(self.save_all)
        bar.addWidget(self.save_all_btn)

        refresh_btn = QPushButton("Refresh")
        refresh_btn.setFocusPolicy(Qt.NoFocus)
        refresh_btn.clicked.connect(self.reload)
        bar.addWidget(refresh_btn)

        if on_close is not None:
            back_btn = QPushButton("Back to Editor")
            back_btn.setFocusPolicy(Qt.NoFocus)
            back_btn.clicked.connect(on_close)
            bar.addWidget(back_btn)
        root_lay.addLayout(bar)

        self.find_bar = QWidget()
        self.find_bar.setVisible(False)
        f_lay = QHBoxLayout(self.find_bar)
        f_lay.setContentsMargins(2, 2, 2, 2)
        f_lay.setSpacing(4)
        f_lay.addWidget(QLabel("Find:"))
        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText("Find across all sections...")
        self.find_edit.textChanged.connect(self._on_find_text_changed)
        self.find_edit.returnPressed.connect(lambda: self.find_step(forward=True))
        f_lay.addWidget(self.find_edit, 1)
        self.find_cnt = QLabel("0 / 0")
        f_lay.addWidget(self.find_cnt)
        prev_btn = QPushButton("↑")
        prev_btn.setFixedWidth(26)
        prev_btn.setFocusPolicy(Qt.NoFocus)
        prev_btn.setStyleSheet("padding: 0px;")
        prev_btn.clicked.connect(lambda: self.find_step(forward=False))
        next_btn = QPushButton("↓")
        next_btn.setFixedWidth(26)
        next_btn.setFocusPolicy(Qt.NoFocus)
        next_btn.setStyleSheet("padding: 0px;")
        next_btn.clicked.connect(lambda: self.find_step(forward=True))
        close_btn = QPushButton("×")
        close_btn.setFixedWidth(24)
        close_btn.setFocusPolicy(Qt.NoFocus)
        close_btn.setStyleSheet("padding: 0px;")
        close_btn.clicked.connect(self.close_find)
        f_lay.addWidget(prev_btn)
        f_lay.addWidget(next_btn)
        f_lay.addWidget(close_btn)
        root_lay.addWidget(self.find_bar)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setMinimumWidth(0)

        outer = QWidget()
        outer_lay = QHBoxLayout(outer)
        outer_lay.setContentsMargins(12, 8, 12, 24)
        outer_lay.addStretch(1)

        self._col_host = QWidget()
        self._col_host.setMaximumWidth(860)
        self._col_host.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self._col_lay = QVBoxLayout(self._col_host)
        self._col_lay.setContentsMargins(0, 0, 0, 0)
        self._col_lay.setSpacing(14)

        outer_lay.addWidget(self._col_host, 10)
        outer_lay.addStretch(1)
        self.scroll.setWidget(outer)
        root_lay.addWidget(self.scroll, 1)

    def load_project(
        self,
        tracker,
        theme=None,
        app_mode="book",
        folder=None,
        editor_font=None,
        spellcheck_enabled=True,
        session_passphrases=None,
        inline_images_enabled=None,
    ):
        self.save_all()
        self._tracker = tracker
        if theme is not None:
            self._theme = dict(theme)
        self._app_mode = app_mode
        if editor_font is not None:
            self._editor_font = QFont(editor_font)
        self._spellcheck_enabled = bool(spellcheck_enabled)
        if inline_images_enabled is not None:
            self._inline_images_enabled = bool(inline_images_enabled)
        if session_passphrases is not None:
            self._session_passphrases = session_passphrases

        prev_folder = self.folder_cb.currentData() if folder is None else folder
        self._collect_files()

        folders = sorted({
            os.path.dirname(r).replace("\\", "/")
            for r in self._all_rels
            if os.path.dirname(r) and os.path.dirname(r) != "."
        })
        self.folder_cb.blockSignals(True)
        self.folder_cb.clear()
        self.folder_cb.addItem("All Folders", "")
        for fdir in folders:
            self.folder_cb.addItem(fdir, fdir)
        target_norm = (prev_folder or "").replace("\\", "/")
        if target_norm == ".":
            target_norm = ""
        idx = self.folder_cb.findData(target_norm)
        self.folder_cb.setCurrentIndex(idx if idx >= 0 else 0)
        self.folder_cb.blockSignals(False)

        self._render_sections()
        self.apply_theme(self._theme)

    def reload(self):
        if self._tracker is None:
            return
        self.load_project(
            self._tracker,
            theme=self._theme,
            app_mode=self._app_mode,
            folder=None,
            editor_font=self._editor_font,
            spellcheck_enabled=self._spellcheck_enabled,
            session_passphrases=self._session_passphrases,
            inline_images_enabled=self._inline_images_enabled,
        )

    def refresh_external(self):
        """Reload sections changed outside Quire that have no unsaved edits."""
        changed = [blk.rel_p for blk in list(self._blocks) if blk.reload_if_changed()]
        if changed:
            self._refresh_summary()
        return changed

    def sync_files(self):
        """Rebuild the sections after files were added, moved, renamed or removed."""
        before = list(self._all_rels)
        self._collect_files()
        if self._all_rels != before:
            self.reload()

    def close_project(self):
        self.save_all()
        self._clear_sections()
        self._all_rels = []
        self._tracker = None

    def _collect_files(self):
        self._all_rels = []
        if self._tracker is None:
            return
        root = self._tracker.root_folder
        if not root or not os.path.isdir(root):
            return
        found = []
        for dp, dns, fns in os.walk(root):
            dns[:] = sorted(d for d in dns if not d.startswith("."))
            for fn in sorted(fns):
                if fn.startswith(".") or not fn.lower().endswith(".md") or fn == "worldbuilding_notes.md":
                    continue
                full_p = os.path.join(dp, fn)
                rel_p = os.path.relpath(full_p, root).replace("\\", "/")
                if self._tracker.is_ignored(rel_p) or self._tracker.is_lecture_note(rel_p):
                    continue
                found.append(rel_p)
        self._all_rels = self._tracker.get_ordered_chapters(found)

    def _clear_sections(self):
        while self._col_lay.count():
            item = self._col_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self._blocks = []
        self._blocks_by_rel = {}

    def _render_sections(self):
        self.save_all()
        self._clear_sections()
        if self._tracker is None:
            self.summary_lbl.setText("0 sections • 0 words")
            return
        selected_folder = (self.folder_cb.currentData() or "").replace("\\", "/")
        if selected_folder:
            rels = [
                r for r in self._all_rels
                if os.path.dirname(r).replace("\\", "/") == selected_folder
            ]
        else:
            rels = list(self._all_rels)

        if not rels:
            empty_wrap = QWidget()
            el = QVBoxLayout(empty_wrap)
            el.setAlignment(Qt.AlignCenter)
            msg = "No Markdown files in this project yet." if not self._all_rels else "No Markdown files in this folder."
            empty = QLabel(msg)
            empty.setAlignment(Qt.AlignCenter)
            empty.setStyleSheet(f"color: {self._theme.get('muted', '#a6adc8')}; padding: 24px 12px 10px 12px;")
            el.addWidget(empty)
            if not self._all_rels and self._on_create_first is not None:
                c_btn = QPushButton("+ Create First Document")
                c_btn.setMaximumWidth(210)
                c_btn.clicked.connect(self._on_create_first)
                el.addWidget(c_btn, 0, Qt.AlignHCenter)
            self._col_lay.addWidget(empty_wrap)
            self._col_lay.addStretch(1)
            self.summary_lbl.setText("0 sections • 0 words")
            return

        show_prefix = not bool(selected_folder)
        for rel_p in rels:
            blk = _SectionBlock(
                self._tracker.root_folder,
                rel_p,
                tracker=self._tracker,
                theme=self._theme,
                app_mode=self._app_mode,
                show_folder_prefix=show_prefix,
                editor_font=self._editor_font,
                spellcheck_enabled=self._spellcheck_enabled,
                session_passphrases=self._session_passphrases,
                inline_images_enabled=self._inline_images_enabled,
            )
            blk.section_focused.connect(self._handle_section_focused)
            blk.section_saved.connect(self._handle_section_saved)
            blk.open_solo_requested.connect(self._handle_open_solo)
            if self._on_external_conflict is not None:
                blk.external_conflict.connect(self._on_external_conflict)
            self._col_lay.addWidget(blk)
            self._blocks.append(blk)
            self._blocks_by_rel[rel_p] = blk
        self._col_lay.addStretch(1)
        self._refresh_summary()

    def _refresh_summary(self):
        total = sum(b.current_word_count() for b in self._blocks)
        n = len(self._blocks)
        noun = "section" if n == 1 else "sections"
        self.summary_lbl.setText(f"{n} {noun} • {total:,} words")

    def _handle_section_focused(self, rel_p):
        if self._on_section_focused is not None:
            self._on_section_focused(rel_p)

    def _handle_section_saved(self, rel_p, wc):
        self._refresh_summary()
        if self._on_section_saved is not None:
            self._on_section_saved(rel_p, wc)

    def _handle_open_solo(self, rel_p):
        self.save_all()
        if self._on_open_solo is not None:
            self._on_open_solo(rel_p)

    def list_section_rels(self):
        return [b.rel_p for b in self._blocks]

    def set_folder(self, folder_rel):
        norm = (folder_rel or "").replace("\\", "/")
        if norm == ".":
            norm = ""
        idx = self.folder_cb.findData(norm)
        if idx >= 0:
            self.folder_cb.setCurrentIndex(idx)
            return True
        return False

    def scroll_to_rel(self, rel_p, line=0, col=0):
        norm = (rel_p or "").replace("\\", "/")
        blk = self._blocks_by_rel.get(norm)
        if blk is None:
            return False
        self.scroll.ensureWidgetVisible(blk, 0, 40)
        if blk.editor is not None:
            if line and int(line) > 0:
                doc = blk.editor.document()
                b_idx = max(0, min(max(0, doc.blockCount() - 1), int(line) - 1))
                t_blk = doc.findBlockByNumber(b_idx)
                if t_blk.isValid():
                    cur = QTextCursor(t_blk)
                    c_off = max(0, min(len(t_blk.text()), int(col or 0)))
                    if c_off > 0:
                        cur.movePosition(QTextCursor.Right, QTextCursor.MoveAnchor, c_off)
                    blk.editor.setTextCursor(cur)
                    blk.editor.ensureCursorVisible()
            blk.editor.setFocus()
        if self._on_section_focused is not None:
            self._on_section_focused(norm)
        return True

    def open_find(self):
        self.find_bar.setVisible(True)
        self.find_edit.setFocus()
        self.find_edit.selectAll()
        self._on_find_text_changed()

    def close_find(self):
        self.find_bar.setVisible(False)
        self._clear_find_highlights()

    def _clear_find_highlights(self):
        self._find_matches = []
        self._find_idx = -1
        for blk in self._blocks:
            if blk.editor is not None:
                blk.editor.setExtraSelections([])
        self.find_cnt.setText("0 / 0")

    def _on_find_text_changed(self):
        needle = self.find_edit.text()
        self._clear_find_highlights()
        if not needle:
            return
        matches = []
        for blk in self._blocks:
            if blk.editor is None:
                continue
            doc = blk.editor.document()
            pos = 0
            while len(matches) < 2000:
                cur = doc.find(needle, pos)
                if cur.isNull():
                    break
                s, e = cur.selectionStart(), cur.selectionEnd()
                if e <= s:
                    pos = max(pos + 1, e + 1)
                    continue
                matches.append((blk, s, e))
                pos = e
        self._find_matches = matches
        if not matches:
            self.find_cnt.setText("0 / 0")
            return
        self._select_find_idx(0)

    def _select_find_idx(self, idx):
        n = len(self._find_matches)
        if n == 0:
            self.find_cnt.setText("0 / 0")
            return False
        self._find_idx = idx % n
        target_blk, ts, te = self._find_matches[self._find_idx]
        acc = QColor(self._theme.get("accent", "#89b4fa"))
        inact_bg = QColor(acc)
        inact_bg.setAlpha(65)
        act_bg = QColor(acc)
        act_bg.setAlpha(180)
        act_fg = QColor(self._theme.get("bg_bar", "#11111b"))
        by_blk = {}
        for m_idx, (blk, s, e) in enumerate(self._find_matches):
            cur = QTextCursor(blk.editor.document())
            cur.setPosition(s)
            cur.setPosition(e, QTextCursor.KeepAnchor)
            es = QTextEdit.ExtraSelection()
            es.cursor = cur
            fmt = QTextCharFormat()
            if m_idx == self._find_idx:
                fmt.setBackground(act_bg)
                fmt.setForeground(act_fg)
            else:
                fmt.setBackground(inact_bg)
            es.format = fmt
            by_blk.setdefault(blk, []).append(es)
        for blk in self._blocks:
            if blk.editor is not None:
                blk.editor.setExtraSelections(by_blk.get(blk, []))
        cur = QTextCursor(target_blk.editor.document())
        cur.setPosition(ts)
        cur.setPosition(te, QTextCursor.KeepAnchor)
        target_blk.editor.setTextCursor(cur)
        self.scroll.ensureWidgetVisible(target_blk, 0, 48)
        self.find_cnt.setText(f"{self._find_idx + 1} / {n}")
        return True

    def find_step(self, forward=True):
        if not self._find_matches:
            self._on_find_text_changed()
            if not self._find_matches:
                return False
        nxt = self._find_idx + (1 if forward else -1)
        return self._select_find_idx(nxt)

    def save_all(self):
        saved = []
        for blk in list(self._blocks):
            if blk.save_if_dirty():
                saved.append(blk.rel_p)
        if saved:
            self._refresh_summary()
        return saved

    def set_inline_images_enabled(self, enabled):
        self._inline_images_enabled = bool(enabled)
        for blk in self._blocks:
            blk.set_inline_images_enabled(self._inline_images_enabled)

    def apply_theme(self, theme):
        self._theme = dict(theme or {})
        bg_main = self._theme.get("bg_main", "#1e1e2e")
        muted = self._theme.get("muted", "#a6adc8")
        self.scroll.setStyleSheet(f"QScrollArea {{ background: {bg_main}; border: none; }}")
        self.summary_lbl.setStyleSheet(f"color: {muted}; font-size: 11px;")
        for blk in self._blocks:
            blk.apply_theme(self._theme)
