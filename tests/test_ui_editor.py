from tests._base import *
from tests._base import _APP


class TestUIEditor(QuireWindowTestCase):
    def test_first_run_welcome_unsaved_indicator_and_core_flows(self):
        win = quire_main.QuireWindow()
        # First run with no project shows Welcome panel
        self.assertFalse(win.welcome_box.isHidden())
        self.assertTrue(win.editor_splitter.isHidden())

        with tempfile.TemporaryDirectory() as td:
            arc = os.path.join(td, "Arc 1")
            os.makedirs(arc)
            with open(os.path.join(arc, "ch1.md"), "w", encoding="utf-8") as f:
                f.write("Hello harbour.\nSecond harbour.\n")
            with open(os.path.join(arc, "ref.md"), "w", encoding="utf-8") as f:
                f.write("Ref doc.\n")

            win.open_project(td)
            self.assertTrue(win.welcome_box.isHidden())
            self.assertFalse(win.editor_splitter.isHidden())

            win._open_chapter_rel("Arc 1/ch1.md")
            # Book mode paragraph styles: default 'gap' (clear paragraph gap, no indent) + optional 'indent'
            orig_ch1 = win.editor.toPlainText()
            win.editor.setPlainText("# Chapter 1\nFirst paragraph.\nSecond paragraph.\n\nAfter scene break.")
            win._sync_all_block_alignments()
            doc = win.editor.document()
            self.assertEqual(win.book_paragraph_style, "gap")
            self.assertEqual(doc.findBlockByNumber(2).blockFormat().textIndent(), 0.0)
            self.assertEqual(doc.findBlockByNumber(2).blockFormat().bottomMargin(), 13.0)
            win.book_paragraph_style = "indent"
            win._sync_all_block_alignments()
            self.assertEqual(doc.findBlockByNumber(1).blockFormat().textIndent(), 0.0)
            self.assertEqual(doc.findBlockByNumber(2).blockFormat().textIndent(), 26.0)
            self.assertEqual(doc.findBlockByNumber(4).blockFormat().textIndent(), 0.0)
            win.book_paragraph_style = "gap"
            win.editor.setPlainText(orig_ch1)
            win.save_current_chapter()
            self.assertFalse(win.windowTitle().startswith("• "))
            win.editor.insertPlainText("Extra ")
            self.assertTrue(win.windowTitle().startswith("• "))
            win.save_current_chapter()
            self.assertFalse(win.windowTitle().startswith("• "))

            # Ctrl+F inline find/replace
            win.open_find_bar()
            win.doc_find_edit.setText("harbour")
            win.doc_repl_edit.setText("bay")
            win.replace_in_doc_all()
            self.assertIn("bay", win.editor.toPlainText())
            win.close_find_bar()

            # Split view
            win.toggle_split_view(True)
            win.ref_combo.setCurrentIndex(win.ref_combo.findData("Arc 1/ref.md"))
            self.assertIn("Ref doc.", win.ref_viewer.toPlainText())

            # Window stays shrinkable to half-screen even with long stats & panels toggled
            win.stats_label.setText("Essay: 2,500/2,500w [In ±10% Safe Zone: 2,250–2,750] (Due in 4d • 200w/d needed)  |  Today: 1,200w  |  Time: 45m/60m  |  650 wph  [IDLE]  |  Saved 17:09:12")
            self.assertLessEqual(win.minimumSizeHint().width(), 680)
            win.toggle_left_pane(False)
            self.assertLessEqual(win.minimumSizeHint().width(), 680)
            win.toggle_left_pane(True)

            # Toggle left sidebar and right notes pane independently + edge pop-out bars + persist
            win.toggle_left_pane(False)
            self.assertTrue(win.left_box.isHidden())
            self.assertFalse(win.left_expand_btn.isHidden())
            self.assertFalse(win.left_pane_btn.isChecked())
            win.toggle_notes_pane(False)
            self.assertTrue(win.notes_box.isHidden())
            self.assertFalse(win.right_expand_btn.isHidden())
            self.assertFalse(win.notes_pane_btn.isChecked())
            saved_panes = quire_main.load_cfg()
            self.assertFalse(saved_panes.get("show_left_pane"))
            self.assertFalse(saved_panes.get("show_notes_pane"))
            win.left_expand_btn.click()
            win.right_expand_btn.click()
            self.assertFalse(win.left_box.isHidden())
            self.assertTrue(win.left_expand_btn.isHidden())
            self.assertFalse(win.notes_box.isHidden())
            self.assertTrue(win.right_expand_btn.isHidden())

            # Customizable panel locations & bottom-docked / pop-out Story Timeline
            win.set_panel_location("chapters", "right")
            win.set_panel_location("notes", "left")
            self.assertEqual(win.splitter.indexOf(win.notes_box), 0)
            self.assertEqual(win.splitter.indexOf(win.center_box), 1)
            self.assertEqual(win.splitter.indexOf(win.left_box), 2)
            self.assertEqual(quire_main.load_cfg().get("panel_layout", {}).get("chapters"), "right")

            win.set_panel_location("notes", "bottom")
            self.assertNotEqual(win.bottom_tabs.indexOf(win.notes_box), -1)
            self.assertFalse(win.bottom_dock.isHidden())

            win.set_panel_location("timeline", "bottom")
            win.open_story_timeline()
            self.assertIsNotNone(win._timeline_widget)
            self.assertNotEqual(win.bottom_tabs.indexOf(win._timeline_widget), -1)
            self.assertLessEqual(win.minimumSizeHint().width(), 680)

            win.set_panel_location("timeline", "popout")
            self.assertEqual(win.bottom_tabs.indexOf(win._timeline_widget), -1)
            self.assertIsNotNone(win._timeline_dlg)
            win._timeline_dlg.close()
            win.reset_panel_layout()
            self.assertEqual(win.splitter.indexOf(win.left_box), 0)
            self.assertEqual(win.splitter.indexOf(win.notes_box), 2)

            # Responsive progressive-collapse across all panels
            win._update_responsive_panels(left_w=170, center_w=480, notes_w=200, win_w=600)
            self.assertTrue(win.tree.isColumnHidden(2))
            self.assertTrue(win.tree.isColumnHidden(1))
            self.assertTrue(win.up_btn.isHidden())
            self.assertTrue(win.status_btn.isHidden())
            self.assertTrue(win.split_btn.isHidden())
            self.assertTrue(win.styles_cfg_btn.isHidden())
            self.assertTrue(win.align_btns["left"].isHidden())
            self.assertFalse(win.style_btns["title"].isHidden())
            self.assertTrue(win.notes_hdr.isHidden())
            self.assertEqual(win.reopen_tabs_btn.text(), "+")
            self.assertTrue(win.apa_sort_btn.isHidden())
            self.assertTrue(win.pause_btn.isHidden())
            self.assertTrue(win.backup_btn.isHidden())
            self.assertFalse(win.sprint_btn.isHidden())

            win._update_responsive_panels(left_w=320, center_w=900, notes_w=340, win_w=1400)
            self.assertFalse(win.tree.isColumnHidden(2))
            self.assertFalse(win.split_btn.isHidden())
            self.assertFalse(win.align_btns["left"].isHidden())
            self.assertEqual(win.reopen_tabs_btn.text(), "+ Tabs")
            self.assertFalse(win.pause_btn.isHidden())

            # Responsive TimelineWidget & inline header editing (works with inspector hidden)
            tl_r = timeline_view.TimelineWidget(None, td, chapters=["Arc 1/ch1.md"])
            tl_r.add_timepoint("Day 1", "Arrival", "")
            tl_r.update_responsive_layout(width=1000, height=300)
            self.assertTrue(tl_r._insp_frame.isHidden())
            self.assertFalse(tl_r.table.isHidden())
            self.assertFalse(tl_r._more_btn.isHidden())
            tl_r._force_inspector = True
            tl_r.update_responsive_layout(width=1000, height=300)
            self.assertFalse(tl_r._insp_frame.isHidden())
            tl_r._force_inspector = False

            tl_r.update_responsive_layout(width=580, height=200)
            self.assertTrue(tl_r._hint_lbl.isHidden())
            self.assertFalse(tl_r._more_btn.isHidden())
            self.assertTrue(tl_r._filter_bar.isHidden())
            self.assertTrue(tl_r._insp_frame.isHidden())
            tl_r.update_responsive_layout(width=1100, height=500)
            self.assertFalse(tl_r._hint_lbl.isHidden())
            self.assertTrue(tl_r._more_btn.isHidden())
            self.assertFalse(tl_r._filter_bar.isHidden())
            self.assertFalse(tl_r._insp_frame.isHidden())

            tl_r._on_col_header_double_clicked(0)
            self.assertIsNotNone(tl_r._inline_editor)
            self.assertIs(tl_r._inline_editor.parent(), tl_r.table.horizontalHeader().viewport())
            tl_r._inline_editor.setText("Day 5 — Ambush")
            tl_r._inline_editor.editingFinished.emit()
            self.assertEqual(tl_r.data["points"][0]["time_label"], "Day 5")
            self.assertEqual(tl_r.data["points"][0]["title"], "Ambush")
            tl_r.deleteLater()

            # Launch splitter stretch factors & writing-panel priority
            win.resize(1400, 900)
            win.show()
            _APP.processEvents()
            win.reset_panel_layout()
            _APP.processEvents()
            c_idx = win.splitter.indexOf(win.center_box)
            l_idx = win.splitter.indexOf(win.left_box)
            n_idx = win.splitter.indexOf(win.notes_box)
            self.assertEqual(win.center_box.sizePolicy().horizontalStretch(), 5)
            self.assertEqual(win.left_box.sizePolicy().horizontalStretch(), 1)
            self.assertEqual(win.notes_box.sizePolicy().horizontalStretch(), 1)
            self.assertGreater(win.splitter.sizes()[c_idx], int(sum(win.splitter.sizes()) * 0.55))
            self.assertGreater(win.splitter.sizes()[c_idx], win.splitter.sizes()[l_idx])
            self.assertGreater(win.splitter.sizes()[c_idx], win.splitter.sizes()[n_idx])
            self.assertLessEqual(win.minimumSizeHint().width(), 680)

            # UI/UX polish: saved splitter ratios, sidebar filter, outline, selection count, dimming, stage pill, save dot
            win._saved_splitter_ratios = [0.20, 0.58, 0.22]
            win._apply_initial_splitter_sizes(use_saved=True)
            _APP.processEvents()
            self.assertGreater(win.splitter.sizes()[c_idx], int(sum(win.splitter.sizes()) * 0.50))
            win.reset_panel_layout()
            self.assertIsNone(win._saved_splitter_ratios)

            win.tree_filter_edit.setText("ch1")
            _arc_item = win.tree.topLevelItem(0)
            vis_leaves = [
                _arc_item.child(i).text(0)
                for i in range(_arc_item.childCount())
                if not _arc_item.child(i).isHidden()
            ]
            self.assertTrue(any("ch1" in v for v in vis_leaves))
            self.assertFalse(any("ref" in v for v in vis_leaves))
            win.tree_filter_edit.clear()

            orig_txt = win.editor.toPlainText()
            win.editor.setPlainText("# Opening\nFirst line words.\n***\nSecond paragraph.")
            heads = win._collect_doc_headings()
            self.assertTrue(any("Opening" in lbl for _ln, lbl in heads))
            self.assertTrue(any("Scene Break" in lbl for _ln, lbl in heads))

            cur = win.editor.textCursor()
            cur.setPosition(10)
            cur.setPosition(20, QTextCursor.KeepAnchor)
            win.editor.setTextCursor(cur)
            self.assertFalse(win.sel_words_lbl.isHidden())
            self.assertIn("Selected: 2w", win.sel_words_lbl.text())
            cur.clearSelection()
            win.editor.setTextCursor(cur)
            self.assertTrue(win.sel_words_lbl.isHidden())

            win.toggle_dim_paragraphs(True)
            self.assertGreater(len(win.editor.extraSelections()), 0)
            win.toggle_dim_paragraphs(False)
            self.assertEqual(len(win.editor.extraSelections()), 0)

            win.editor.setPlainText(orig_txt)
            win.save_current_chapter()
            self.assertEqual(win.save_dot_lbl.text(), "● Saved")
            win.editor.insertPlainText("x")
            self.assertEqual(win.save_dot_lbl.text(), "● Unsaved")
            win.save_current_chapter()
            self.assertFalse(win.stage_pill_btn.isHidden())
            self.assertLessEqual(win.minimumSizeHint().width(), 680)

            # Selective tab close & restore
            win._close_top_tab(win.notes_tabs.indexOf(win.chapter_note_tab))
            self.assertEqual(win.notes_tabs.indexOf(win.chapter_note_tab), -1)
            win._restore_all_tabs()
            self.assertNotEqual(win.notes_tabs.indexOf(win.chapter_note_tab), -1)

            # Full App Refresh (Ctrl+R) reloads external edits, config, tree & timeline chapter lists
            win.save_current_chapter()
            with open(os.path.join(arc, "ch1.md"), "a", encoding="utf-8") as f:
                f.write("External sync line.\n")
            ext_ch = os.path.join(arc, "ch_external.md")
            with open(ext_ch, "w", encoding="utf-8") as f:
                f.write("External chapter.\n")
            win.refresh_app()
            self.assertIn("External sync line.", win.editor.toPlainText())
            self.assertEqual(win.shortcuts.get("refresh_app"), "Ctrl+R")
            arc_node = win.tree.topLevelItem(0)
            tree_names = [arc_node.child(i).text(0) for i in range(arc_node.childCount())]
            self.assertIn("ch_external", tree_names)
            self.assertIn("Arc 1/ch_external.md", win._timeline_widget.chapters)
            os.remove(ext_ch)
            win.refresh_app()
            arc_node = win.tree.topLevelItem(0)
            tree_names = [arc_node.child(i).text(0) for i in range(arc_node.childCount())]
            self.assertNotIn("ch_external", tree_names)
            self.assertNotIn("Arc 1/ch_external.md", win._timeline_widget.chapters)

            # Ignored .md files are excluded from timeline chapters and Unassigned dropdown
            self.assertIn("Arc 1/ref.md", win._timeline_widget.get_unassigned_chapters())
            win.toggle_item_ignore("Arc 1/ref.md")
            self.assertNotIn("Arc 1/ref.md", win._timeline_widget.chapters)
            self.assertNotIn("Arc 1/ref.md", win._timeline_widget.get_unassigned_chapters())
            win.toggle_item_ignore("Arc 1/ref.md")
            self.assertIn("Arc 1/ref.md", win._timeline_widget.get_unassigned_chapters())

            # Overall QoL: reading time, recent projects, zoom, duplicate, toast, typewriter, smart punctuation
            self.assertEqual(quire_main.format_reading_time(500), "~2 min read")
            self.assertTrue(any(e["path"] == os.path.abspath(td) for e in win.recent_projects))
            base_pt = win.editor.font().pointSize()
            win.zoom_editor(2)
            self.assertEqual(win.editor.font().pointSize(), base_pt + 2)
            win.reset_editor_zoom()
            self.assertEqual(win.editor.font().pointSize(), base_pt)
            win.show_toast("Hello toast")
            self.assertFalse(win.toast_lbl.isHidden())
            win.toggle_typewriter_mode(True)
            self.assertTrue(win.typewriter_mode)
            win.toggle_typewriter_mode(False)
            sp_ed = quire_main.QTextEdit()
            sp_ed.setPlainText("-")
            c = sp_ed.textCursor()
            c.movePosition(QTextCursor.End)
            sp_ed.setTextCursor(c)
            self.assertTrue(quire_main.apply_smart_punctuation(sp_ed, "-"))
            self.assertEqual(sp_ed.toPlainText(), "—")
            sp_ed.insertPlainText("..")
            self.assertTrue(quire_main.apply_smart_punctuation(sp_ed, "."))
            self.assertEqual(sp_ed.toPlainText(), "—…")
            sp_ed.insertPlainText(" ")
            self.assertTrue(quire_main.apply_smart_punctuation(sp_ed, '"'))
            self.assertTrue(sp_ed.toPlainText().endswith("“"))
            dup_rel = win.duplicate_item_by_rel("Arc 1/ch1.md")
            self.assertIsNotNone(dup_rel)
            self.assertTrue(os.path.isfile(os.path.join(td, dup_rel)))
            win._open_chapter_rel("Arc 1/ch1.md")

            # Rename (verifying timeline chapter path migration) & safe delete
            timeline_view.save_story_timeline(
                td,
                {
                    "characters": [],
                    "points": [{"id": "p1", "time_label": "Day 1", "title": "Start", "chapters": ["Arc 1/ch1.md"], "chapter_rel": "Arc 1/ch1.md", "locations": {}, "notes": ""}],
                },
            )
            with patch.object(QInputDialog, "getText", return_value=("ch_renamed", True)):
                win.rename_item_by_rel("Arc 1/ch1.md")
            self.assertEqual(win.current_rel_path, "Arc 1/ch_renamed.md")
            migrated_tl = timeline_view.load_story_timeline(td)
            self.assertEqual(migrated_tl["points"][0]["chapters"], ["Arc 1/ch_renamed.md"])
            self.assertEqual(migrated_tl["points"][0]["chapter_rel"], "Arc 1/ch_renamed.md")

            def _fake_trash(path):
                os.remove(path) if os.path.isfile(path) else shutil.rmtree(path)
                return True

            with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes), patch.object(QFile, "moveToTrash", side_effect=_fake_trash):
                win.delete_current_item()
            self.assertIsNone(win.current_rel_path)

            # Help / User Guide covers all core reference pages, all 11 modes, and key features
            help_pages = win._build_help_pages()
            help_titles = [t for t, _ in help_pages]
            for req in ("Overview & Shortcuts", "Markers, [[Links]] & #Tags", "Editor, Panels & Tools", "What's Changed"):
                self.assertIn(req, help_titles)
            self.assertEqual(len(help_pages), 4 + len(modes.MODE_ORDER))
            combined_help = "\n".join(md for _, md in help_pages)
            for term in (
                "[[TODO:", "Ctrl + Shift + M", "Ctrl + P", "Ctrl + Shift + A",
                "Backlinks", "Typewriter", "Snapshots", "Ignore", "Copy as Clean HTML",
                "Ctrl + Tab", "Ctrl + W", "Workspace Tab Bar",
            ):
                self.assertIn(term, combined_help)

            # Workspace Tab Bar: open multi-project/multi-mode tabs, switch, prevent dups, close & min width
            win._open_chapter_rel("Arc 1/ref.md")
            self.assertEqual(len(win.workspace_sessions), 1)
            with tempfile.TemporaryDirectory() as uni_td:
                essay_dir = os.path.join(uni_td, "230.111")
                os.makedirs(essay_dir, exist_ok=True)
                with open(os.path.join(essay_dir, "essay.md"), "w", encoding="utf-8") as f:
                    f.write("University essay draft.\n")
                t2 = win.add_workspace_tab(mode="uni", folder=uni_td)
                self.assertEqual(t2, 1)
                self.assertEqual(len(win.workspace_sessions), 2)
                self.assertEqual(win.app_mode, "uni")
                self.assertEqual(win.tracker.root_folder, os.path.abspath(uni_td))
                # Duplicate prevention switches back to existing tab
                dup_idx = win.add_workspace_tab(mode="uni", folder=uni_td)
                self.assertEqual(dup_idx, 1)
                self.assertEqual(len(win.workspace_sessions), 2)
                # Cycle back to novel tab restores mode, project & active chapter
                win.cycle_workspace_tab(-1)
                self.assertEqual(win.app_mode, "book")
                self.assertEqual(win.tracker.root_folder, os.path.abspath(td))
                self.assertEqual(win.current_rel_path, "Arc 1/ref.md")
                # Closing tab 1 returns cleanly to single novel tab
                win.close_workspace_tab(1)
                self.assertEqual(len(win.workspace_sessions), 1)
                self.assertEqual(win.app_mode, "book")

            # Companion Window (2nd Screen): group all panels, switch Side-by-Side/Tabbed, dock back
            win.send_all_panels_to_companion()
            self.assertIsNotNone(win._companion_win)
            self.assertFalse(win._companion_win.isHidden())
            self.assertEqual(win.panel_layout["chapters"], "companion")
            self.assertEqual(win.panel_layout["notes"], "companion")
            self.assertEqual(win.panel_layout["timeline"], "companion")
            win._companion_win.set_arrangement("tabs")
            self.assertEqual(win._companion_win.tab_view.count(), 3)
            win._companion_win.set_arrangement("split")
            self.assertEqual(win._companion_win.split_view.count(), 3)
            win.dock_all_companion_panels()
            self.assertEqual(win.panel_layout, {"chapters": "left", "notes": "right", "timeline": "bottom"})
            self.assertTrue(win._companion_win.isHidden())
            # University mode sidebar must shrink cleanly to a narrow width
            win.switch_mode("uni")
            self.assertLessEqual(win.left_box.minimumSizeHint().width(), 140)
            win._update_responsive_panels(left_w=170)
            self.assertEqual(win.new_ch_btn.text(), "+ New")
            self.assertEqual(win.new_lec_btn.text(), "+ Lec")
            win._update_responsive_panels(left_w=320)
            self.assertEqual(win.new_ch_btn.text(), modes.get_mode_cfg("uni")["new_btn"])
            win.switch_mode("book")
            self.assertLessEqual(win.minimumSizeHint().width(), 680)
            win.close()

    def test_spellcheck_capitalization(self):
        from PySide6.QtGui import QTextCharFormat, QTextDocument
        import checker
        from edition import IS_PUBLIC

        # Standalone i and contractions
        hits = checker.find_misspelled_words("Yesterday i thought i'm sure i've seen i'll go if i'd known.")
        words = [h[3] for h in hits]
        self.assertEqual(words, ["i", "i'm", "i've", "i'll", "i'd"])
        self.assertEqual(checker.get_suggestions("i")[0], "I")
        self.assertEqual(checker.get_suggestions("i'm")[0], "I'm")
        self.assertEqual(checker.get_suggestions("i've")[0], "I've")
        self.assertEqual(checker.get_suggestions("i'll")[0], "I'll")
        self.assertEqual(checker.get_suggestions("i'd")[0], "I'd")

        # Lowercase sentence starts & single-letter 'a'
        hits = checker.find_misspelled_words("Hello. the dog ran.\na bird sang.\nthe rain fell.")
        words = [h[3] for h in hits]
        self.assertEqual(words, ["the", "a", "the"])
        self.assertEqual(checker.get_suggestions("the", expected_cap="The")[0], "The")
        self.assertEqual(checker.get_suggestions("a", expected_cap="A")[0], "A")

        # Non-errors: dialogue tags, ellipses, abbreviations, acronyms, backtick code, markers
        clean = (
            '"Stop!" she shouted. "Really?" he asked.\n'
            'We waited... and then left. For e.g. apples or Dr. Smith.\n'
            'The NATO and APA rules use `myVar` and [[todo: fix this]].\n'
            'She may march in the rain with will, rose, and grace.'
        )
        self.assertEqual(checker.find_misspelled_words(clean), [])

        # Proper nouns (universal + Personal-only Sardinia)
        hits = checker.find_misspelled_words("On monday in january we studied english in london.")
        self.assertEqual([h[3] for h in hits], ["monday", "january", "english", "london"])
        self.assertEqual(checker.get_suggestions("monday")[0], "Monday")
        self.assertEqual(checker.get_suggestions("january")[0], "January")
        self.assertEqual(checker.get_suggestions("english")[0], "English")
        self.assertEqual(checker.get_suggestions("london")[0], "London")
        if not IS_PUBLIC and edition.load_personal_overlay().get("proper_nouns"):
            s_hits = checker.find_misspelled_words("She sailed to sardinia near oristano.")
            self.assertEqual([h[3] for h in s_hits], ["sardinia", "oristano"])
            self.assertEqual(checker.get_suggestions("sardinia")[0], "Sardinia")

        # Inverted / mixed caps
        hits = checker.find_misspelled_words("We saw THis and THe and hEllo today.")
        self.assertEqual([h[3] for h in hits], ["THis", "THe", "hEllo"])
        self.assertEqual(checker.get_suggestions("THis")[0], "This")
        self.assertEqual(checker.get_suggestions("THe")[0], "The")
        self.assertEqual(checker.get_suggestions("hEllo")[0], "hello")

        # SpellHighlighter underlines capitalization errors
        doc = QTextDocument("Yesterday i saw monday and THis.")
        hl = checker.SpellHighlighter(doc)
        hl.rehighlight()
        blk = doc.firstBlock()
        ranges = blk.layout().formats()
        underlined = []
        for r in ranges:
            if r.format.underlineStyle() == QTextCharFormat.SpellCheckUnderline:
                underlined.append(blk.text()[r.start:r.start + r.length])
        self.assertEqual(underlined, ["i", "monday", "THis"])

        # Fast suggestion lookup on longer words (no multi-second edit_distance_2 stall)
        import time
        t0 = time.perf_counter()
        s_long = checker.get_suggestions("supercalifragil")
        dt_long = (time.perf_counter() - t0) * 1000
        self.assertLess(dt_long, 400.0)
        self.assertIsInstance(s_long, list)
        if not IS_PUBLIC:
            t1 = time.perf_counter()
            s_sard = checker.get_suggestions("Sardiniaaa")
            dt_sard = (time.perf_counter() - t1) * 1000
            self.assertLess(dt_sard, 400.0)
            self.assertTrue(any(w in s_sard for w in ("Sardinia", "Sardinian")))

    def test_minor_autocorrect_and_custom_plurals(self):
        import json
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QKeyEvent
        import checker
        from edition import IS_PUBLIC

        # Plural & possessive forms for personal overlay words (when loaded locally)
        if not IS_PUBLIC and edition.load_personal_overlay().get("personal_words"):
            for w in ("Oristano's", "judicates", "judicate's"):
                self.assertFalse(checker.is_unknown_word(w), f"Expected '{w}' to be valid")

        # Newly added custom words automatically allow plural and possessive forms
        orig_dict = checker._CUSTOM_DICT_PATH
        try:
            with tempfile.TemporaryDirectory() as td:
                checker._CUSTOM_DICT_PATH = os.path.join(td, "custom_dict.json")
                checker.add_custom_word("zephyrite")
                self.assertFalse(checker.is_unknown_word("zephyrite"))
                self.assertFalse(checker.is_unknown_word("zephyrites"))
                self.assertFalse(checker.is_unknown_word("zephyrite's"))
                with open(checker._CUSTOM_DICT_PATH, "r", encoding="utf-8") as f:
                    saved = json.load(f)
                self.assertEqual(saved, ["zephyrite"])
                # Also verify -y and -s pluralization helper
                self.assertIn("valdries", checker._expand_custom_forms("valdry"))
                self.assertIn("valdrys", checker._expand_custom_forms("valdry"))
                self.assertIn("torreses", checker._expand_custom_forms("torres"))

                # Custom proper noun preserves case and populates _PROPER_NOUN_MAP
                checker.add_custom_word("Zorvath")
                self.assertFalse(checker.is_unknown_word("Zorvath"))
                self.assertFalse(checker.is_unknown_word("Zorvaths"))
                self.assertFalse(checker.is_unknown_word("Zorvath's"))
                self.assertEqual(checker.check_word_capitalization("zorvath"), "Zorvath")
                self.assertEqual(checker.check_word_capitalization("zorvaths"), "Zorvaths")
                with open(checker._CUSTOM_DICT_PATH, "r", encoding="utf-8") as f:
                    saved2 = json.load(f)
                self.assertIn("Zorvath", saved2)
        finally:
            checker._CUSTOM_DICT_PATH = orig_dict
            checker._PROPER_NOUN_MAP.pop("zorvath", None)

        # YAML title/subtitle Title-case tokens populate _PROPER_NOUN_MAP in Personal
        if not IS_PUBLIC:
            with tempfile.TemporaryDirectory() as td:
                ch_dir = os.path.join(td, "Chapters")
                notes_dir = os.path.join(td, "Assorted notes")
                os.makedirs(ch_dir)
                os.makedirs(notes_dir)
                with open(os.path.join(notes_dir, "lore.md"), "w", encoding="utf-8") as f:
                    f.write("---\ntitle: Kaelen\nsubtitle: Vaelor\n---\nText.\n")
                checker.load_project_lore_words(ch_dir)
                self.assertEqual(checker.check_word_capitalization("kaelen"), "Kaelen")
                self.assertEqual(checker.check_word_capitalization("vaelor"), "Vaelor")
                checker._PROPER_NOUN_MAP.pop("kaelen", None)
                checker._PROPER_NOUN_MAP.pop("vaelor", None)

        # 'cant' removed from contraction auto-correct map; apostrophe-aware selection works
        self.assertIsNone(checker.get_minor_autocorrect("cant", "Thieves cant.", 8, "."))
        self.assertEqual(checker.select_word_span_at("Then i'm gone", 6), (5, 8, "i'm"))

        # Minor auto-correct: apostrophes & capitalisation only, never full-word swaps
        self.assertEqual(checker.get_minor_autocorrect("dont", "We dont go.", 3, " "), "don't")
        self.assertEqual(checker.get_minor_autocorrect("im", "Wait im here.", 5, " "), "I'm")
        self.assertEqual(checker.get_minor_autocorrect("Dont", "Dont go.", 0, " "), "Don't")
        self.assertEqual(checker.get_minor_autocorrect("dont", "dont go.", 0, " "), "Don't")
        self.assertEqual(checker.get_minor_autocorrect("i", "Then i left.", 5, " "), "I")
        self.assertEqual(checker.get_minor_autocorrect("monday", "On monday.", 3, "."), "Monday")
        self.assertEqual(checker.get_minor_autocorrect("THis", "See THis.", 4, "."), "This")
        self.assertEqual(checker.get_minor_autocorrect("the", "the end.", 0, " "), "The")

        # Never auto-correct full-word typos, ambiguous real words, or single letter before '.'
        for skip_w in ("teh", "speling", "ill", "well", "were", "shed", "lets", "its"):
            self.assertIsNone(checker.get_minor_autocorrect(skip_w, f"We {skip_w} go.", 3, " "), f"Should skip {skip_w}")
        self.assertIsNone(checker.get_minor_autocorrect("i", "For i.", 4, "."))

        # Live editor hook via MainWindow.eventFilter
        with tempfile.TemporaryDirectory() as td:
            win = quire_main.QuireWindow(td)
            win.auto_minor_correct = True
            win.editor.setPlainText("We dont")
            cur = win.editor.textCursor()
            cur.movePosition(QTextCursor.End)
            win.editor.setTextCursor(cur)
            ev = QKeyEvent(QKeyEvent.KeyPress, Qt.Key_Space, Qt.NoModifier, " ")
            handled = win.eventFilter(win.editor, ev)
            self.assertFalse(handled)
            self.assertEqual(win.editor.toPlainText(), "We don't")

            win.editor.setPlainText("Wait im")
            cur = win.editor.textCursor()
            cur.movePosition(QTextCursor.End)
            win.editor.setTextCursor(cur)
            win.eventFilter(win.editor, ev)
            self.assertEqual(win.editor.toPlainText(), "Wait I'm")

            win.editor.setPlainText("A teh")
            cur = win.editor.textCursor()
            cur.movePosition(QTextCursor.End)
            win.editor.setTextCursor(cur)
            win.eventFilter(win.editor, ev)
            self.assertEqual(win.editor.toPlainText(), "A teh")
            win.close()

    def test_nested_folders_and_worldbuilding_vault(self):
        with tempfile.TemporaryDirectory() as td:
            # 3-layer nested project hierarchy
            os.makedirs(os.path.join(td, "World", "Locations", "Oristano"))
            os.makedirs(os.path.join(td, "World", "Locations", "Cagliari"))
            with open(os.path.join(td, "World", "Overview.md"), "w", encoding="utf-8") as f:
                f.write("one two\n")
            with open(os.path.join(td, "World", "Locations", "Oristano", "Cathedral.md"), "w", encoding="utf-8") as f:
                f.write("one two three\n")
            with open(os.path.join(td, "World", "Locations", "Cagliari", "Port.md"), "w", encoding="utf-8") as f:
                f.write("one two three four\n")
            with open(os.path.join(td, "Draft.md"), "w", encoding="utf-8") as f:
                f.write("alpha\n")

            win = quire_main.QuireWindow(td)
            self.assertLessEqual(win.minimumSizeHint().width(), 680)

            # Verify true nested QTreeWidgetItem hierarchy (World -> Locations -> Oristano -> Cathedral)
            top_names = [win.tree.topLevelItem(i).text(0) for i in range(win.tree.topLevelItemCount())]
            self.assertIn("World", top_names)
            self.assertNotIn("World/Locations/Oristano", top_names)
            world_item = [win.tree.topLevelItem(i) for i in range(win.tree.topLevelItemCount()) if win.tree.topLevelItem(i).text(0) == "World"][0]
            self.assertEqual(world_item.text(1), "9")
            locs_item = [world_item.child(i) for i in range(world_item.childCount()) if world_item.child(i).text(0) == "Locations"][0]
            self.assertEqual(locs_item.text(1), "7")
            ori_item = [locs_item.child(i) for i in range(locs_item.childCount()) if locs_item.child(i).text(0) == "Oristano"][0]
            self.assertEqual(ori_item.data(0, quire_main.FOLDER_ROLE), os.path.join("World", "Locations", "Oristano"))
            self.assertEqual(ori_item.text(1), "3")
            self.assertEqual(ori_item.child(0).text(0), "Cathedral")

            # Live word update rolls up through every ancestor folder
            cath_rel = os.path.join("World", "Locations", "Oristano", "Cathedral.md")
            win.tracker.data["file_totals"][cath_rel] = 10
            win._update_tree_row_words(cath_rel, 10)
            self.assertEqual(ori_item.text(1), "10")
            self.assertEqual(locs_item.text(1), "14")
            self.assertEqual(world_item.text(1), "16")

            # Recursive filter, order, and folder listing
            win._filter_tree("cathedral")
            self.assertFalse(world_item.isHidden())
            self.assertFalse(locs_item.isHidden())
            self.assertFalse(ori_item.isHidden())
            self.assertFalse(ori_item.child(0).isHidden())
            win._filter_tree("")

            order = win._collect_tree_chapter_order()
            self.assertIn(cath_rel, order)
            self.assertIn(os.path.join("World", "Overview.md"), order)
            folders = win._list_all_project_folders()
            self.assertIn(os.path.join("World", "Locations", "Oristano"), folders)

            # Moving a file into a nested subfolder works cleanly
            win._handle_tree_drop("Draft.md", os.path.join("World", "Locations", "Oristano"))
            self.assertTrue(os.path.isfile(os.path.join(td, "World", "Locations", "Oristano", "Draft.md")))

            # Nested Worldbuilding vault (.notes/world/) loads, saves, is excluded from book totals, and resolves [[wiki-links]]
            wv_file = os.path.join(td, ".notes", "world", "Factions", "Arborea", "Bas-Serra.md")
            os.makedirs(os.path.dirname(wv_file), exist_ok=True)
            with open(wv_file, "w", encoding="utf-8") as f:
                f.write("Ruling house of Arborea.\n")
            win._reload_world_vault_tree()
            self.assertEqual(win.world_vault_tree.topLevelItemCount(), 1)
            fac = win.world_vault_tree.topLevelItem(0)
            self.assertEqual(fac.text(0), "Factions")
            arb = fac.child(0)
            self.assertEqual(arb.text(0), "Arborea")
            self.assertEqual(arb.child(0).text(0), "Bas-Serra")

            # Excluded from book word totals
            self.assertNotIn(os.path.join(".notes", "world", "Factions", "Arborea", "Bas-Serra.md"), win.tracker.data["file_totals"])

            # Edit & save inside Worldbuilding vault editor
            rel_wv = os.path.join("Factions", "Arborea", "Bas-Serra.md")
            win._open_world_vault_file(rel_wv)
            win.world_vault_editor.setPlainText("Updated lore text.")
            win._save_world_vault_file()
            with open(wv_file, "r", encoding="utf-8") as f:
                self.assertEqual(f.read(), "Updated lore text.")

            # Resolves via [[wiki-links]] and Ctrl+K candidates
            self.assertIn("Bas-Serra", [n for n, _k in win._collect_wikilink_candidates()])
            self.assertTrue(win._open_wiki_link("Bas-Serra"))
            self.assertIn("Updated lore text.", win.ref_viewer.toPlainText())
            win.close()

    def test_styles_h3_live_inline_and_line_spacing(self):
        from PySide6.QtGui import QTextCharFormat, QTextDocument
        import checker
        import formatting

        # Heading 3 roundtrip (left + aligned)
        self.assertEqual(formatting.parse_block("### Subheading"), ("heading3", "left", "Subheading", 4, 0))
        self.assertEqual(formatting.format_block("heading3", "left", "Subheading"), "### Subheading")
        self.assertEqual(formatting.format_block("heading3", "center", "Subheading"), '<h3 align="center">Subheading</h3>')
        self.assertEqual(formatting.parse_block('<h3 align="center">Subheading</h3>'), ("heading3", "center", "Subheading", 19, 5))

        # Live inline Markdown rendering (bold, italic, strikeout, bold+spellcheck)
        doc = QTextDocument("Plain **bold** *italic* ~~strike~~ **wroong**")
        hl = checker.SpellHighlighter(doc)
        hl.rehighlight()
        blk = doc.firstBlock()
        fmts = blk.layout().formats()
        txt = blk.text()

        def _fmt_at(substr):
            pos = txt.index(substr)
            for r in fmts:
                if r.start <= pos < r.start + r.length:
                    return r.format
            return None

        self.assertTrue(_fmt_at("bold").font().bold())
        self.assertTrue(_fmt_at("italic").font().italic())
        self.assertTrue(_fmt_at("strike").font().strikeOut())
        wroong_f = _fmt_at("wroong")
        self.assertTrue(wroong_f.font().bold())
        self.assertEqual(wroong_f.underlineStyle(), QTextCharFormat.SpellCheckUnderline)

        # TextStylesDialog preset & reset & heading3
        dlg = quire_main.TextStylesDialog(None, formatting.DEFAULT_TEXT_STYLES, 760, "gap", 1.5)
        dlg._apply_preset("Academic 12pt")
        styles, _w, _ps, ls = dlg.get_values()
        self.assertEqual(ls, 2.0)
        self.assertIn("heading3", styles)
        self.assertEqual(styles["body"]["size"], 12)
        dlg._reset_defaults()
        styles2, w2, ps2, ls2 = dlg.get_values()
        self.assertEqual((w2, ps2, ls2), (760, "gap", 1.5))
        self.assertEqual(styles2["heading3"]["size"], formatting.DEFAULT_TEXT_STYLES["heading3"]["size"])
        dlg.close()

        # QuireWindow line spacing, scene break, strikethrough wrap & width
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "ch.md"), "w", encoding="utf-8") as f:
                f.write("Hello world")
            win = quire_main.QuireWindow(td)
            self.assertLessEqual(win.minimumSizeHint().width(), 680)
            win._open_chapter_rel("ch.md")
            win.editor_line_spacing = 2.0
            win._sync_all_block_alignments()
            self.assertAlmostEqual(win.editor.document().firstBlock().blockFormat().lineHeight(), 200.0, delta=0.5)

            cur = win.editor.textCursor()
            cur.setPosition(6)
            cur.setPosition(11, QTextCursor.KeepAnchor)
            win.editor.setTextCursor(cur)
            win.toggle_inline_wrap("~~")
            self.assertEqual(win.editor.toPlainText(), "Hello ~~world~~")

            win.insert_scene_break()
            self.assertIn("\n\n---\n\n", win.editor.toPlainText())
            win.close()

    def test_spellcheck_speed_and_move_propagation(self):
        import time
        import checker
        import timeline_view

        t0 = time.perf_counter()
        _sug = checker.get_suggestions("unrecognisablelongmisspelledword")
        elapsed = time.perf_counter() - t0
        self.assertLess(elapsed, 0.25, f"Spellcheck suggestions too slow: {elapsed:.3f}s")

        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "Arc 1"))
            os.makedirs(os.path.join(td, "Arc 2", "Sub"))
            old_rel = os.path.join("Arc 1", "ch1.md")
            new_rel = os.path.join("Arc 2", "Sub", "ch1.md")
            with open(os.path.join(td, old_rel), "w", encoding="utf-8") as f:
                f.write("# Chapter 1\nSome prose.\n")

            win = quire_main.QuireWindow(td)
            try:
                win.tracker.set_word_cap(old_rel, 2500)
                win.tracker.set_status(old_rel, "To be edited/revised")
                tl_data = {
                    "characters": [],
                    "points": [{"id": "p1", "label": "Day 1", "chapters": [old_rel], "chapter_rel": old_rel, "positions": {}}],
                }
                timeline_view.save_story_timeline(td, tl_data)

                win._handle_tree_drop(old_rel, os.path.join("Arc 2", "Sub"))

                self.assertFalse(os.path.exists(os.path.join(td, old_rel)))
                self.assertTrue(os.path.isfile(os.path.join(td, new_rel)))
                self.assertEqual(win.tracker.get_word_cap(new_rel), 2500)
                self.assertEqual(win.tracker.get_status(new_rel), "To be edited/revised")
                migrated_tl = timeline_view.load_story_timeline(td)
                self.assertIn(new_rel, timeline_view.get_point_chapters(migrated_tl["points"][0]))
                self.assertNotIn(old_rel, timeline_view.get_point_chapters(migrated_tl["points"][0]))
            finally:
                win.close()

    def test_list_continuation_and_spotify_mini_bar(self):
        from PySide6.QtGui import QTextCursor
        from PySide6.QtWidgets import QTextEdit
        import editor_helpers
        import spotify_bar

        # 1. Auto-continuing bullet, checkbox, and numbered lists
        ed = QTextEdit()
        ed.setPlainText("- First point")
        c = ed.textCursor()
        c.movePosition(QTextCursor.End)
        ed.setTextCursor(c)
        self.assertTrue(editor_helpers.apply_list_continuation(ed))
        self.assertEqual(ed.toPlainText(), "- First point\n- ")

        # Pressing Enter on an empty bullet exits the list cleanly
        self.assertTrue(editor_helpers.apply_list_continuation(ed))
        self.assertEqual(ed.toPlainText(), "- First point\n")

        # Indented bullet preserves indentation and marker
        ed.setPlainText("  * Nested item")
        c = ed.textCursor()
        c.movePosition(QTextCursor.End)
        ed.setTextCursor(c)
        self.assertTrue(editor_helpers.apply_list_continuation(ed))
        self.assertEqual(ed.toPlainText(), "  * Nested item\n  * ")

        # Checkbox list continues as unchecked
        ed.setPlainText("- [x] Done task")
        c = ed.textCursor()
        c.movePosition(QTextCursor.End)
        ed.setTextCursor(c)
        self.assertTrue(editor_helpers.apply_list_continuation(ed))
        self.assertEqual(ed.toPlainText(), "- [x] Done task\n- [ ] ")

        # Numbered list increments number
        ed.setPlainText("2. Second step")
        c = ed.textCursor()
        c.movePosition(QTextCursor.End)
        ed.setTextCursor(c)
        self.assertTrue(editor_helpers.apply_list_continuation(ed))
        self.assertEqual(ed.toPlainText(), "2. Second step\n3. ")

        # Plain text line is not hijacked
        ed.setPlainText("Regular paragraph")
        c = ed.textCursor()
        c.movePosition(QTextCursor.End)
        ed.setTextCursor(c)
        self.assertFalse(editor_helpers.apply_list_continuation(ed))

        # 2. Personal Spotify mini-bar with mocked MPRIS backend
        class _FakeSpotify:
            def __init__(self):
                self.state = None
                self.calls = []
                self.volume = 0.65

            def get_state(self):
                return self.state

            def play_pause(self):
                self.calls.append("play_pause")
                return True

            def next_track(self):
                self.calls.append("next")
                return True

            def previous_track(self):
                self.calls.append("prev")
                return True

            def set_volume(self, val):
                self.volume = val
                self.calls.append(("vol", round(val, 2)))
                return True

        fake = _FakeSpotify()
        bar = spotify_bar.SpotifyMiniBar(backend=fake, enabled=True)
        try:
            bar.apply_theme(themes.THEMES["Nordic Slate (Cool Dark)"])
            # Hidden when Spotify is not running
            bar.poll_now()
            self.assertTrue(bar.isHidden())

            # Appears with track/artist and volume when Spotify is playing
            fake.state = {
                "status": "Playing",
                "title": "Time",
                "artist": "Hans Zimmer",
                "album": "Inception",
                "volume": 0.65,
            }
            bar.poll_now()
            self.assertFalse(bar.isHidden())
            self.assertIn("Time", bar.track_lbl._full_text)
            self.assertIn("Hans Zimmer", bar.track_lbl._full_text)
            self.assertEqual(bar.vol_slider.value(), 65)

            # Playback controls & mute/unmute
            bar._on_play_pause()
            bar._on_next()
            bar._on_prev()
            self.assertEqual(fake.calls[:3], ["play_pause", "next", "prev"])

            bar._on_toggle_mute()
            self.assertEqual(bar.vol_slider.value(), 0)
            bar._flush_volume()
            self.assertEqual(fake.volume, 0.0)

            bar._on_toggle_mute()
            self.assertEqual(bar.vol_slider.value(), 65)
            bar._flush_volume()
            self.assertAlmostEqual(fake.volume, 0.65, places=2)

            # User toggle hides cleanly
            bar.set_user_enabled(False)
            self.assertTrue(bar.isHidden())
        finally:
            bar.shutdown()

    def test_audit_fixes_imports_checkboxes_pre_wrap_and_wiki_qol(self):
        # 1. Missing QUrl / QDesktopServices imports fixed on main.py
        self.assertTrue(hasattr(quire_main, "QUrl"))
        self.assertTrue(hasattr(quire_main, "QDesktopServices"))

        # 2. render_markdown_preview_html wraps <pre> lines and renders task checkboxes
        md = "- [ ] Open task\n- [x] Done task\n\n```\n" + ("a" * 80) + "\n```\n"
        html_out = formatting.render_markdown_preview_html(md, theme=themes.THEMES["Nordic Slate (Cool Dark)"])
        self.assertIn("white-space:pre-wrap; word-wrap:break-word;", html_out)
        self.assertIn("&#9744;", html_out)
        self.assertIn("&#9745;", html_out)
        self.assertIn("line-through", html_out)

        # 3. build_release.sh prunes dangling Qt symlinks
        with open(os.path.join(ROOT, "build_release.sh"), "r", encoding="utf-8") as f:
            sh_text = f.read()
        self.assertIn("-xtype l -delete", sh_text)

        # 4. Wiki Browse Mode sidebar-click history + one-click missing page creation + Help docs
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "Start.md"), "w", encoding="utf-8") as f:
                f.write("# Start\nRead [[Second]].\n")
            with open(os.path.join(td, "Second.md"), "w", encoding="utf-8") as f:
                f.write("# Second\nDone.\n")

            win = quire_main.QuireWindow(td)
            win.switch_mode("wiki")
            win.open_project(td)
            win._open_chapter_rel("Start.md")
            win.toggle_read_mode(True)

            # Find Second.md item in tree and click it -> Start.md recorded in Back history
            second_item = None
            for i in range(win.tree.topLevelItemCount()):
                it = win.tree.topLevelItem(i)
                if it.data(0, 0x0100) == "Second.md":  # Qt.UserRole
                    second_item = it
                    break
            self.assertIsNotNone(second_item)
            win.on_tree_clicked(second_item, 0)
            self.assertEqual(win.current_rel_path, "Second.md")
            self.assertEqual(win._wiki_nav_back, ["Start.md"])

            # Create missing wiki page switches to Edit Mode with heading
            self.assertTrue(win._create_missing_wiki_page("New Topic", confirm=False))
            self.assertTrue(os.path.isfile(os.path.join(td, "New Topic.md")))
            self.assertEqual(win.current_rel_path, "New Topic.md")
            self.assertFalse(win._read_mode)
            self.assertIn("# New Topic", win.editor.toPlainText())

            # Help pages cover recent features and shortcuts
            help_blob = "\n".join(md_txt for _title, md_txt in win._build_help_pages())
            for needle in ("Browse Wiki", "Ctrl + Shift + V", "Ctrl + Shift + H", "Auto-Continuing Lists"):
                self.assertIn(needle, help_blob)
            win.close()

    def test_clipboard_image_paste_inline_and_continuous_view(self):
        from PySide6.QtCore import QMimeData, QUrl
        from PySide6.QtGui import QColor, QImage

        with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as src_td:
            ch_p = os.path.join(td, "ch1.md")
            with open(ch_p, "w", encoding="utf-8") as f:
                f.write("Paragraph before.\n")
            arc = os.path.join(td, "Arc 1")
            os.makedirs(arc)
            with open(os.path.join(arc, "ch1.md"), "w", encoding="utf-8") as f:
                f.write("Opening line.\n")
            ext_png = os.path.join(src_td, "map-sketch.png")
            qimg = QImage(180, 100, QImage.Format_ARGB32)
            qimg.fill(QColor("#a6e3a1"))
            self.assertTrue(qimg.save(ext_png, "PNG"))

            win = quire_main.QuireWindow(td)
            win.resize(1100, 760)
            win.show()
            _APP.processEvents()
            win._open_chapter_rel("ch1.md")

            cur = win.editor.textCursor()
            cur.movePosition(cur.MoveOperation.End)
            cur.insertText("\n")
            win.editor.setTextCursor(cur)

            img = QImage(160, 90, QImage.Format_ARGB32)
            img.fill(QColor("#89b4fa"))
            md = QMimeData()
            md.setImageData(img)
            self.assertTrue(win.editor.canInsertFromMimeData(md))
            win.editor.insertFromMimeData(md)
            _APP.processEvents()

            plain = win.editor.toPlainText()
            self.assertNotIn("\ufffc", plain)
            self.assertRegex(plain, r"!\[Pasted image\]\(images/paste_\d+_\d+(?:_\d+)?\.png\)")
            img_dir = os.path.join(td, "images")
            self.assertTrue(os.path.isdir(img_dir))
            saved = [fn for fn in os.listdir(img_dir) if fn.startswith("paste_") and fn.endswith(".png")]
            self.assertEqual(len(saved), 1)

            # Inline preview reserves bottom margin on the Markdown image block
            doc = win.editor.document()
            img_blk = None
            blk = doc.begin()
            while blk.isValid():
                if "![Pasted image]" in blk.text():
                    img_blk = blk
                    break
                blk = blk.next()
            self.assertIsNotNone(img_blk)
            extra = win.editor.inline_image_extra_margin(img_blk)
            self.assertGreater(extra, 80.0)
            self.assertGreaterEqual(img_blk.blockFormat().bottomMargin(), extra)

            # Offscreen paint succeeds cleanly
            pm = win.editor.grab()
            self.assertFalse(pm.isNull())

            # Toggling inline images off resets reserved extra margin to 0
            win.toggle_inline_images(False)
            _APP.processEvents()
            self.assertEqual(win.editor.inline_image_extra_margin(img_blk), 0.0)
            self.assertLess(img_blk.blockFormat().bottomMargin(), 20.0)
            win.toggle_inline_images(True)
            _APP.processEvents()
            self.assertGreater(win.editor.inline_image_extra_margin(img_blk), 80.0)

            # URL file paste inside nested folder copies image and inserts relative path
            win._open_chapter_rel("Arc 1/ch1.md")
            url_md = QMimeData()
            url_md.setUrls([QUrl.fromLocalFile(ext_png)])
            self.assertTrue(win.editor.canInsertFromMimeData(url_md))
            win.editor.insertFromMimeData(url_md)
            _APP.processEvents()

            self.assertIn("![map sketch](../images/map-sketch.png)", win.editor.toPlainText())
            self.assertTrue(os.path.isfile(os.path.join(td, "images", "map-sketch.png")))
            win.save_current_chapter()

            # Enter Continuous View and verify inline image margin + QImage paste
            win.toggle_continuous_mode(True, folder="Arc 1")
            _APP.processEvents()
            cblk = win.continuous_widget._blocks_by_rel["Arc 1/ch1.md"]
            self.assertIsNotNone(cblk.editor)
            cdoc = cblk.editor.document()
            cimg_blk = None
            b = cdoc.begin()
            while b.isValid():
                if "![map sketch]" in b.text():
                    cimg_blk = b
                    break
                b = b.next()
            self.assertIsNotNone(cimg_blk)
            self.assertGreater(cblk.editor.inline_image_extra_margin(cimg_blk), 90.0)
            self.assertGreaterEqual(cimg_blk.blockFormat().bottomMargin(), 90.0)
            self.assertFalse(cblk.is_dirty())

            # Toggling inline images inside Continuous View must not crash and updates margins
            win.toggle_inline_images(False)
            _APP.processEvents()
            self.assertEqual(cblk.editor.inline_image_extra_margin(cimg_blk), 0.0)
            win.toggle_inline_images(True)
            _APP.processEvents()
            self.assertGreater(cblk.editor.inline_image_extra_margin(cimg_blk), 90.0)

            # Paste a QImage directly inside Continuous View section
            p_md = QMimeData()
            p_img = QImage(120, 70, QImage.Format_ARGB32)
            p_img.fill(QColor("#f9e2af"))
            p_md.setImageData(p_img)
            cblk.editor.insertFromMimeData(p_md)
            _APP.processEvents()
            self.assertRegex(cblk.editor.toPlainText(), r"!\[Pasted image\]\(\.\./images/paste_\d+_\d+(?:_\d+)?\.png\)")
            self.assertTrue(cblk.is_dirty())
            win.toggle_continuous_mode(False)
            win.close()

    def test_find_bar_scrolls_and_cycles_matches_in_edit_and_read_mode(self):
        with tempfile.TemporaryDirectory() as td:
            filler = "\n".join(f"Filler paragraph line {i} with calm prose." for i in range(60))
            body = (
                f"Opening beacon here.\n{filler}\n"
                f"Middle beacon sits inside.\n{filler}\n"
                f"Final beacon closes the chapter.\n"
            )
            with open(os.path.join(td, "Ch1.md"), "w", encoding="utf-8") as f:
                f.write(body)

            win = quire_main.QuireWindow(td)
            win.resize(980, 520)
            win.show()
            win._open_chapter_rel("Ch1.md")
            _APP.processEvents()

            win.open_find_bar()
            win.doc_find_edit.setText("beacon")
            _APP.processEvents()
            self.assertEqual(win.doc_find_cnt.text(), "1 / 3")
            self.assertEqual(len(win.editor.extraSelections()), 3)
            pos1 = win.editor.textCursor().selectionStart()
            sb1 = win.editor.verticalScrollBar().value()

            # Step forward to match 2 and 3, verifying cursor & scroll advance
            self.assertTrue(win.find_in_doc(forward=True))
            _APP.processEvents()
            self.assertEqual(win.doc_find_cnt.text(), "2 / 3")
            pos2 = win.editor.textCursor().selectionStart()
            sb2 = win.editor.verticalScrollBar().value()
            self.assertGreater(pos2, pos1)
            self.assertGreater(sb2, sb1)

            self.assertTrue(win.find_in_doc(forward=True))
            _APP.processEvents()
            self.assertEqual(win.doc_find_cnt.text(), "3 / 3")
            pos3 = win.editor.textCursor().selectionStart()
            sb3 = win.editor.verticalScrollBar().value()
            self.assertGreater(pos3, pos2)
            self.assertGreater(sb3, sb2)

            # Wrap forward to 1 / 3, then backward to 3 / 3
            self.assertTrue(win.find_in_doc(forward=True))
            self.assertEqual(win.doc_find_cnt.text(), "1 / 3")
            self.assertTrue(win.find_in_doc(forward=False))
            self.assertEqual(win.doc_find_cnt.text(), "3 / 3")

            # Also cycles and highlights inside Reading / Wiki preview browser
            win.toggle_read_mode(True)
            _APP.processEvents()
            win.open_find_bar()
            _APP.processEvents()
            self.assertEqual(win.doc_find_cnt.text(), "1 / 3")
            self.assertEqual(len(win.preview_browser.extraSelections()), 3)
            self.assertTrue(win.find_in_doc(forward=True))
            self.assertEqual(win.doc_find_cnt.text(), "2 / 3")

            # Closing clears highlights
            win.close_find_bar()
            self.assertEqual(len(win.editor.extraSelections()), 0)
            self.assertEqual(len(win.preview_browser.extraSelections()), 0)
            win.close()
