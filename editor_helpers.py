import datetime
import os
import re
import shutil
import tempfile

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextBlockFormat, QTextCursor
from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox

from checker import get_minor_autocorrect
from dialogs import _QT_ALIGNS, _make_align_icon
from exporter import (
    IMPORTABLE_EXTS, export_project_zip, extract_pdf_text_to_md,
    import_document_to_md, scan_and_import_folder, split_markdown_by_headings,
)
from formatting import INLINE_MARKER_RE, parse_block
from inline_images import save_qimage_to_project
from modes import get_mode_cfg
from themes import THEMES

TIMELINE_MODES = ("book", "campaign", "screenplay", "short_story", "narrative")

def format_reading_time(words):
    if not words or words <= 0:
        return ""
    mins = max(1, int(round(words / 250.0)))
    return f"~{mins} min read"


_TRAILING_WORD_RE = re.compile(r"(?:^|(?<=[^A-Za-z\u0100-\u016b\x27\u2019]))([A-Za-z\u0100\u0101\u0112\u0113\u012a\u012b\u014c\u014d\u016a\u016b\x27\u2019]+)$")


_INLINE_CODE_SPAN_RE = re.compile(r"`[^`]*`")


def apply_minor_autocorrect(editor, next_char=""):
    """Auto-fix contraction apostrophes and capitalisation on the word before the cursor."""
    cur = editor.textCursor()
    if cur.hasSelection():
        return False
    blk = cur.block()
    blk_text = blk.text()
    pos_in_blk = cur.positionInBlock()
    _st, _al, inner, pre_len, _suf = parse_block(blk_text)
    if pos_in_blk <= pre_len:
        return False
    rel_pos = pos_in_blk - pre_len
    m = _TRAILING_WORD_RE.search(inner[:rel_pos])
    if not m:
        return False
    w_start = pre_len + m.start(1)
    w_end = pre_len + m.end(1)
    if any(w_start < mk.end() and w_end > mk.start() for mk in INLINE_MARKER_RE.finditer(blk_text)):
        return False
    if any(w_start < cd.end() and w_end > cd.start() for cd in _INLINE_CODE_SPAN_RE.finditer(blk_text)):
        return False
    raw = m.group(1)
    repl = get_minor_autocorrect(raw, inner, m.start(1), next_char=next_char)
    if not repl or repl == raw:
        return False
    cur.setPosition(blk.position() + w_start)
    cur.setPosition(blk.position() + pos_in_blk, QTextCursor.KeepAnchor)
    cur.beginEditBlock()
    cur.insertText(repl)
    cur.endEditBlock()
    editor.setTextCursor(cur)
    return True


def apply_smart_punctuation(editor, key_text):
    """Apply smart typography (-- -> —, ... -> …, smart quotes). Returns True if handled."""
    cur = editor.textCursor()
    if cur.hasSelection():
        return False
    pos_in_blk = cur.positionInBlock()
    blk_text = cur.block().text()
    prev = blk_text[pos_in_blk - 1] if pos_in_blk > 0 else ""
    prev2 = blk_text[pos_in_blk - 2:pos_in_blk] if pos_in_blk >= 2 else ""
    if key_text == "-" and prev == "-":
        cur.beginEditBlock()
        cur.deletePreviousChar()
        cur.insertText("—")
        cur.endEditBlock()
        return True
    if key_text == "." and prev2 == "..":
        cur.beginEditBlock()
        cur.deletePreviousChar()
        cur.deletePreviousChar()
        cur.insertText("…")
        cur.endEditBlock()
        return True
    if key_text == '"':
        opener = (not prev) or prev.isspace() or prev in "([{"
        cur.insertText("“" if opener else "”")
        return True
    if key_text == "'":
        opener = (not prev) or prev.isspace() or prev in "([{"
        cur.insertText("‘" if opener else "’")
        return True
    return False


_CHECKBOX_LIST_RE = re.compile(r"^([ \t]*)([-*+]) \[[ xX]\] (.*)$")
_BULLET_LIST_RE = re.compile(r"^([ \t]*)([-*+]) (.*)$")
_ORDERED_LIST_RE = re.compile(r"^([ \t]*)(\d+)\. (.*)$")


def apply_list_continuation(editor):
    """Continue Markdown bullet, checkbox, or numbered lists on Enter; exit on an empty item."""
    cur = editor.textCursor()
    if cur.hasSelection():
        return False
    blk = cur.block()
    blk_text = blk.text()
    pos_in_blk = cur.positionInBlock()

    m = _CHECKBOX_LIST_RE.match(blk_text)
    if m:
        indent, marker, rest = m.group(1), m.group(2), m.group(3)
        prefix_len = m.start(3)
        next_prefix = f"{indent}{marker} [ ] "
    else:
        m = _BULLET_LIST_RE.match(blk_text)
        if m:
            indent, marker, rest = m.group(1), m.group(2), m.group(3)
            prefix_len = m.start(3)
            next_prefix = f"{indent}{marker} "
        else:
            m = _ORDERED_LIST_RE.match(blk_text)
            if not m:
                return False
            indent, num_str, rest = m.group(1), m.group(2), m.group(3)
            prefix_len = m.start(3)
            next_prefix = f"{indent}{int(num_str) + 1}. "

    if pos_in_blk < prefix_len:
        return False

    cur.beginEditBlock()
    if not rest.strip():
        cur.setPosition(blk.position())
        cur.setPosition(blk.position() + len(blk_text), QTextCursor.KeepAnchor)
        cur.removeSelectedText()
    else:
        cur.insertText("\n" + next_prefix)
    cur.endEditBlock()
    editor.setTextCursor(cur)
    return True



class EditorActionsMixin:
    """Editor formatting, alignment, inline insert, import, and format-bar helpers."""

    def toggle_inline_wrap(self, marker):
        cur = self.editor.textCursor()
        sel = cur.selectedText()
        cur.beginEditBlock()
        if sel:
            if sel.startswith(marker) and sel.endswith(marker) and len(sel) >= 2 * len(marker):
                cur.insertText(sel[len(marker):-len(marker)])
            else:
                cur.insertText(f"{marker}{sel}{marker}")
        else:
            pos = cur.position()
            cur.insertText(f"{marker}{marker}")
            cur.setPosition(pos + len(marker))
            self.editor.setTextCursor(cur)
        cur.endEditBlock()
        self.editor.setFocus()


    def insert_scene_break(self):
        cur = self.editor.textCursor()
        blk_text = cur.block().text().strip()
        cur.beginEditBlock()
        if blk_text:
            cur.movePosition(QTextCursor.EndOfBlock)
            cur.insertText("\n\n---\n\n")
        else:
            cur.insertText("---\n\n")
        cur.endEditBlock()
        self.editor.setTextCursor(cur)
        self._sync_all_block_alignments()
        self.editor.setFocus()


    def _is_book_scene_break(self, text):
        s = text.strip()
        return s in ("***", "---", "* * *", "— — —", "###")


    def _sync_block_alignment(self, block):
        if not block.isValid():
            return
        raw = block.text()
        style, align, inner, _pre, _suf = parse_block(raw)
        is_book = self.app_mode == "book"
        is_scene = is_book and self._is_book_scene_break(raw)
        target_align = Qt.AlignHCenter if is_scene else _QT_ALIGNS.get(align, Qt.AlignLeft)

        line_h = max(100.0, min(250.0, float(getattr(self, "editor_line_spacing", 1.5)) * 100.0))
        if is_book:
            if style == "title":
                top_m, bot_m, indent = 14.0, 12.0, 0.0
            elif style == "subtitle":
                top_m, bot_m, indent = 10.0, 8.0, 0.0
            elif style == "heading3":
                top_m, bot_m, indent = 10.0, 4.0, 0.0
            elif is_scene:
                top_m, bot_m, indent = 14.0, 14.0, 0.0
            elif not raw.strip():
                top_m, bot_m, indent = 8.0, 8.0, 0.0
            elif self.book_paragraph_style == "indent":
                top_m, bot_m = 0.0, 3.0
                s_in = inner.lstrip()
                special = (
                    align in ("center", "right")
                    or s_in.startswith(("> ", "- ", "* ", "[["))
                    or (len(s_in) > 2 and s_in[0].isdigit() and s_in[1] in (".", ")"))
                )
                if special:
                    indent = 0.0
                else:
                    prev = block.previous()
                    if not prev.isValid():
                        indent = 0.0
                    else:
                        p_raw = prev.text()
                        p_style, _pa, _pi, _pp, _ps = parse_block(p_raw)
                        if not p_raw.strip() or p_style in ("title", "subtitle", "heading3") or self._is_book_scene_break(p_raw):
                            indent = 0.0
                        else:
                            indent = 26.0
            else:
                top_m, bot_m, indent = 0.0, 13.0, 0.0
        else:
            if style == "heading3":
                top_m, bot_m, indent = 10.0, 4.0, 0.0
            else:
                top_m, bot_m, indent = 0.0, 4.0, 0.0

        if hasattr(self, "editor") and hasattr(self.editor, "inline_image_extra_margin"):
            bot_m += self.editor.inline_image_extra_margin(block)

        bf = block.blockFormat()
        lh_type = QTextBlockFormat.LineHeightTypes.ProportionalHeight.value
        changed = (
            bf.alignment() != target_align
            or abs(bf.textIndent() - indent) > 0.1
            or abs(bf.topMargin() - top_m) > 0.1
            or abs(bf.bottomMargin() - bot_m) > 0.1
            or abs(bf.lineHeight() - line_h) > 0.1
            or bf.lineHeightType() != lh_type
        )
        if changed:
            bf.setAlignment(target_align)
            bf.setTextIndent(indent)
            bf.setTopMargin(top_m)
            bf.setBottomMargin(bot_m)
            bf.setLineHeight(line_h, lh_type)
            c = QTextCursor(block)
            c.setBlockFormat(bf)


    def _sync_current_block_alignment(self):
        prev = self._loading
        self._loading = True
        try:
            cur_blk = self.editor.textCursor().block()
            for blk in (cur_blk.previous(), cur_blk, cur_blk.next()):
                if blk.isValid():
                    self._sync_block_alignment(blk)
        finally:
            self._loading = prev


    def _sync_all_block_alignments(self):
        prev = self._loading
        self._loading = True
        try:
            blk = self.editor.document().begin()
            while blk.isValid():
                self._sync_block_alignment(blk)
                blk = blk.next()
        finally:
            self._loading = prev


    def apply_block_alignment(self, align_key):
        self._rewrite_selected_blocks(new_align=align_key)


    def _sync_format_bar(self):
        if not hasattr(self, "style_btns"):
            return
        t = THEMES[self.current_theme]
        cur_style, cur_align, _inner, _pre, _suf = parse_block(self.editor.textCursor().block().text())
        for key, btn in self.style_btns.items():
            if key == cur_style:
                btn.setStyleSheet(f"QPushButton {{ background: {t['accent']}; color: {t['bg_bar']}; padding: 3px 10px; border-radius: 4px; font-weight: bold; }}")
            else:
                btn.setStyleSheet(f"QPushButton {{ background: transparent; color: {t['text']}; padding: 3px 10px; border-radius: 4px; font-weight: normal; }} QPushButton:hover {{ background: {t['btn_hover']}; }}")
        for key, btn in self.align_btns.items():
            active = (key == cur_align)
            btn.setIcon(_make_align_icon(key, t["bg_bar"] if active else t["text"]))
            if active:
                btn.setStyleSheet(f"QPushButton {{ background: {t['accent']}; border-radius: 4px; padding: 3px; }}")
            else:
                btn.setStyleSheet(f"QPushButton {{ background: transparent; border-radius: 4px; padding: 3px; }} QPushButton:hover {{ background: {t['btn_hover']}; }}")


    def import_existing_odts(self):
        if not self.tracker:
            return
        imported, skipped, failed = scan_and_import_folder(self.tracker.root_folder)
        self.reload_tree()
        parts = [f"Converted {len(imported)} file(s) to .md."]
        if skipped:
            parts.append(f"Skipped {skipped} already converted.")
        if failed:
            names = ", ".join(os.path.basename(p) for p in failed[:5])
            parts.append(f"Failed ({len(failed)}): {names}")
        QMessageBox.information(self, "Import Complete", "\n".join(parts))


    def _handle_external_tree_drop(self, paths, dest_dir="."):
        if not self.tracker or not paths:
            return []
        root = self.tracker.root_folder
        out_dir = root if dest_dir in ("", ".") else os.path.join(root, dest_dir)
        os.makedirs(out_dir, exist_ok=True)
        media_dir = os.path.join(root, "images")
        imported, failed = [], []
        for sp in paths:
            if not os.path.isfile(sp):
                continue
            ext = os.path.splitext(sp)[1].lower()
            try:
                if ext == ".md":
                    stem = os.path.splitext(os.path.basename(sp))[0]
                    dst = os.path.join(out_dir, f"{stem}.md")
                    if os.path.abspath(sp) != os.path.abspath(dst):
                        n = 2
                        while os.path.exists(dst):
                            dst = os.path.join(out_dir, f"{stem}_{n}.md")
                            n += 1
                        shutil.copy2(sp, dst)
                    imported.append(dst)
                elif ext == ".pdf":
                    out = extract_pdf_text_to_md(sp, dest_dir=out_dir)
                    if out:
                        imported.append(out)
                    else:
                        failed.append(sp)
                elif ext in IMPORTABLE_EXTS:
                    out = import_document_to_md(sp, dest_dir=out_dir, media_dir=media_dir)
                    if out:
                        imported.append(out)
                    else:
                        failed.append(sp)
            except Exception:
                failed.append(sp)
        self.reload_tree()
        if imported:
            self._open_chapter_rel(os.path.relpath(imported[0], root))
            msg = f"Imported {len(imported)} file(s) -> {dest_dir or '.'}"
            if failed:
                msg += f" ({len(failed)} failed)"
            self.show_toast(msg)
        elif failed:
            self.show_toast(f"Could not import {len(failed)} file(s)")
        return imported


    def import_external_files(self):
        if not self.tracker:
            return
        exts = " ".join(f"*{e}" for e in sorted({*IMPORTABLE_EXTS, ".pdf"}))
        filt = f"Supported Documents ({exts});;All Files (*)"
        paths, _ = QFileDialog.getOpenFileNames(self, "Import External Files to Markdown", "", filt)
        if not paths:
            return
        folders = self._list_all_project_folders()
        cur_f = self._selected_tree_folder()
        idx = folders.index(cur_f) if cur_f in folders else 0
        target_f, ok = QInputDialog.getItem(self, "Import Destination", "Import into folder:", folders, idx, False)
        if not ok:
            return
        split_opts = [
            "Single .md file per document",
            "Split by # Headings into chapters",
            "Split by # and ## Headings into chapters",
        ]
        split_choice, ok_sp = QInputDialog.getItem(self, "Import Splitting", "How should imported documents be saved?", split_opts, 0, False)
        if not ok_sp:
            return
        split_level = 0 if split_choice == split_opts[0] else (1 if split_choice == split_opts[1] else 2)

        root = self.tracker.root_folder
        dest_dir = root if target_f == "." else os.path.join(root, target_f)
        media_dir = os.path.join(root, "images")
        imported, failed = [], []
        for sp in paths:
            ext = os.path.splitext(sp)[1].lower()
            stem = os.path.splitext(os.path.basename(sp))[0]
            try:
                if split_level > 0 and ext in IMPORTABLE_EXTS:
                    with tempfile.TemporaryDirectory() as tmp_d:
                        tmp_md = import_document_to_md(sp, dest_dir=tmp_d, media_dir=media_dir)
                        if not tmp_md:
                            failed.append(sp)
                            continue
                        with open(tmp_md, "r", encoding="utf-8", errors="replace") as f:
                            md_txt = f.read()
                        # Rewrite relative media links from tmp_d to be relative to dest_dir
                        def _fix_rel_media(m):
                            raw_p = m.group(1)
                            if raw_p.startswith(("http://", "https://", "file://", "#")):
                                return f"]({raw_p})"
                            abs_cand = os.path.normpath(os.path.join(tmp_d, raw_p))
                            try:
                                if os.path.commonpath([os.path.abspath(media_dir), abs_cand]) == os.path.abspath(media_dir):
                                    return f"]({os.path.relpath(abs_cand, dest_dir).replace(chr(92), '/')})"
                            except ValueError:
                                pass
                            return f"]({raw_p})"
                        md_txt = re.sub(r"\]\(([^)\n]+)\)", _fix_rel_media, md_txt)
                        parts = split_markdown_by_headings(md_txt, dest_dir, split_level=split_level, fallback_stem=stem)
                        imported.extend(parts)
                elif ext == ".pdf":
                    out = extract_pdf_text_to_md(sp, dest_dir=dest_dir)
                    if out:
                        imported.append(out)
                    else:
                        failed.append(sp)
                else:
                    out = import_document_to_md(sp, dest_dir=dest_dir, media_dir=media_dir)
                    if out:
                        imported.append(out)
                    else:
                        failed.append(sp)
            except Exception:
                failed.append(sp)
        self.reload_tree()
        if imported:
            rel_first = os.path.relpath(imported[0], root)
            self._open_chapter_rel(rel_first)
        msg = f"Imported {len(imported)} file(s) to {target_f}."
        if failed:
            names = ", ".join(os.path.basename(p) for p in failed[:5])
            msg += f"\nFailed ({len(failed)}): {names}"
        QMessageBox.information(self, "Import Complete", msg)


    def extract_pdf_dialog(self):
        if not self.tracker:
            return
        pdf_path, _ = QFileDialog.getOpenFileName(self, "Extract Text from PDF", "", "PDF Files (*.pdf);;All Files (*)")
        if not pdf_path:
            return
        folders = self._list_all_project_folders()
        cur_f = self._selected_tree_folder()
        idx = folders.index(cur_f) if cur_f in folders else 0
        target_f, ok = QInputDialog.getItem(self, "Destination Folder", "Save extracted .md in:", folders, idx, False)
        if not ok:
            return
        root = self.tracker.root_folder
        dest_dir = root if target_f == "." else os.path.join(root, target_f)
        try:
            out = extract_pdf_text_to_md(pdf_path, dest_dir=dest_dir)
            if out:
                self.reload_tree()
                self._open_chapter_rel(os.path.relpath(out, root))
                self.show_toast(f"Extracted PDF -> {os.path.basename(out)}")
        except Exception as exc:
            QMessageBox.warning(self, "PDF Extraction Failed", str(exc))


    def export_project_backup_zip(self):
        if not self.tracker:
            return
        self.save_current_chapter()
        self.save_notes()
        proj_name = os.path.basename(os.path.abspath(self.tracker.root_folder))
        today = datetime.date.today().isoformat()
        default_zip = os.path.join(os.path.dirname(os.path.abspath(self.tracker.root_folder)), f"{proj_name}-backup-{today}.zip")
        zip_path, _ = QFileDialog.getSaveFileName(self, "Export Project Backup (.zip)", default_zip, "ZIP Archive (*.zip)")
        if not zip_path:
            return
        if not zip_path.lower().endswith(".zip"):
            zip_path += ".zip"
        try:
            cnt = export_project_zip(self.tracker.root_folder, zip_path)
            QMessageBox.information(self, "Backup Complete", f"Archived {cnt} file(s) to:\n{zip_path}")
        except Exception as exc:
            QMessageBox.warning(self, "Backup Failed", str(exc))


    def toggle_read_mode(self, checked):
        was_read = bool(getattr(self, "_read_mode", False))
        self._read_mode = bool(checked)
        if hasattr(self, "read_mode_btn"):
            self.read_mode_btn.blockSignals(True)
            self.read_mode_btn.setChecked(self._read_mode)
            if self.app_mode == "wiki":
                self.read_mode_btn.setText("Edit Page" if self._read_mode else "Browse Wiki")
            else:
                self.read_mode_btn.setText("Read")
            self.read_mode_btn.blockSignals(False)
        if hasattr(self, "read_mode_act"):
            self.read_mode_act.blockSignals(True)
            self.read_mode_act.setChecked(self._read_mode)
            self.read_mode_act.setText("Browse Wiki (Use Mode)" if self.app_mode == "wiki" else "Reading / Preview Mode")
            self.read_mode_act.blockSignals(False)
        if hasattr(self, "wiki_nav_bar"):
            self.wiki_nav_bar.setVisible(self._read_mode and self.app_mode in ("wiki", "campaign"))
        # Widen reader column in Wiki/Campaign Reading Mode so tables/diagrams breathe
        target_max_w = max(self.editor_max_width, 960) if (self._read_mode and self.app_mode in ("wiki", "campaign")) else self.editor_max_width
        if hasattr(self, "preview_browser"):
            self.preview_browser.setMaximumWidth(target_max_w)
        if hasattr(self, "editor_stack"):
            self.editor_stack.setMaximumWidth(target_max_w)
        if self._read_mode:
            if not was_read:
                if getattr(self, "_read_mode_saved_notes_visible", None) is None:
                    self._read_mode_saved_notes_visible = bool(getattr(self, "_show_notes_pane", True))
                if hasattr(self, "splitter") and getattr(self, "_read_mode_saved_splitter_sizes", None) is None:
                    cur_sz = list(self.splitter.sizes())
                    if sum(cur_sz) > 0:
                        self._read_mode_saved_splitter_sizes = cur_sz
                # Auto-hide Notes panel in Reading Mode (unless popped into companion window)
                if getattr(self, "_show_notes_pane", False) and self.panel_layout.get("notes") != "companion":
                    self._show_notes_pane = False
                    if hasattr(self, "toggle_notes_act"):
                        self.toggle_notes_act.blockSignals(True)
                        self.toggle_notes_act.setChecked(False)
                        self.toggle_notes_act.blockSignals(False)
                    if hasattr(self, "notes_pane_btn"):
                        self.notes_pane_btn.blockSignals(True)
                        self.notes_pane_btn.setChecked(False)
                        self.notes_pane_btn.blockSignals(False)
                    self._apply_panel_layout(save=False)
            # Compact the Topics/Pages sidebar into a slim quick-explore panel
            if hasattr(self, "left_hdr"):
                self.left_hdr.setText("EXPLORE")
            if hasattr(self, "outline_btn"):
                self.outline_btn.setVisible(self.tracker is not None and self.app_mode != "wiki")
            if hasattr(self, "left_btn_bar"):
                self.left_btn_bar.setVisible(False)
            if hasattr(self, "tree"):
                self.tree.setHeaderHidden(True)
                self.tree.setColumnHidden(1, True)
                self.tree.setColumnHidden(2, True)
            if hasattr(self, "splitter") and hasattr(self, "left_box") and not self.left_box.isHidden():
                total_w = self.splitter.width() if self.splitter.width() > 200 else max(900, self.width())
                compact_w = min(185, max(145, int(total_w * 0.15)))
                sizes = []
                center_idx = -1
                side_sum = 0
                for idx in range(self.splitter.count()):
                    w = self.splitter.widget(idx)
                    if w is self.center_box:
                        center_idx = idx
                        sizes.append(0)
                    elif w.isHidden():
                        sizes.append(0)
                    elif w is self.left_box:
                        sizes.append(compact_w)
                        side_sum += compact_w
                    else:
                        cur_w = max(140, w.width())
                        sizes.append(cur_w)
                        side_sum += cur_w
                if center_idx != -1:
                    sizes[center_idx] = max(360, total_w - side_sum)
                    self._restoring_splitters = True
                    try:
                        self.splitter.setSizes(sizes)
                    finally:
                        self._restoring_splitters = False
            if self._corkboard_mode:
                self.toggle_corkboard_mode(False)
            self._refresh_read_preview()
            target_w = getattr(self, "preview_page", self.preview_browser)
            self.editor_stack.setCurrentWidget(target_w)
            if hasattr(self, "_update_wiki_nav_ui"):
                self._update_wiki_nav_ui()
        else:
            if hasattr(self, "left_hdr"):
                self.left_hdr.setText(get_mode_cfg(self.app_mode)["sidebar_header"])
            if hasattr(self, "outline_btn"):
                self.outline_btn.setVisible(self.tracker is not None)
            if hasattr(self, "left_btn_bar"):
                self.left_btn_bar.setVisible(True)
            if hasattr(self, "tree"):
                self.tree.setHeaderHidden(False)
            saved_notes = getattr(self, "_read_mode_saved_notes_visible", None)
            if saved_notes is not None:
                self._read_mode_saved_notes_visible = None
                self._show_notes_pane = bool(saved_notes)
                if hasattr(self, "toggle_notes_act"):
                    self.toggle_notes_act.blockSignals(True)
                    self.toggle_notes_act.setChecked(self._show_notes_pane)
                    self.toggle_notes_act.blockSignals(False)
                if hasattr(self, "notes_pane_btn"):
                    self.notes_pane_btn.blockSignals(True)
                    self.notes_pane_btn.setChecked(self._show_notes_pane)
                    self.notes_pane_btn.blockSignals(False)
                self._apply_panel_layout(save=False)
            saved_sz = getattr(self, "_read_mode_saved_splitter_sizes", None)
            self._read_mode_saved_splitter_sizes = None
            if saved_sz and hasattr(self, "splitter") and len(saved_sz) == self.splitter.count() and sum(saved_sz) > 0:
                self._restoring_splitters = True
                try:
                    self.splitter.setSizes(saved_sz)
                finally:
                    self._restoring_splitters = False
            self.editor_stack.setCurrentWidget(self.editor)
            if hasattr(self, "_update_responsive_panels"):
                self._update_responsive_panels()
        self._apply_format_bar_visibility()
        self._sync_format_bar_minimized_ui()


    def insert_markdown_table(self):
        cols, ok1 = QInputDialog.getInt(self, "Insert Markdown Table", "Columns:", 3, 1, 12)
        if not ok1:
            return
        rows, ok2 = QInputDialog.getInt(self, "Insert Markdown Table", "Data rows:", 3, 1, 30)
        if not ok2:
            return
        header = "| " + " | ".join(f"Col {c + 1}" for c in range(cols)) + " |"
        sep = "| " + " | ".join("---" for _ in range(cols)) + " |"
        body = ["| " + " | ".join("   " for _ in range(cols)) + " |" for _ in range(rows)]
        table_md = "\n" + "\n".join([header, sep, *body]) + "\n"
        self.editor.textCursor().insertText(table_md)
        self.editor.setFocus()


    def _insert_image_from_path(self, src_path, target_editor=None, doc_full_path=None):
        if not self.tracker or not src_path or not os.path.isfile(src_path):
            return None
        ed = target_editor or self.editor
        cur_full = doc_full_path if doc_full_path is not None else self.current_full_path
        base_dir = os.path.dirname(cur_full) if cur_full else self.tracker.root_folder
        img_dir = os.path.join(self.tracker.root_folder, "images")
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
        rel_link = os.path.relpath(dst_path, base_dir).replace("\\", "/")
        alt = os.path.splitext(os.path.basename(dst_path))[0].replace("_", " ").replace("-", " ")
        ed.textCursor().insertText(f"![{alt}]({rel_link})")
        self._refresh_ref_combo()
        if self._read_mode:
            self._refresh_read_preview()
        if ed is self.editor:
            self._sync_current_block_alignment()
        ed.viewport().update()
        ed.setFocus()
        return dst_path


    def _insert_image_from_qimage(self, qimage, target_editor=None, doc_full_path=None):
        if not self.tracker or qimage is None or qimage.isNull():
            return None
        ed = target_editor or self.editor
        cur_full = doc_full_path if doc_full_path is not None else self.current_full_path
        base_dir = os.path.dirname(cur_full) if cur_full else self.tracker.root_folder
        dst_path, rel_link = save_qimage_to_project(qimage, self.tracker.root_folder, base_dir=base_dir)
        if not dst_path:
            return None
        ed.textCursor().insertText(f"![Pasted image]({rel_link})")
        self._refresh_ref_combo()
        if self._read_mode:
            self._refresh_read_preview()
        if ed is self.editor:
            self._sync_current_block_alignment()
        ed.viewport().update()
        ed.setFocus()
        if hasattr(self, "statusBar") and self.statusBar() is not None:
            self.statusBar().showMessage(f"Saved pasted image -> {rel_link}", 4000)
        return dst_path


    def insert_local_image(self):
        if not self.tracker:
            return
        src_path, _ = QFileDialog.getOpenFileName(
            self, "Insert Image", "", "Images (*.png *.jpg *.jpeg *.webp *.svg *.gif);;All Files (*)"
        )
        if src_path:
            self._insert_image_from_path(src_path)


    def insert_footnote(self):
        text = self.editor.toPlainText()
        nums = [int(x) for x in re.findall(r"\[\^(\d+)\]", text)]
        nxt = (max(nums) + 1) if nums else 1
        cur = self.editor.textCursor()
        cur.beginEditBlock()
        cur.insertText(f"[^{nxt}]")
        end_cur = QTextCursor(self.editor.document())
        end_cur.movePosition(QTextCursor.End)
        sep = "\n\n" if text.strip() and not text.endswith("\n\n") else ""
        end_cur.insertText(f"{sep}[^{nxt}]: ")
        cur.endEditBlock()
        self.editor.setTextCursor(end_cur)
        self.editor.ensureCursorVisible()
        self._refresh_doc_outline()
        self.editor.setFocus()


    def _apply_format_bar_visibility(self):
        if not hasattr(self, "format_bar_items"):
            return
        cfg = self.format_bar_items
        in_read = bool(getattr(self, "_read_mode", False))
        show_ch = bool(cfg.get("chapters_btn", True))
        show_hd = (not in_read) and bool(cfg.get("headings", True))
        show_al = (not in_read) and bool(cfg.get("alignment", True))
        show_ib = (not in_read) and bool(cfg.get("inline_basic", True))
        show_bl = (not in_read) and bool(cfg.get("inline_blocks", True))
        if hasattr(self, "left_pane_btn"):
            self.left_pane_btn.setVisible(show_ch)
        if hasattr(self, "style_btns"):
            for btn in self.style_btns.values():
                btn.setVisible(show_hd)
        if hasattr(self, "align_btns"):
            for btn in self.align_btns.values():
                btn.setVisible(show_al)
        if hasattr(self, "inline_btns"):
            for idx, btn in enumerate(self.inline_btns):
                btn.setVisible(show_ib if idx < 3 else show_bl)
        if hasattr(self, "fmt_sep0"):
            self.fmt_sep0.setVisible(show_ch and (show_hd or show_al or show_ib or show_bl))
        if hasattr(self, "fmt_sep1"):
            self.fmt_sep1.setVisible(show_hd and (show_al or show_ib or show_bl))
        if hasattr(self, "fmt_sep2"):
            self.fmt_sep2.setVisible(show_al and (show_ib or show_bl))
        if hasattr(self, "read_mode_btn"):
            self.read_mode_btn.setVisible(bool(cfg.get("read_btn", True)))
        if hasattr(self, "corkboard_btn"):
            mode_ok = self.app_mode in ("book", "campaign", "screenplay", "short_story", "narrative", "blog")
            self.corkboard_btn.setVisible(mode_ok and bool(cfg.get("corkboard_btn", True)))
        if hasattr(self, "split_btn"):
            self.split_btn.setVisible(bool(cfg.get("split_btn", True)))
        if hasattr(self, "styles_cfg_btn"):
            self.styles_cfg_btn.setVisible((not in_read) and bool(cfg.get("styles_btn", True)))
        if hasattr(self, "notes_pane_btn"):
            self.notes_pane_btn.setVisible(bool(cfg.get("notes_btn", True)))
        if hasattr(self, "timeline_pane_btn"):
            mode_ok = self.app_mode in TIMELINE_MODES
            self.timeline_pane_btn.setVisible(mode_ok and bool(cfg.get("timeline_btn", True)))


    def _sync_format_bar_minimized_ui(self):
        if not hasattr(self, "format_bar_strip"):
            return
        if getattr(self, "_read_mode", False) and self.app_mode == "wiki":
            self.format_bar.setVisible(False)
            self.format_bar_strip.setVisible(False)
            return
        if not self.format_bar_minimized:
            self.format_bar.setVisible(self.tracker is not None)
            self.format_bar_strip.setVisible(False)
            if hasattr(self, "fmt_min_btn"):
                self.fmt_min_btn.setText("▲")
                self.fmt_min_btn.setToolTip("Minimize format bar (hover to reveal)")
        elif self._fmt_hover_revealed:
            self.format_bar.setVisible(self.tracker is not None)
            self.format_bar_strip.setVisible(False)
            if hasattr(self, "fmt_min_btn"):
                self.fmt_min_btn.setText("▼")
                self.fmt_min_btn.setToolTip("Pin format bar open")
        else:
            self.format_bar.setVisible(False)
            self.format_bar_strip.setVisible(self.tracker is not None)
        self.format_bar.updateGeometry()
        if hasattr(self, "format_bar_host"):
            self.format_bar_host.updateGeometry()


    def set_format_bar_minimized(self, minimized, save=True):
        self._fmt_hover_show_timer.stop()
        self._fmt_hover_hide_timer.stop()
        self.format_bar_minimized = bool(minimized)
        self._fmt_hover_revealed = False
        if hasattr(self, "min_fmt_bar_act"):
            self.min_fmt_bar_act.blockSignals(True)
            self.min_fmt_bar_act.setChecked(self.format_bar_minimized)
            self.min_fmt_bar_act.blockSignals(False)
        self._sync_format_bar_minimized_ui()
        if save:
            self._save_cfg({"format_bar_minimized": self.format_bar_minimized})


    def _reveal_hover_format_bar(self):
        if self.format_bar_minimized and not self._fmt_hover_revealed:
            self._fmt_hover_revealed = True
            self._sync_format_bar_minimized_ui()


    def _collapse_hover_format_bar(self):
        if self.format_bar_minimized and self._fmt_hover_revealed:
            self._fmt_hover_revealed = False
            self._sync_format_bar_minimized_ui()

