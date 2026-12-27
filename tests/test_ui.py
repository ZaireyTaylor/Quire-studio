from tests._base import *
from tests._base import _APP


class TestMainWindow(QuireWindowTestCase):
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
            for req in ("Overview & Shortcuts", "Markers, [[Links]] & #Tags", "Editor, Panels & Tools"):
                self.assertIn(req, help_titles)
            self.assertEqual(len(help_pages), 3 + len(modes.MODE_ORDER))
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

    def test_window_state_persistence(self):
        quire_main.save_cfg({"window_state": "fullscreen", "window_size": [1280, 720]})
        win = quire_main.QuireWindow()
        self.assertEqual(win._initial_window_state, "fullscreen")
        self.assertEqual([win.width(), win.height()], [1280, 720])
        win.show_with_saved_state()
        self.assertTrue(win.fullscreen_act.isChecked())
        win.close()
        saved = quire_main.load_cfg()
        self.assertIn(saved.get("window_state"), ("fullscreen", "normal", "maximized"))
        self.assertEqual(saved.get("window_size"), [1280, 720])

    def test_campaign_and_journal_modes(self):
        win = quire_main.QuireWindow()
        with tempfile.TemporaryDirectory() as camp_dir, tempfile.TemporaryDirectory() as jour_dir:
            # TTRPG Campaign mode
            win.switch_mode("campaign")
            os.makedirs(os.path.join(camp_dir, "Arc 1"))
            with open(os.path.join(camp_dir, "Arc 1", "Session 1.md"), "w", encoding="utf-8") as f:
                f.write("# Session 1\n\nThe tavern burns.\n")
            win.open_project(camp_dir)
            self.assertEqual(win.notes_tabs.tabText(win.notes_tabs.indexOf(win.chapter_note_tab)), "Session Notes")
            self.assertEqual(win.notes_tabs.tabText(win.notes_tabs.indexOf(win.world_tab)), "Campaign Lore")
            self.assertEqual(win.world_tabs.tabText(0), "NPCs")
            win._open_chapter_rel("Arc 1/Session 1.md")
            self.assertEqual(win.tracker.get_status("Arc 1/Session 1.md"), "Prepping")
            self.assertIn("Session:", win.stats_label.text())
            self.assertIn("Campaign:", win.stats_label.text())
            self.assertNotIn("/100,000", win.stats_label.text())
            # Campaign toolkit, strip, GM secret export stripping, wiki-links, image viewer & random tables
            self.assertFalse(win.campaign_strip.isHidden())
            self.assertTrue(win.campaign_menu.menuAction().isVisible())
            win._step_campaign_day(1)
            self.assertIn("Day 2", win.cal_date_edit.text())

            d_res = ttrpg_tools.roll_dice("1d20+5")
            self.assertTrue(6 <= d_res["total"] <= 25)
            d_adv = ttrpg_tools.roll_dice("2d20kh1")
            self.assertEqual(len(d_adv["rolls"]), 2)
            self.assertEqual(d_adv["total"], max(d_adv["rolls"]))
            d_dis = ttrpg_tools.roll_dice("2d20kl1")
            self.assertEqual(d_dis["total"], min(d_dis["rolls"]))
            d_pct = ttrpg_tools.roll_dice("1d100")
            self.assertTrue(1 <= d_pct["total"] <= 100)
            d_pool = ttrpg_tools.roll_dice("4d6kh3")
            self.assertEqual(len(d_pool["rolls"]), 4)
            import random as _rand
            d_exp = ttrpg_tools.roll_dice("1d10!", rng=_rand.Random(7))
            self.assertGreaterEqual(d_exp["total"], 1)

            tbls = ttrpg_tools.extract_rollable_tables("## Rumours\n- King is ill\n- Dragon seen\n")
            self.assertEqual(len(tbls), 1)
            self.assertEqual(len(tbls[0][1]), 2)

            gm_dlg = ttrpg_tools.CampaignToolsDialog(win, camp_dir, get_active_text=lambda: "## Rumours\n- A\n- B\n")
            gm_dlg.add_combatant("Goblin", init=12, hp=7, ac=13)
            gm_dlg.add_combatant("Knight", init=18, hp=30, ac=17)
            gm_dlg.sort_initiative()
            self.assertEqual(gm_dlg.data["combatants"][0]["name"], "Knight")
            gm_dlg.next_turn()
            gm_dlg.next_turn()
            self.assertEqual(gm_dlg.data["round"], 2)
            gm_dlg.add_party_member("Lyra")
            gm_dlg.add_clock("Alarm", segments=4)
            gm_dlg.close()

            gm_txt = "Meet [[Lyra]] at dawn.\n[[GM: Secret DC 15 trap!]]\n[[SECRET: Hidden traitor]]\n"
            self.assertNotIn("Secret DC 15", formatting.strip_gm_blocks(gm_txt))
            self.assertIn("Meet Lyra at dawn.", formatting.strip_inline_markers(formatting.strip_gm_blocks(gm_txt)))
            with open(os.path.join(camp_dir, "Arc 1", "Lyra.md"), "w", encoding="utf-8") as f:
                f.write("# Lyra\nScout.")
            with open(os.path.join(camp_dir, "Arc 1", "Session 1.md"), "w", encoding="utf-8") as f:
                f.write(gm_txt)
            handout_md = exporter.compile_export_markdown(camp_dir, scope="chapter", chapter_rel="Arc 1/Session 1.md", strip_gm=True)
            self.assertNotIn("Secret DC 15", handout_md)
            self.assertIn("Meet Lyra at dawn.", handout_md)

            self.assertTrue(win._open_wiki_link("Lyra"))
            self.assertIn("Scout.", win.ref_viewer.toPlainText())
            # Map / handout image viewer inside Split Reference pane
            map_p = os.path.join(camp_dir, "Arc 1", "map.svg")
            with open(map_p, "w", encoding="utf-8") as f:
                f.write('<svg xmlns="http://www.w3.org/2000/svg" width="80" height="80"><rect width="80" height="80" fill="#446688"/></svg>')
            win._refresh_ref_combo()
            win.ref_combo.setCurrentIndex(win.ref_combo.findData("Arc 1/map.svg"))
            self.assertIs(win.ref_stack.currentWidget(), win.ref_img_wrap)
            self.assertIsNotNone(win._ref_image_pixmap)

            # First-run modes dialog & filtering
            fr_dlg = quire_main.FirstRunModesDialog(win, ["book", "campaign"])
            self.assertEqual(fr_dlg.get_selected_modes(), ["book", "campaign"])
            fr_dlg.close()
            win._apply_enabled_modes(["book", "campaign"], save=False)
            self.assertFalse(win.mode_actions["uni"].isVisible())
            self.assertTrue(win.mode_actions["campaign"].isVisible())
            self.assertFalse(win._welcome_mode_btns["journal"].isVisible())
            win._apply_enabled_modes(list(quire_main.MODE_ORDER), save=False)

            # Daily Journal mode + one-click Today's Entry
            win.switch_mode("journal")
            win.open_project(jour_dir)
            self.assertEqual(win.new_ch_btn.text(), "+ Today")
            self.assertEqual(win.notes_tabs.tabText(win.notes_tabs.indexOf(win.chapter_note_tab)), "Entry Notes")
            self.assertEqual(win.notes_tabs.tabText(win.notes_tabs.indexOf(win.world_tab)), "Commonplace")
            win.create_new_chapter()
            today = datetime.date.today()
            expected_rel = os.path.join(today.strftime("%Y-%m"), f"{today.isoformat()}.md")
            self.assertEqual(win.current_rel_path, expected_rel)
            self.assertTrue(os.path.isfile(os.path.join(jour_dir, expected_rel)))
            self.assertEqual(win.tracker.get_status(expected_rel), "Reflection")
            self.assertIn("Streak:", win.stats_label.text())

            # Verify all 11 modes have guides, SVG icons, metrics helpers & clean switching
            import modes as _modes
            self.assertEqual(len(_modes.MODE_ORDER), 11)
            for m_id in _modes.MODE_ORDER:
                self.assertIn(m_id, _modes.MODE_GUIDES)
                self.assertGreater(len(_modes.MODE_GUIDES[m_id]), 80)
                ic_fp = quire_main._asset_path(f"mode_{m_id}.svg")
                self.assertTrue(os.path.isfile(ic_fp), f"Missing icon for {m_id}")
                self.assertFalse(quire_main.QIcon(ic_fp).pixmap(32, 32).isNull())
                win.switch_mode(m_id)
                self.assertEqual(win.app_mode, m_id)
                self.assertLessEqual(win.minimumSizeHint().width(), 680)
            win.switch_mode("journal")
            self.assertGreater(_modes.estimate_syllables("hello beautiful world"), 5)
            self.assertGreater(_modes.flesch_kincaid_grade("Simple words make clear sentences. Short writing reads easily."), 0.0)
            ns = _modes.count_narrative_stats("HERO: Go!\n[[CHOICE: Run]]\n[[CHOICE: Stay]]\n")
            self.assertEqual(ns, {"choices": 2, "dialogue_lines": 1})
            with open(os.path.join(jour_dir, "target.md"), "w", encoding="utf-8") as f:
                f.write("# Target\n")
            with open(os.path.join(jour_dir, "linker.md"), "w", encoding="utf-8") as f:
                f.write("See [[target]].\nNotes about #worldbuilding and #draft-1.\n")
            self.assertEqual(_modes.count_backlinks(jour_dir, "target.md"), 1)

            # Option 2 shared tools: BibTeX parser, Backlinks & #Tags browser, Submissions, Syllables, Clean HTML, Dialogue CSV
            bib = (
                "@article{smith2024,\n"
                "  author = {Smith, Jane and Doe, John},\n"
                "  title = {Harbour Light},\n"
                "  journal = {NZ Review},\n"
                "  year = {2024},\n"
                "  volume = {12},\n"
                "  number = {3},\n"
                "  pages = {10--25},\n"
                "  doi = {10.1000/xyz}\n"
                "}\n"
            )
            bib_entries = studio_tools.parse_bibtex_entries(bib)
            self.assertEqual(len(bib_entries), 1)
            self.assertEqual(bib_entries[0]["author"], "Smith, Jane; Doe, John")
            self.assertEqual(bib_entries[0]["pages"], "10-25")

            bl_hits = studio_tools.find_backlinks(jour_dir, "target.md")
            self.assertEqual(len(bl_hits), 1)
            self.assertEqual(bl_hits[0][0], "linker.md")
            tag_map = studio_tools.collect_project_tags(jour_dir)
            self.assertIn("#worldbuilding", tag_map)
            self.assertIn("#draft-1", tag_map)
            bt_dlg = studio_tools.BacklinksTagsDialog(win, jour_dir, "target.md")
            self.assertEqual(bt_dlg.bl_tbl.rowCount(), 1)
            bt_dlg.close()

            sub_dlg = studio_tools.SubmissionsDialog(win, jour_dir, default_story="Story A")
            sub_dlg.add_entry(market="Apex")
            sub_dlg.close()
            self.assertEqual(studio_tools.load_submissions(jour_dir)[0]["market"], "Apex")

            syl_dlg = studio_tools.SyllableBreakdownDialog(win, "Hello world\nGentle rain")
            syl_dlg.close()

            win.editor.setPlainText("# Post\nHello **world** [[TODO: trim]].\n")
            html_out = win.copy_as_clean_html()
            self.assertIn("Post", html_out)
            self.assertNotIn("[[TODO", html_out)

            with open(os.path.join(jour_dir, "scene.md"), "w", encoding="utf-8") as f:
                f.write("HERO: Ready?\nVILLAIN: Never!\n")
            csv_p = os.path.join(jour_dir, "dialogue.csv")
            win.open_project(jour_dir)
            win.export_narrative_dialogue_csv(output_path=csv_p)
            with open(csv_p, "r", encoding="utf-8") as f:
                csv_txt = f.read()
            self.assertIn("HERO,Ready?", csv_txt)
            self.assertIn("VILLAIN,Never!", csv_txt)
            self.assertLessEqual(win.minimumSizeHint().width(), 680)

            # Decluttered 5-menu bar, mode-aware visibility & unified PreferencesDialog
            self.assertEqual(len(win.menuBar().actions()), 5)
            self.assertFalse(win.academic_menu.menuAction().isVisible())
            self.assertFalse(win.act_assign_meta.isVisible())
            self.assertFalse(win.act_timeline.isVisible())
            win.switch_mode("uni")
            self.assertTrue(win.academic_menu.menuAction().isVisible())
            self.assertTrue(win.act_assign_meta.isVisible())
            self.assertFalse(win.act_timeline.isVisible())
            win.switch_mode("book")
            self.assertFalse(win.academic_menu.menuAction().isVisible())
            self.assertTrue(win.act_timeline.isVisible())
            prefs = quire_main.PreferencesDialog(win)
            pvals = prefs.get_values()
            self.assertIn("theme", pvals)
            self.assertIn("shortcuts", pvals)
            self.assertIn("panel_layout", pvals)
            prefs.close()
            win.close()

    def test_public_edition_isolation_and_generic_cover(self):
        pub = edition.get_edition_profile("public")
        per = edition.get_edition_profile("personal")
        self.assertEqual(pub["app_name"], "Quire Studio")
        self.assertEqual(per["app_name"], "Quire Personal")
        self.assertEqual(per["binary_name"], "QuirePersonal")
        self.assertEqual(per["widget_binary_name"], "QuirePersonalWidget")
        self.assertEqual(per["widget_header"], "QUIRE PERSONAL")
        self.assertEqual(per["cfg_filename"], "quire.json")
        self.assertEqual(per["dict_filename"], "quire_dict.json")
        self.assertTrue(modes.MODES["book"]["window_title"].startswith("Quire Personal"))
        self.assertEqual(pub["cfg_filename"], "quire-studio.json")
        self.assertEqual(pub["dict_filename"], "quire-studio_dict.json")
        self.assertNotEqual(pub["cfg_filename"], per["cfg_filename"])
        self.assertNotEqual(pub["dict_filename"], per["dict_filename"])
        for k, v in pub.items():
            if isinstance(v, str):
                low = v.lower()
                for forbidden in ("massey", "cachyos", "bazzite", "gdrive:"):
                    self.assertNotIn(forbidden, low, f"Personal term {forbidden!r} leaked in public[{k}]")
        # Generic institution cover generation & stripping
        cov = exporter._build_massey_cover("Essay 1", 1200, {"institution": "Example University", "name": "Alex"}, "\n")
        self.assertTrue(cov.startswith("# EXAMPLE UNIVERSITY"))
        full_doc = cov + "\n\n\\pagebreak\n\nOne two three four."
        self.assertEqual(tracker.count_words(full_doc, exclude_cover=True), 4)
        # Blank institution omits the university heading cleanly
        cov_blank = exporter._build_massey_cover("Essay 1", 1200, {"institution": "", "name": "Alex"}, "\n")
        self.assertNotIn("MASSEY", cov_blank.upper())
        # Subprocess check confirms QUIRE_EDITION=public isolates config, dict, and window titles
        env = dict(os.environ, QUIRE_EDITION="public", QT_QPA_PLATFORM="offscreen")
        out = subprocess.check_output(
            [
                sys.executable, "-B", "-c",
                "import json, main, modes, checker, themes, antigrav_bridge; print(json.dumps({"
                "'cfg': main.CFG_PATH, "
                "'dict': checker._CUSTOM_DICT_PATH, "
                "'uni': modes.MODES['uni']['window_title'], "
                "'themes': list(themes.THEMES.keys()), "
                "'presets': list(antigrav_bridge.REVIEW_PRESETS.keys())"
                "}))",
            ],
            env=env, text=True,
        )
        import json as _json
        info = _json.loads(out)
        self.assertTrue(info["cfg"].endswith("quire-studio.json"))
        self.assertTrue(info["dict"].endswith("quire-studio_dict.json"))
        # Verify legacy config migration copies scriptorium.json -> quire.json once without clobbering
        with tempfile.TemporaryDirectory() as td_home:
            cfg_dir = os.path.join(td_home, ".config")
            os.makedirs(cfg_dir, exist_ok=True)
            leg = os.path.join(cfg_dir, "scriptorium.json")
            dst = os.path.join(cfg_dir, "quire.json")
            with open(leg, "w", encoding="utf-8") as f:
                f.write('{"theme": "Warm Sepia"}')
            with patch.dict(os.environ, {"HOME": td_home}):
                self.assertTrue(edition.migrate_legacy_config_file(dst, "scriptorium.json"))
                self.assertTrue(os.path.isfile(dst))
                self.assertFalse(edition.migrate_legacy_config_file(dst, "scriptorium.json"))
        # Verify all bundled SVG assets exist and render as non-null pixmaps
        for fname in (
            "quire.svg", "quire-studio.svg",
            "mode_book.svg", "mode_uni.svg", "mode_campaign.svg", "mode_journal.svg",
        ):
            fp = quire_main._asset_path(fname)
            self.assertTrue(os.path.isfile(fp), f"Missing asset: {fp}")
            pm = quire_main.QIcon(fp).pixmap(64, 64)
            self.assertFalse(pm.isNull(), f"SVG failed to render: {fname}")

        self.assertTrue(info["uni"].startswith("Quire Studio"))
        self.assertNotIn("Massey", info["uni"])
        self.assertNotIn("Sardinia Parchment (Light)", info["themes"])
        self.assertNotIn("Arborea Night (Dark)", info["themes"])
        self.assertNotIn("Sardinia 1347 Craft & Continuity Audit", info["presets"])

        # Diagnostic regression checks: atomic writes, uppercase .MD, rclone --filter rules
        with tempfile.TemporaryDirectory() as td:
            jpath = os.path.join(td, "state.json")
            tpath = os.path.join(td, "note.txt")
            edition.atomic_write_json(jpath, {"ok": True, "text": "Kia ora — māori"})
            edition.atomic_write_text(tpath, "Line one\nLine two\n")
            with open(jpath, "r", encoding="utf-8") as f:
                self.assertEqual(_json.load(f), {"ok": True, "text": "Kia ora — māori"})
            with open(tpath, "r", encoding="utf-8") as f:
                self.assertEqual(f.read(), "Line one\nLine two\n")
            self.assertFalse(any(fn.endswith(".tmp") for fn in os.listdir(td)))

            arc = os.path.join(td, "Arc 1")
            os.makedirs(arc, exist_ok=True)
            with open(os.path.join(arc, "UPPER.MD"), "w", encoding="utf-8") as f:
                f.write("Uppercase markdown body.\n")
            _t, docs = antigrav_bridge.collect_scope_documents(td, scope="book")
            self.assertTrue(any(rel.endswith("UPPER.MD") for rel, _ in docs))
            compiled = exporter.compile_export_markdown(td, scope="book")
            self.assertIn("Uppercase markdown body.", compiled)

        self.assertIn("--filter", backup.RCLONE_FILTER_ARGS)
        self.assertNotIn("--include", backup.RCLONE_FILTER_ARGS)
        self.assertNotIn("--exclude", backup.RCLONE_FILTER_ARGS)

    def test_sardinia_personal_touches(self):
        # Personal overlay loads optional private themes, presets, and dictionary terms locally
        overlay = edition.load_personal_overlay()
        self.assertIsInstance(overlay, dict)
        for tname in (overlay.get("themes") or {}):
            self.assertIn(tname, themes.THEMES)
        for pname in (overlay.get("review_presets") or {}):
            self.assertIn(pname, antigrav_bridge.REVIEW_PRESETS)

        if checker._SPELL is not None:
            for w in list(overlay.get("personal_words") or ())[:5]:
                self.assertIn(w.lower(), checker._SPELL)

        # Craft Guide mechanical checks catch common dialogue & punctuation issues
        sample = (
            '"Mara, come here", her mother called.\n'
            '"Two days should be enough..." He said idly.\n'
            'Still avoiding that gaze she replied. "Yes, Mother."\n'
            'Sailors swarmed across the rigging , worried.\n'
            'The log book in his hand. his eyeglasses pinched.\n'
        )
        g_issues = checker.check_grammar(sample, academic_mode=False)
        joined = "\n".join(g_issues)
        self.assertIn("Comma outside quote", joined)
        self.assertIn("Capitalized dialogue tag", joined)
        self.assertIn("Period before quote after speech verb", joined)
        self.assertIn("Stray space before punctuation", joined)
        self.assertIn("Lowercase start after period", joined)

        # Sibling vault discovery, Character Card hex swatches & Split View wiki-link opening
        with tempfile.TemporaryDirectory() as parent_td:
            ch_dir = os.path.join(parent_td, "Chapters")
            chars_dir = os.path.join(parent_td, "Characters")
            notes_dir = os.path.join(parent_td, "Assorted notes")
            img_dir = os.path.join(parent_td, "Images")
            for d in (ch_dir, chars_dir, notes_dir, img_dir):
                os.makedirs(d, exist_ok=True)
            char_md = (
                "---\n"
                "title: Mara Vance\n"
                "Skin colour: 'Olive, 7D7F2E'\n"
                "Eye colour: 'Amber, e68600'\n"
                "race: 'Forest Kin'\n"
                "Proficiency: 'Herbalism'\n"
                "Birthplace: 'Oakhaven'\n"
                "---\n"
                "## Abilities\n+ Healing herbs\n"
            )
            char_fp = os.path.join(chars_dir, "Mara Vance.md")
            with open(char_fp, "w", encoding="utf-8") as f:
                f.write(char_md)
            with open(os.path.join(notes_dir, "Zorvath.md"), "w", encoding="utf-8") as f:
                f.write("# Zorvath\nAncient lore.\n")
            vdirs = studio_tools.discover_sibling_vault_dirs(ch_dir)
            self.assertEqual(set(vdirs.keys()), {"Characters", "Assorted notes", "Images"})
            theme_sample = next(iter(themes.THEMES.values()))
            card_html = studio_tools.render_character_card_html(char_md, char_fp, [img_dir], theme_sample)
            self.assertIsNotNone(card_html)
            self.assertIn("#7D7F2E", card_html)
            self.assertIn("#e68600", card_html)
            self.assertIn("Mara Vance", card_html)
            learned = checker.load_project_lore_words(ch_dir)
            self.assertGreater(learned, 0)
            if checker._SPELL is not None:
                self.assertIn("zorvath", checker._SPELL)

            # Ctrl+Click wiki-link resolves sibling ../Characters/Mara Vance.md into Split View
            win = quire_main.QuireWindow(ch_dir)
            self.assertTrue(win._open_wiki_link("Mara Vance"))
            self.assertIn("Mara Vance", win.ref_viewer.toPlainText())
            self.assertIn("#7d7f2e", win.ref_viewer.toHtml().lower())

            # Optional local map module (untracked personal extension)
            import importlib.util
            if importlib.util.find_spec("sardinia_map") is not None:
                import sardinia_map
                self.assertEqual(sardinia_map.match_location_name("Porto torres, home"), "Porto Torres")
                self.assertEqual(sardinia_map.match_location_name("Olbia"), "Terranova")
                tl_data = {
                    "characters": [
                        {"id": "c1", "name": "Mara", "color": "#89b4fa"},
                        {"id": "c2", "name": "Elena", "color": "#a6e3a1"},
                    ],
                    "points": [
                        {"id": "p1", "time_label": "Nov 1347", "title": "", "chapters": [], "locations": {}, "notes": "Event in Cagliari and Oristano."},
                        {"id": "p2", "time_label": "Dec 1347", "title": "", "chapters": ["Arc 1/Prologue.md"], "locations": {"c1": "Porto torres, home", "c2": "Oristano"}, "notes": ""},
                        {"id": "p3", "time_label": "Feb 1348", "title": "", "chapters": [], "locations": {"c1": "Fordongianus"}, "notes": "Travel from Fordongianus to Oristano."},
                    ],
                }
                st0 = sardinia_map.compute_map_state_at_timepoint(tl_data, 0)
                self.assertEqual(st0["event_cities"], {"Cagliari", "Oristano"})
                st2 = sardinia_map.compute_map_state_at_timepoint(tl_data, 2)
                self.assertEqual(st2["char_positions"]["c1"]["city"], "Fordongianus")
                self.assertEqual(st2["routes"]["c1"], ["Porto Torres", "Fordongianus"])
                self.assertEqual(st2["char_positions"]["c2"]["city"], "Oristano")
                self.assertTrue(st2["char_positions"]["c2"]["carried_forward"])

                timeline_view.save_story_timeline(ch_dir, tl_data)
                mdlg = sardinia_map.SardiniaMapDialog(None, ch_dir)
                mdlg.set_timepoint_index(2)
                mdlg._on_city_selected("Cagliari")
                mdlg.assign_char_cb.setCurrentIndex(0)
                mdlg.assign_selected_character_here()
                updated_tl = timeline_view.load_story_timeline(ch_dir)
                self.assertEqual(updated_tl["points"][2]["locations"]["c1"], "Cagliari")

                parsed_r1 = sardinia_map.parse_location_entry("On road: Porto Torres -> Oristano (60%)")
                self.assertEqual(parsed_r1, {"kind": "road", "from_city": "Porto Torres", "to_city": "Oristano", "progress": 0.6})
                parsed_r2 = sardinia_map.parse_location_entry("Between Porto Torres and Fordongianus")
                self.assertEqual(parsed_r2, {"kind": "road", "from_city": "Porto Torres", "to_city": "Fordongianus", "progress": 0.5})
                wps = sardinia_map.find_road_waypoints("Porto Torres", "Oristano")
                pt_xy = sardinia_map.interpolate_road_point(wps, 0.5)
                self.assertIsNotNone(pt_xy)
                self.assertTrue(0.0 < pt_xy[0] < 1.0 and 0.0 < pt_xy[1] < 1.0)
                mdlg.road_from_cb.setCurrentText("Porto Torres")
                mdlg.road_to_cb.setCurrentText("Oristano")
                mdlg.road_progress_slider.setValue(65)
                mdlg.assign_selected_character_on_road()
                road_tl = timeline_view.load_story_timeline(ch_dir)
                self.assertEqual(road_tl["points"][2]["locations"]["c1"], "On road: Porto Torres -> Oristano (65%)")
                self.assertEqual(mdlg._cur_state["char_positions"]["c1"]["kind"], "road")

                est = sardinia_map.estimate_road_travel(wps)
                self.assertGreater(est["km"], 60)
                self.assertIn("foot", est["summary"])
                self.assertIn("horse", est["summary"])
                mdlg.toggle_play(True)
                self.assertTrue(mdlg.play_btn.isChecked())
                mdlg.toggle_play(False)
                self.assertFalse(mdlg.play_btn.isChecked())
                mdlg.close()
                st_saved = sardinia_map.load_map_state(ch_dir)
                self.assertEqual(st_saved.get("last_timepoint"), 2)

                win.toggle_sardinia_map_companion(True)
                self.assertTrue(win._map_in_companion)
                self.assertIsNotNone(win._companion_win)
                self.assertFalse(win._companion_win.isHidden())
                win.dock_all_companion_panels()
                self.assertFalse(win._map_in_companion)

            # Active workspace tab dirty dot & quick select_workspace_tab
            with open(os.path.join(ch_dir, "ch_qol.md"), "w", encoding="utf-8") as f:
                f.write("Hello world\n")
            win.reload_tree()
            win._open_chapter_rel("ch_qol.md")
            win.is_dirty = True
            win._update_window_title()
            self.assertTrue(win.workspace_tabs.tabText(win._active_tab_idx).startswith("● "))
            win.is_dirty = False
            win._update_window_title()
            self.assertFalse(win.workspace_tabs.tabText(win._active_tab_idx).startswith("● "))

            # Editor selection wrapping: pressing '[' twice wraps [[world]]
            from PySide6.QtCore import Qt
            from PySide6.QtGui import QKeyEvent
            win.editor.setPlainText("Hello world")
            cur = win.editor.textCursor()
            cur.setPosition(6)
            cur.setPosition(11, QTextCursor.KeepAnchor)
            win.editor.setTextCursor(cur)
            ev = QKeyEvent(QKeyEvent.KeyPress, Qt.Key_BracketLeft, Qt.NoModifier, "[")
            win.eventFilter(win.editor, ev)
            win.eventFilter(win.editor, ev)
            self.assertEqual(win.editor.toPlainText(), "Hello [[world]]")

            # Jump to last edit & Ctrl+K wiki-link candidates
            win._last_edit_pos = ("ch_qol.md", 1, 5)
            win.jump_to_last_edit()
            self.assertEqual(win.editor.textCursor().positionInBlock(), 5)
            wl_names = [n for n, _k in win._collect_wikilink_candidates()]
            self.assertIn("Mara Vance", wl_names)
            self.assertIn("ch_qol", wl_names)

            # University mode due-date countdown pill in column 0
            win.switch_mode("uni")
            win.open_project(ch_dir)
            win.tracker.set_due_date("ch_qol.md", datetime.date.today().isoformat())
            win.reload_tree()
            found_due_pill = False
            for i in range(win.tree.topLevelItemCount()):
                if "[DUE]" in win.tree.topLevelItem(i).text(0):
                    found_due_pill = True
                    break
            self.assertTrue(found_due_pill)
            win.switch_mode("book")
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

    def test_bug_reporter_and_crash_log(self):
        from urllib.parse import parse_qs, urlparse
        import bug_reporter

        # Diagnostics never leak the user's home directory path
        home = os.path.expanduser("~")
        diag = bug_reporter.collect_system_diagnostics(
            build_info={"version": "1.2.3", "build_date": "2026-12-22"},
            active_mode="book",
            theme="Catppuccin Mocha",
        )
        for k in ("app_name", "edition", "version", "build_date", "runtime", "os", "desktop", "session", "python", "pyside6", "active_mode", "theme"):
            self.assertIn(k, diag)
            if home and home != "~":
                self.assertNotIn(home, str(diag[k]))

        # Markdown formatting includes/excludes diagnostics properly
        md_with = bug_reporter.format_bug_report_markdown(
            "Scroll glitch", "UI / Panels / Multi-Monitor", "Jumps on resize.", "1. Resize window.",
            diag, crash_tail="RuntimeError: boom", include_diagnostics=True,
        )
        self.assertIn("Scroll glitch", md_with)
        self.assertIn("Jumps on resize.", md_with)
        self.assertIn("#### System Information", md_with)
        self.assertIn("RuntimeError: boom", md_with)

        md_without = bug_reporter.format_bug_report_markdown(
            "Scroll glitch", "UI / Panels / Multi-Monitor", "Jumps on resize.", "",
            diag, crash_tail="RuntimeError: boom", include_diagnostics=False,
        )
        self.assertNotIn("#### System Information", md_without)
        self.assertNotIn("RuntimeError: boom", md_without)

        # GitHub Issue URL strips .git, includes labels=bug, and truncates oversized bodies
        url = bug_reporter.build_github_issue_url(
            "https://github.com/Liam-Taylor74/Scriptorium.git",
            "Crash on save",
            md_with,
            labels=("bug",),
        )
        parsed = urlparse(url)
        self.assertEqual(parsed.netloc, "github.com")
        self.assertEqual(parsed.path, "/Liam-Taylor74/Scriptorium/issues/new")
        qs = parse_qs(parsed.query)
        self.assertEqual(qs["labels"], ["bug"])
        self.assertEqual(qs["title"], ["Crash on save"])
        self.assertIn("Scroll glitch", qs["body"][0])

        long_url = bug_reporter.build_github_issue_url(
            "https://github.com/Liam-Taylor74/Scriptorium.git",
            "Huge log",
            "x" * 20000,
            max_url_len=1200,
        )
        self.assertLessEqual(len(long_url), 1200)
        self.assertIn("truncated", parse_qs(urlparse(long_url).query)["body"][0])

        # Local bug log write & append + crash log read/sanitize
        with tempfile.TemporaryDirectory() as td:
            log_fp = os.path.join(td, "bugs.md")
            bug_reporter.append_local_bug_log("### First bug\nDetails 1", log_path=log_fp)
            bug_reporter.append_local_bug_log("### Second bug\nDetails 2", log_path=log_fp)
            with open(log_fp, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("First bug", content)
            self.assertIn("Second bug", content)

            crash_fp = os.path.join(td, "crash.log")
            bug_reporter._append_crash_entry(f"Traceback in {home}/secret.md\nValueError: bad", log_path=crash_fp)
            tail = bug_reporter.read_recent_crash_log(log_path=crash_fp)
            self.assertIn("ValueError: bad", tail)
            if home and home != "~":
                self.assertNotIn(home, tail)
                self.assertIn("~/secret.md", tail)

            # Dialog builds and updates preview live
            dlg = bug_reporter.BugReportDialog(
                None,
                build_info={"version": "1.2.3", "build_date": "2026-12-22"},
                active_mode="book",
                theme="Catppuccin Mocha",
                crash_log_path=crash_fp,
            )
            dlg.title_edit.setText("Preview title")
            dlg.desc_edit.setPlainText("Preview desc")
            self.assertIn("Preview title", dlg.preview_edit.toPlainText())
            self.assertIn("Preview desc", dlg.preview_edit.toPlainText())
            self.assertIn("ValueError: bad", dlg.preview_edit.toPlainText())
            dlg.close()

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

    def test_corkboard_outline_preview_search_and_updater(self):
        import io
        import tarfile
        import formatting
        import studio_tools
        import updater

        # Updater version parsing, API URL & safe tar extraction
        self.assertEqual(updater.parse_semver("v1.2.10"), (1, 2, 10))
        self.assertTrue(updater.is_newer_version("v1.3.0", "1.2.9"))
        self.assertFalse(updater.is_newer_version("1.2.0", "1.2.0"))
        self.assertEqual(
            updater.github_latest_release_api_url("https://github.com/Liam-Taylor74/Scriptorium.git"),
            "https://api.github.com/repos/Liam-Taylor74/Scriptorium/releases/latest",
        )
        with tempfile.TemporaryDirectory() as td:
            good_tgz = os.path.join(td, "good.tar.gz")
            with tarfile.open(good_tgz, "w:gz") as tf:
                data = b"#!/bin/sh\necho ok\n"
                ti = tarfile.TarInfo("QuireStudio/QuireStudio")
                ti.size = len(data)
                tf.addfile(ti, io.BytesIO(data))
            extracted = updater.safe_extract_tar_gz(good_tgz, os.path.join(td, "out"), expected_binary="QuireStudio")
            self.assertTrue(os.path.isfile(os.path.join(extracted, "QuireStudio")))

            bad_tgz = os.path.join(td, "bad.tar.gz")
            with tarfile.open(bad_tgz, "w:gz") as tf:
                data = b"evil"
                ti = tarfile.TarInfo("../escape.txt")
                ti.size = len(data)
                tf.addfile(ti, io.BytesIO(data))
            with self.assertRaises(ValueError):
                updater.safe_extract_tar_gz(bad_tgz, os.path.join(td, "bad_out"))

        # Markdown-to-HTML preview rendering
        md_sample = (
            "# Title\n\n"
            "Some **bold**, *italic*, ~~old~~ text, [[Lore Page]], and a note[^1].\n\n"
            "| A | B |\n| --- | --- |\n| 1 | 2 |\n\n"
            "[^1]: Footnote detail.\n"
        )
        html_out = formatting.render_markdown_preview_html(md_sample)
        self.assertIn("<h1", html_out)
        self.assertIn("<b>bold</b>", html_out)
        self.assertIn("<i>italic</i>", html_out)
        self.assertIn("<s>old</s>", html_out)
        self.assertIn("href='wikilink:Lore%20Page'", html_out)
        self.assertIn("<table", html_out)
        self.assertIn("Footnote detail.", html_out)

        # Tracker synopsis persistence & rename migration + project search across world vault
        with tempfile.TemporaryDirectory() as td:
            ch_path = os.path.join(td, "Arc 1", "Scene One.md")
            os.makedirs(os.path.dirname(ch_path), exist_ok=True)
            with open(ch_path, "w", encoding="utf-8") as f:
                f.write("# Act One\n\n## Harbour\n\n### Lantern\n\nThe lantern burned bright.\n")
            wv_path = os.path.join(td, ".notes", "world", "Lore Page.md")
            os.makedirs(os.path.dirname(wv_path), exist_ok=True)
            with open(wv_path, "w", encoding="utf-8") as f:
                f.write("Ancient lantern guild.\n")

            hits = studio_tools.search_project_text(td, "lantern")
            self.assertEqual(len(hits), 3)
            self.assertIn("world", {h["source"] for h in hits})
            self.assertIn("project", {h["source"] for h in hits})

            win = quire_main.QuireWindow(td)
            self.assertLessEqual(win.minimumSizeHint().width(), 680)
            rel_ch = os.path.join("Arc 1", "Scene One.md")
            win.tracker.set_synopsis(rel_ch, "Hero arrives at the harbour.")
            self.assertEqual(win.tracker.get_synopsis(rel_ch), "Hero arrives at the harbour.")
            win.tracker.rename_file_metadata(rel_ch, os.path.join("Arc 1", "Scene Two.md"))
            self.assertEqual(win.tracker.get_synopsis(os.path.join("Arc 1", "Scene Two.md")), "Hero arrives at the harbour.")
            win.tracker.rename_file_metadata(os.path.join("Arc 1", "Scene Two.md"), rel_ch)

            # Open doc, check Outline headings, Read mode preview, Corkboard, and sequential footnotes
            win._open_chapter_rel(rel_ch)
            outline_texts = [win.outline_list.item(i).text().strip() for i in range(win.outline_list.count())]
            self.assertEqual(outline_texts, ["Act One", "Harbour", "Lantern"])

            win.toggle_read_mode(True)
            self.assertIs(win.editor_stack.currentWidget(), win.preview_page)
            self.assertIn("lantern burned bright", win.preview_browser.toPlainText().lower())
            win.toggle_read_mode(False)
            self.assertIs(win.editor_stack.currentWidget(), win.editor)

            win.toggle_corkboard_mode(True)
            self.assertIs(win.center_stack.currentWidget(), win.corkboard_widget)
            self.assertEqual(len(win.corkboard_widget._cards), 1)
            self.assertEqual(win.corkboard_widget._cards[0]["synopsis"], "Hero arrives at the harbour.")
            win.toggle_corkboard_mode(False)
            self.assertIs(win.center_stack.currentWidget(), win.editor_splitter)

            win.insert_footnote()
            self.assertIn("[^1]", win.editor.toPlainText())
            self.assertIn("[^1]: ", win.editor.toPlainText())
            win.insert_footnote()
            self.assertIn("[^2]", win.editor.toPlainText())
            win.close()

        # UpdateDialog renders Markdown release notes cleanly in QTextBrowser
        import updater
        upd = updater.UpdateDialog(
            None,
            "1.0.0",
            {"version": "1.1.0", "body": "## Major Changes\n- **Bold item** with `code`\n\n```\nsha256sum\n```"},
        )
        try:
            self.assertLessEqual(upd.width(), 1280)
            self.assertLessEqual(upd.height(), 720)
            upd_html = upd.notes_view.toHtml()
            self.assertIn("Major Changes", upd.notes_view.toPlainText())
            self.assertNotIn("## Major Changes", upd.notes_view.toPlainText())
            self.assertIn("sha256sum", upd_html)
        finally:
            upd.close()

    def test_format_bar_customization_and_hover_minimize(self):
        from PySide6.QtCore import QEvent

        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "doc.md"), "w", encoding="utf-8") as f:
                f.write("Hello world\n")
            win = quire_main.QuireWindow(td)
            self.assertLessEqual(win.minimumSizeHint().width(), 680)

            # PreferencesDialog exposes Format Bar tab, Minimal preset & Show All
            pref = quire_main.PreferencesDialog(win)
            self.assertIn("alignment", pref._fmt_item_chks)
            pref_tabs = pref.findChild(quire_main.QTabWidget)
            pref_tab_labels = [pref_tabs.tabText(i) for i in range(pref_tabs.count())]
            self.assertIn("Writing && Panels", pref_tab_labels)
            self.assertIn("Autosave && Cloud", pref_tab_labels)
            world_tab_labels = [win.world_tabs.tabText(i) for i in range(win.world_tabs.count())]
            self.assertIn("Locations && Lore", world_tab_labels)
            pref._fmt_item_chks["alignment"].setChecked(False)
            pref._fmt_item_chks["inline_blocks"].setChecked(False)
            pref._fmt_item_chks["timeline_btn"].setChecked(False)
            vals = pref.get_values()
            self.assertFalse(vals["format_bar_items"]["alignment"])
            self.assertFalse(vals["format_bar_items"]["timeline_btn"])
            pref.close()

            # Applying custom item visibility hides disabled buttons/groups
            win.format_bar_items["alignment"] = False
            win.format_bar_items["inline_blocks"] = False
            win.format_bar_items["timeline_btn"] = False
            win._apply_format_bar_visibility()
            self.assertTrue(all(b.isHidden() for b in win.align_btns.values()))
            self.assertTrue(all(b.isHidden() for b in win.inline_btns[3:]))
            self.assertFalse(win.inline_btns[0].isHidden())
            self.assertTrue(win.timeline_pane_btn.isHidden())
            self.assertFalse(win.styles_cfg_btn.isHidden())

            # Minimize to strip -> hover reveals with pin button '▼' -> click pins open
            win.set_format_bar_minimized(True)
            self.assertTrue(win.format_bar.isHidden())
            self.assertFalse(win.format_bar_strip.isHidden())

            # Swipe past strip starts linger timer without instantly revealing
            self.assertGreater(win._fmt_hover_hide_timer.interval(), win._fmt_hover_show_timer.interval())
            win.eventFilter(win.format_bar_strip, QEvent(QEvent.Enter))
            self.assertTrue(win._fmt_hover_show_timer.isActive())
            self.assertFalse(win._fmt_hover_revealed)
            self.assertTrue(win.format_bar.isHidden())
            win.eventFilter(win.format_bar_strip, QEvent(QEvent.Leave))
            self.assertFalse(win._fmt_hover_show_timer.isActive())
            self.assertTrue(win.format_bar.isHidden())

            # Lingering on strip reveals with pin button '▼'
            win.eventFilter(win.format_bar_strip, QEvent(QEvent.Enter))
            win._reveal_hover_format_bar()
            self.assertTrue(win._fmt_hover_revealed)
            self.assertFalse(win.format_bar.isHidden())
            self.assertTrue(win.format_bar_strip.isHidden())
            self.assertEqual(win.fmt_min_btn.text(), "▼")

            win._collapse_hover_format_bar()
            self.assertTrue(win.format_bar.isHidden())
            self.assertFalse(win.format_bar_strip.isHidden())

            win.eventFilter(win.format_bar_strip, QEvent(QEvent.Enter))
            win._reveal_hover_format_bar()
            win._on_fmt_min_btn_clicked()
            self.assertFalse(win.format_bar_minimized)
            self.assertFalse(win.format_bar.isHidden())
            self.assertTrue(win.format_bar_strip.isHidden())
            self.assertEqual(win.fmt_min_btn.text(), "▲")

            # SpellHighlighter uses high-contrast ink colors on light themes
            import checker
            light_hl = checker.SpellHighlighter(win.editor.document(), text_styles=win.text_styles, muted_color="#6b7280", bg_color="#ffffff")
            self.assertEqual(light_hl._wiki_fmt.foreground().color().name(), "#1d4ed8")
            self.assertEqual(light_hl._err_color.name(), "#c0263b")
            light_hl.setDocument(None)
            win.close()

    def test_multi_format_document_import(self):
        import exporter

        sample_md = (
            "# Sample Heading\n\n"
            "Some **bold** and *italic* text[^1].\n\n"
            "| Name | Role |\n| --- | --- |\n| Mara | Healer |\n\n"
            "[^1]: Footnote text.\n"
        )
        with tempfile.TemporaryDirectory() as td:
            docx_p = os.path.join(td, "essay.docx")
            odt_p = os.path.join(td, "notes.odt")
            html_p = os.path.join(td, "page.html")
            txt_p = os.path.join(td, "plain.txt")
            exporter.export_markdown_to_doc(sample_md, docx_p, "A4 (Academic / Full)", academic_style=False)
            exporter.export_markdown_to_doc(sample_md, odt_p, "A4 (Academic / Full)", academic_style=False)
            with open(html_p, "w", encoding="utf-8") as f:
                f.write("<h1>Web Title</h1><p>Hello <strong>world</strong> and <em>friends</em>.</p>")
            with open(txt_p, "w", encoding="utf-8") as f:
                f.write("Line one.\r\nLine two.\r\n")

            imported, skipped, failed = exporter.scan_and_import_folder(td)
            self.assertEqual(len(failed), 0, f"Import failures: {failed}")
            self.assertEqual(skipped, 0)
            self.assertEqual(len(imported), 4)

            with open(os.path.join(td, "essay.md"), "r", encoding="utf-8") as f:
                essay_md = f.read()
            self.assertIn("Sample Heading", essay_md)
            self.assertIn("**bold**", essay_md)
            self.assertIn("Mara", essay_md)
            self.assertIn("Footnote text", essay_md)
            self.assertTrue(os.path.isfile(docx_p))  # original preserved

            with open(os.path.join(td, "page.md"), "r", encoding="utf-8") as f:
                page_md = f.read()
            self.assertIn("Web Title", page_md)
            self.assertIn("**world**", page_md)

            with open(os.path.join(td, "plain.md"), "r", encoding="utf-8") as f:
                self.assertEqual(f.read(), "Line one.\nLine two.\n")

            # Second pass skips all already-converted siblings
            imported2, skipped2, failed2 = exporter.scan_and_import_folder(td)
            self.assertEqual((len(imported2), skipped2, len(failed2)), (0, 4, 0))

    def test_split_import_zip_backup_pdf_and_dnd(self):
        import shutil
        import zipfile
        import exporter

        # Split-by-headings ignores '#' inside fenced code blocks
        book_md = (
            "Dedication line.\n\n"
            "# Chapter One\nOpening prose.\n```bash\n# not a heading\n```\n\n"
            "# Chapter Two\nSecond chapter.\n"
        )
        with tempfile.TemporaryDirectory() as td:
            created = exporter.split_markdown_by_headings(book_md, td, split_level=1, fallback_stem="Book")
            self.assertEqual(len(created), 3)
            basenames = [os.path.basename(p) for p in created]
            self.assertEqual(basenames[0], "00_Frontmatter.md")
            self.assertTrue(basenames[1].startswith("01_Chapter One"))
            self.assertTrue(basenames[2].startswith("02_Chapter Two"))
            with open(created[1], "r", encoding="utf-8") as f:
                self.assertIn("# not a heading", f.read())

        # Project ZIP backup includes docs, .notes, metadata, and skips .tmp & itself
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, ".notes", "world"), exist_ok=True)
            with open(os.path.join(td, "ch1.md"), "w", encoding="utf-8") as f:
                f.write("Hello")
            with open(os.path.join(td, ".notes", "world", "lore.md"), "w", encoding="utf-8") as f:
                f.write("Lore")
            with open(os.path.join(td, ".project_wordlog.json"), "w", encoding="utf-8") as f:
                f.write("{}")
            with open(os.path.join(td, "junk.tmp"), "w", encoding="utf-8") as f:
                f.write("skip me")
            zip_out = os.path.join(td, "backup.zip")
            cnt = exporter.export_project_zip(td, zip_out)
            self.assertEqual(cnt, 3)
            with zipfile.ZipFile(zip_out, "r") as zf:
                names = set(zf.namelist())
            self.assertIn("ch1.md", names)
            self.assertIn(os.path.join(".notes", "world", "lore.md"), names)
            self.assertIn(".project_wordlog.json", names)
            self.assertNotIn("junk.tmp", names)
            self.assertNotIn("backup.zip", names)

        # PDF text extraction via pdftotext/pypdf when available
        if shutil.which("pdftotext"):
            with tempfile.TemporaryDirectory() as td:
                pdf_p = os.path.join(td, "handout.pdf")
                exporter.export_markdown_to_doc("# Lecture PDF\n\nImportant rubric detail.", pdf_p, "A4 (Academic / Full)", academic_style=False)
                out_md = exporter.extract_pdf_text_to_md(pdf_p, dest_dir=td)
                self.assertIsNotNone(out_md)
                with open(out_md, "r", encoding="utf-8") as f:
                    pdf_txt = f.read()
                self.assertIn("Important rubric detail", pdf_txt)

        # Drag-drop helpers: drop docs into nested subfolder & insert dropped image into images/
        with tempfile.TemporaryDirectory() as td:
            proj = os.path.join(td, "proj")
            ext_dir = os.path.join(td, "ext")
            os.makedirs(os.path.join(proj, "Arc 1", "Sub"))
            os.makedirs(ext_dir)
            src_txt = os.path.join(ext_dir, "incoming.txt")
            src_md = os.path.join(ext_dir, "extra.md")
            src_img = os.path.join(ext_dir, "sketch.png")
            with open(src_txt, "w", encoding="utf-8") as f:
                f.write("Dropped text.")
            with open(src_md, "w", encoding="utf-8") as f:
                f.write("# Dropped MD")
            with open(src_img, "wb") as f:
                f.write(b"\x89PNG\r\n\x1a\n")

            win = quire_main.QuireWindow(proj)
            got = win._handle_external_tree_drop([src_txt, src_md], os.path.join("Arc 1", "Sub"))
            self.assertEqual(len(got), 2)
            self.assertTrue(os.path.isfile(os.path.join(proj, "Arc 1", "Sub", "incoming.md")))
            self.assertTrue(os.path.isfile(os.path.join(proj, "Arc 1", "Sub", "extra.md")))

            img_dst = win._insert_image_from_path(src_img)
            self.assertTrue(os.path.isfile(img_dst))
            self.assertIn("sketch.png", win.editor.toPlainText())
            self.assertIn("![sketch](", win.editor.toPlainText())
            win.close()

    def test_modular_split_core_extra_and_multiarch(self):
        import dialogs
        import editor_helpers
        import modes
        import project_tree
        import updater

        # Core vs. Extra mode split
        self.assertEqual(modes.CORE_MODES, ("book", "uni"))
        self.assertEqual(len(modes.EXTRA_MODES), 9)
        self.assertEqual(set(modes.CORE_MODES) | set(modes.EXTRA_MODES), set(modes.MODE_ORDER))

        # Re-exports on main.py remain intact
        self.assertIs(quire_main.FirstRunModesDialog, dialogs.FirstRunModesDialog)
        self.assertIs(quire_main.PreferencesDialog, dialogs.PreferencesDialog)
        self.assertIs(quire_main.TextStylesDialog, dialogs.TextStylesDialog)
        self.assertIs(quire_main.ExportDialog, dialogs.ExportDialog)
        self.assertIs(quire_main.ProjectTreeWidget, project_tree.ProjectTreeWidget)
        self.assertIs(quire_main.FOLDER_ROLE, project_tree.FOLDER_ROLE)
        self.assertIs(quire_main.apply_smart_punctuation, editor_helpers.apply_smart_punctuation)
        self.assertIs(quire_main.format_reading_time, editor_helpers.format_reading_time)

        # FirstRunModesDialog defaults to Core 2 when no initial_modes passed
        dlg = quire_main.FirstRunModesDialog(None)
        self.assertEqual(dlg.get_selected_modes(), ["book", "uni"])
        dlg.close()

        # Multi-arch Linux asset detection
        self.assertEqual(updater.detect_linux_arch("amd64"), "x86_64")
        self.assertEqual(updater.detect_linux_arch("x86_64"), "x86_64")
        self.assertEqual(updater.detect_linux_arch("arm64"), "aarch64")
        self.assertEqual(updater.detect_linux_arch("aarch64"), "aarch64")
        self.assertTrue(updater.expected_asset_name(arch="aarch64").endswith("-Linux-aarch64.tar.gz"))
        self.assertTrue(updater.expected_asset_name(arch="x86_64").endswith("-Linux-x86_64.tar.gz"))

    def test_widget_and_tracker_cli_json(self):
        import json
        import subprocess
        import widget

        with tempfile.TemporaryDirectory() as td:
            proj = os.path.join(td, "novel")
            os.makedirs(os.path.join(proj, "Arc 1"))
            with open(os.path.join(proj, "Arc 1", "ch1.md"), "w", encoding="utf-8") as f:
                f.write("# Chapter 1\nOne two three four five six seven eight.\n")
            import tracker
            tr_seed = tracker.ProjectTracker(proj)
            tr_seed.update_chapter_words(os.path.join("Arc 1", "ch1.md"), 8)
            tr_seed.save()
            cfg_dir = os.path.join(td, ".config")
            os.makedirs(cfg_dir)
            from edition import PROFILE
            cfg_file = os.path.join(cfg_dir, PROFILE["cfg_filename"])
            with open(cfg_file, "w", encoding="utf-8") as f:
                json.dump({"book_folder": proj, "theme": "Catppuccin Mocha (Dark)"}, f)

            old_cfg = widget.CFG_PATH
            widget.CFG_PATH = cfg_file
            try:
                w = widget.StatsWidget()
                try:
                    self.assertIn("novel", w.proj_lbl.text())
                    self.assertIn("Today:", w.today_lbl.text())
                    self.assertIn("Book:", w.book_lbl.text())
                finally:
                    w.timer.stop()
                    w._pos_save_timer.stop()
                    w.close()
            finally:
                widget.CFG_PATH = old_cfg

            env = dict(os.environ)
            env["HOME"] = td
            tracker_py = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tracker.py")
            res = subprocess.run(
                [sys.executable, tracker_py, "--main"],
                capture_output=True, text=True, env=env, check=True, timeout=15,
            )
            payload = json.loads(res.stdout.strip())
            self.assertTrue(payload.get("ok"))
            self.assertIn("book_total", payload)
            self.assertIn("today_words", payload)
            self.assertIn("daily_goal", payload)
            self.assertGreaterEqual(payload["book_total"], 8)

    def test_dialogs_and_companion_window(self):
        from unittest import mock
        from PySide6.QtWidgets import QWidget
        import dialogs

        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "Arc 1"))
            with open(os.path.join(td, "Arc 1", "ch1.md"), "w", encoding="utf-8") as f:
                f.write("# Ch 1\nBody.")
            store = {}
            exp = dialogs.ExportDialog(
                None, td, ["Arc 1"], current_chapter_rel="Arc 1/ch1.md",
                cfg_loader=lambda: dict(store), cfg_saver=lambda d: store.update(d),
            )
            exp.scope_combo.setCurrentIndex(exp.scope_combo.findData("chapter"))
            self.assertTrue(exp._default_filename().endswith("ch1.pdf"))
            exp.scope_combo.setCurrentIndex(exp.scope_combo.findData("arc"))
            self.assertTrue(exp._default_filename().endswith("Arc 1.pdf"))
            with mock.patch("dialogs.QInputDialog.getText", return_value=("My Preset", True)):
                exp._save_preset()
            self.assertIn("My Preset", store.get("export_presets", {}))
            exp.close()

        sc_dlg = dialogs.ShortcutsDialog(None, dict(dialogs.DEFAULT_SHORTCUTS))
        sc_dlg._edits["open_folder"].clear()
        sc_dlg._reset()
        self.assertEqual(sc_dlg.get_shortcuts(), dialogs.DEFAULT_SHORTCUTS)
        sc_dlg.close()

        captured = []
        apa = dialogs.APAHelperDialog(None, on_insert_callback=lambda c, r: captured.append((c, r)))
        apa.author_ed.setText("Smith, J.")
        apa.year_ed.setText("2025")
        apa.title_ed.setText("Testing Qt Apps")
        self.assertIn("Smith", apa._get_cite())
        self.assertIn("Testing Qt Apps", apa._get_ref())
        apa._insert_both()
        self.assertEqual(len(captured), 1)
        self.assertTrue(captured[0][0] and captured[0][1])

        called = []
        pal = dialogs.CommandPaletteDialog(None, [
            ("Alpha Chapter", "Chapter", lambda: called.append("alpha")),
            ("Beta Note", "Note", lambda: called.append("beta")),
        ])
        pal._filter("alpha")
        self.assertEqual(pal.lst.count(), 1)
        pal._activate(pal.lst.currentItem())
        self.assertIsNotNone(pal.chosen_callback)
        pal.chosen_callback()
        self.assertEqual(called, ["alpha"])

        comp = dialogs.CompanionPanelsWindow(None, arrangement="split")
        p1, p2 = QWidget(), QWidget()
        comp.set_panels([("chapters", "Chapters", p1), ("notes", "Notes", p2)])
        self.assertEqual(comp.split_view.count(), 2)
        comp.set_arrangement("tabs")
        self.assertEqual(comp.tab_view.count(), 2)
        comp.set_arrangement("split")
        self.assertEqual(comp.split_view.count(), 2)
        comp.detach_all()
        self.assertEqual(comp.split_view.count(), 0)
        self.assertEqual(comp.tab_view.count(), 0)
        comp._closing_for_app_exit = True
        comp.close()

    def test_ui_invariants_shortcuts_sizes_and_mnemonics(self):
        import re
        from PySide6.QtGui import QKeySequence
        from PySide6.QtWidgets import QCheckBox, QGroupBox, QPushButton, QTabWidget
        import dialogs
        import formatting
        import updater

        # Shortcut keys and collision check
        seen_seq = {}
        for key, _lbl in dialogs.SHORTCUT_LABELS:
            self.assertIn(key, dialogs.DEFAULT_SHORTCUTS, f"Missing default shortcut for {key}")
        for key, val in dialogs.DEFAULT_SHORTCUTS.items():
            norm = QKeySequence(val).toString(QKeySequence.PortableText)
            self.assertTrue(norm, f"Empty default shortcut for {key}")
            self.assertNotIn(norm, seen_seq, f"Duplicate shortcut {norm}: {seen_seq.get(norm)} and {key}")
            seen_seq[norm] = key

        with tempfile.TemporaryDirectory() as td:
            win = quire_main.QuireWindow(td)
            try:
                dlgs = [
                    ("FirstRunModesDialog", dialogs.FirstRunModesDialog(win)),
                    ("PreferencesDialog", dialogs.PreferencesDialog(win)),
                    ("TextStylesDialog", dialogs.TextStylesDialog(win, formatting.DEFAULT_TEXT_STYLES, 760, "gap", 1.5)),
                    ("ExportDialog", dialogs.ExportDialog(win, td, [], None, cfg_loader=lambda: {}, cfg_saver=lambda _d: None)),
                    ("ShortcutsDialog", dialogs.ShortcutsDialog(win, dialogs.DEFAULT_SHORTCUTS)),
                    ("APAHelperDialog", dialogs.APAHelperDialog(win)),
                    ("CommandPaletteDialog", dialogs.CommandPaletteDialog(win, [])),
                    ("UpdateDialog", updater.UpdateDialog(win, "1.0.0", {"version": "1.1.0", "body": "Notes"})),
                ]
                check_mnemonics = {"PreferencesDialog", "ExportDialog", "UpdateDialog"}
                bad_amp = re.compile(r"(?<!&)&(?!&)")
                try:
                    for name, dlg in dlgs:
                        self.assertLessEqual(dlg.width(), 1280, f"{name} width > 1280 ({dlg.width()})")
                        self.assertLessEqual(dlg.height(), 720, f"{name} height > 720 ({dlg.height()})")
                        if name in check_mnemonics:
                            for tw in dlg.findChildren(QTabWidget):
                                for i in range(tw.count()):
                                    txt = tw.tabText(i)
                                    self.assertIsNone(bad_amp.search(txt), f"Unescaped '&' in {name} tab: {txt!r}")
                            for gb in dlg.findChildren(QGroupBox):
                                self.assertIsNone(bad_amp.search(gb.title()), f"Unescaped '&' in {name} group: {gb.title()!r}")
                            for chk in dlg.findChildren(QCheckBox):
                                self.assertIsNone(bad_amp.search(chk.text()), f"Unescaped '&' in {name} checkbox: {chk.text()!r}")
                            for btn in dlg.findChildren(QPushButton):
                                self.assertIsNone(bad_amp.search(btn.text()), f"Unescaped '&' in {name} button: {btn.text()!r}")
                finally:
                    for _name, dlg in dlgs:
                        dlg.close()
            finally:
                win.close()

    def test_corruption_recovery_updater_mocks_and_path_guards(self):
        import io
        import json
        import stat
        import urllib.error
        from unittest import mock
        import project_tree
        import updater

        with tempfile.TemporaryDirectory() as td:
            bad_cfg = os.path.join(td, "quire.json")
            with open(bad_cfg, "w", encoding="utf-8") as f:
                f.write("{bad json")
            old_cfg_path = quire_main.CFG_PATH
            quire_main.CFG_PATH = bad_cfg
            try:
                self.assertEqual(quire_main.load_cfg(), {})
            finally:
                quire_main.CFG_PATH = old_cfg_path

            with open(os.path.join(td, ".project_wordlog.json"), "w", encoding="utf-8") as f:
                f.write("{truncated")
            import tracker
            tr = tracker.ProjectTracker(td)
            self.assertIn("daily_goal", tr.data)
            self.assertIsInstance(tr.get_summary_stats()["book_total"], int)

            # safe_subpath path-traversal checks
            for bad in ("../escape.md", "../../etc/passwd", "Arc 1/../../escape.md", ""):
                with self.assertRaises(ValueError):
                    project_tree.safe_subpath(td, os.path.join(td, "Arc 1"), bad)
            ok_p = project_tree.safe_subpath(td, td, "Arc 1/Sub/Māori Chapter 1.md")
            self.assertEqual(ok_p, os.path.realpath(os.path.join(td, "Arc 1", "Sub", "Māori Chapter 1.md")))

        # Mocked GitHub Releases API checks
        arm_asset = updater.expected_asset_name(arch="aarch64")
        fake_payload = json.dumps({
            "tag_name": "v2.0.0",
            "html_url": "https://github.com/example/repo/releases/tag/v2.0.0",
            "body": "Release notes",
            "published_at": "2026-12-22T00:00:00Z",
            "assets": [
                {"name": arm_asset, "browser_download_url": f"https://example.com/{arm_asset}", "size": 1234},
            ],
        }).encode("utf-8")

        class _FakeResp(io.BytesIO):
            def __enter__(self):
                return self
            def __exit__(self, *args):
                self.close()

        with mock.patch("updater.urllib.request.urlopen", return_value=_FakeResp(fake_payload)):
            info = updater.fetch_latest_release("https://github.com/example/repo", asset_name=arm_asset)
            self.assertEqual(info["download_url"], f"https://example.com/{arm_asset}")

        with mock.patch("updater.urllib.request.urlopen", return_value=_FakeResp(fake_payload)):
            info_miss = updater.fetch_latest_release("https://github.com/example/repo", asset_name="missing-asset.tar.gz")
            self.assertEqual(info_miss["download_url"], "")

        err_404 = urllib.error.HTTPError("https://api.github.com/x", 404, "Not Found", {}, None)
        try:
            with mock.patch("updater.urllib.request.urlopen", side_effect=err_404):
                with self.assertRaises(urllib.error.HTTPError):
                    updater.fetch_latest_release("https://github.com/example/repo")
        finally:
            err_404.close()

        # launch_staged_update_helper quoting check
        script_path = None
        try:
            with mock.patch("updater.subprocess.Popen") as popen_mock:
                script_path = updater.launch_staged_update_helper(
                    "/tmp/src dir", "/tmp/My Book's App", "QuireStudio", 999999,
                )
                self.assertTrue(popen_mock.called)
            self.assertTrue(os.path.isfile(script_path))
            self.assertTrue(os.stat(script_path).st_mode & stat.S_IXUSR)
            with open(script_path, "r", encoding="utf-8") as f:
                script_txt = f.read()
            self.assertIn("'/tmp/My Book'\"'\"'s App'", script_txt)
            self.assertIn("'/tmp/src dir'", script_txt)
        finally:
            if script_path and os.path.exists(script_path):
                os.remove(script_path)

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

    def test_writing_days_goal_and_taskbar_fix(self):
        import re
        from unittest import mock
        from PySide6.QtWidgets import QCheckBox, QPushButton
        import dialogs
        import edition
        import tracker
        import updater

        # Edition desktop IDs
        self.assertEqual(edition.get_edition_profile("personal")["desktop_id"], "quire")
        self.assertEqual(edition.get_edition_profile("public")["desktop_id"], "quire-studio")

        # Writing days per week in ProjectTracker
        with tempfile.TemporaryDirectory() as td:
            tr = tracker.ProjectTracker(td)
            tr.set_goals(600, 2400, 12000, writing_days=4)
            self.assertEqual(tr.data["writing_days_per_week"], 4)
            stats = tr.get_summary_stats()
            self.assertEqual(stats["writing_days_per_week"], 4)
            self.assertEqual(stats["target_words_per_writing_day"], 600)
            self.assertIsNotNone(stats["est_date_goal"])

            # Clamping to 1..7
            tr.set_goals(500, 3500, 50000, writing_days=12)
            self.assertEqual(tr.data["writing_days_per_week"], 7)
            tr.set_goals(500, 500, 50000, writing_days=0)
            self.assertEqual(tr.data["writing_days_per_week"], 1)

            # Due-date pace with 4 writing days/week
            tr.set_goals(500, 2000, 50000, writing_days=4)
            due = (datetime.date.today() + datetime.timedelta(days=14)).isoformat()
            tr.set_word_cap("essay.md", 1600)
            tr.set_due_date("essay.md", due)
            pace = tr.get_due_pace("essay.md", 0)
            self.assertEqual(pace["writing_days_per_week"], 4)
            self.assertEqual(pace["writing_days_left"], 8)
            self.assertEqual(pace["words_per_writing_day"], 200)

        # GoalsDialog auto-sync, 720p fit, and mnemonic safety
        gdlg = dialogs.GoalsDialog(None, daily_goal=500, weekly_goal=2500, book_goal=50000, writing_days=5)
        try:
            self.assertLessEqual(gdlg.width(), 1280)
            self.assertLessEqual(gdlg.height(), 720)
            self.assertTrue(gdlg.sync_chk.isChecked())
            gdlg.days_spin.setValue(4)
            self.assertEqual(gdlg.weekly_spin.value(), 2000)
            gdlg.daily_spin.setValue(750)
            self.assertEqual(gdlg.weekly_spin.value(), 3000)
            gdlg.weekly_spin.setValue(4000)
            self.assertFalse(gdlg.sync_chk.isChecked())
            gdlg.streak_min_spin.setValue(75)
            self.assertEqual(gdlg.get_values(), (750, 4000, 50000, 4, 75))
            bad_amp = re.compile(r"(?<!&)&(?!&)")
            for w in gdlg.findChildren(QCheckBox) + gdlg.findChildren(QPushButton):
                self.assertIsNone(bad_amp.search(w.text()), f"Unescaped '&' in GoalsDialog: {w.text()!r}")
        finally:
            gdlg.close()

        # Staged updater refreshes install_menu.sh before relaunch
        script_path = None
        try:
            with mock.patch("updater.subprocess.Popen"):
                script_path = updater.launch_staged_update_helper("/tmp/src", "/tmp/dst", "QuireStudio", 999999)
            with open(script_path, "r", encoding="utf-8") as f:
                txt = f.read()
            self.assertIn('install_menu.sh', txt)
        finally:
            if script_path and os.path.exists(script_path):
                os.remove(script_path)

    def test_app_wide_streaks_and_threshold(self):
        import tracker

        today = datetime.date.today()
        d0 = today.isoformat()
        d1 = (today - datetime.timedelta(days=1)).isoformat()
        d2 = (today - datetime.timedelta(days=2)).isoformat()
        d3 = (today - datetime.timedelta(days=3)).isoformat()

        with tempfile.TemporaryDirectory() as td:
            novel = os.path.join(td, "novel")
            uni = os.path.join(td, "uni")
            os.makedirs(novel)
            os.makedirs(uni)

            tr_novel = tracker.ProjectTracker(novel, mode="book")
            tr_novel.data["daily"] = {
                d0: {"words": 30, "seconds": 120.0},
                d1: {"words": 80, "seconds": 300.0},
                d3: {"words": 20, "seconds": 60.0},
            }
            tr_novel.save()

            tr_uni = tracker.ProjectTracker(uni, mode="uni")
            tr_uni.data["daily"] = {
                d0: {"words": 30, "seconds": 120.0},
                d2: {"words": 90, "seconds": 300.0},
            }
            tr_uni.save()

            # Single-project today (30w) is below 50w threshold
            single = tr_novel.get_streak_stats(min_words=50)
            self.assertEqual(single["current_streak"], 1)  # only yesterday (80w)

            # App-wide combines novel (30w) + uni (30w) = 60w today, 80w d1, 90w d2; d3 (20w) ignored
            wide = tracker.get_app_wide_streak_stats([novel, uni], min_words=50)
            self.assertEqual(wide["current_streak"], 3)
            self.assertEqual(wide["longest_streak"], 3)
            self.assertEqual(wide["active_days"], 3)
            self.assertEqual(wide["project_count"], 2)
            self.assertEqual(wide["daily_map"][d0], 60)

            # Higher threshold (100w) excludes all four days
            strict = tracker.get_app_wide_streak_stats([novel, uni], min_words=100)
            self.assertEqual(strict["current_streak"], 0)
            self.assertEqual(strict["active_days"], 0)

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

    def test_contractions_tree_moves_split_btn_and_companion_tabs(self):
        # 1. Contraction detection, suggestions, autocorrect, and academic grammar check
        self.assertEqual(checker.get_minor_autocorrect("cant", "I cant go.", 2, " "), "can't")
        self.assertEqual(checker.get_minor_autocorrect("cant", "Cant wait.", 0, " "), "Can't")
        self.assertIsNone(checker.get_minor_autocorrect("cant", "Thieves cant.", 8, "."))
        for missing, expected in (
            ("wont", "won't"),
            ("hes", "he's"),
            ("shes", "she's"),
            ("whats", "what's"),
            ("wheres", "where's"),
            ("oughtnt", "oughtn't"),
            ("hed", "he'd"),
            ("youdve", "you'd've"),
            ("everyones", "everyone's"),
        ):
            self.assertTrue(checker.is_unknown_word(missing), f"Expected '{missing}' flagged")
            self.assertEqual(checker.get_minor_autocorrect(missing), expected)
            sugs = checker.get_suggestions(missing)
            self.assertTrue(sugs and sugs[0] == expected, f"Expected '{expected}' first suggestion for '{missing}', got {sugs}")

        acad_issues = checker.check_grammar(
            "I've noted that he'd've left, she's here, everyone's ready, and they'll agree.",
            academic_mode=True,
        )
        acad_text = "\n".join(acad_issues)
        for c in ("I've", "she's", "they'll"):
            self.assertIn(c, acad_text)
        acad_more = checker.check_grammar(
            "Let's see what'll happen when who've tried oughtn't quit.",
            academic_mode=True,
        )
        acad_more_text = "\n".join(acad_more)
        for c in ("Let's", "what'll", "who've", "oughtn't"):
            self.assertIn(c, acad_more_text)

        # 2. Moving nested files & folders up the tree preserves all metadata & sidecars
        with tempfile.TemporaryDirectory() as td:
            sub_dir = os.path.join(td, "Arc 1", "Part A")
            os.makedirs(sub_dir, exist_ok=True)
            doc_rel = os.path.join("Arc 1", "Part A", "Scene 1.md")
            doc_fp = os.path.join(td, doc_rel)
            with open(doc_fp, "w", encoding="utf-8") as f:
                f.write("# Scene 1\nSome draft text here.\n")
            notes_dir = os.path.join(td, ".notes", "chapters")
            os.makedirs(notes_dir, exist_ok=True)
            with open(os.path.join(notes_dir, "Arc 1__Part A__Scene 1.md.md"), "w", encoding="utf-8") as f:
                f.write("Chapter note preserved.")

            win = quire_main.QuireWindow(td)
            win.tracker.set_status(doc_rel, "Editing")
            win.tracker.set_word_cap(doc_rel, 1500)
            win.tracker.set_due_date(doc_rel, "2027-01-15")
            win.tracker.data.setdefault("synopses", {})[doc_rel] = "Important beat"
            win.tracker.data["chapter_order"] = [doc_rel]
            win.tracker.save()
            win.current_rel_path = doc_rel
            win.current_full_path = doc_fp

            # Move folder Arc 1/Part A up to Project Root (".")
            self.assertTrue(win._move_folder_to_parent("Arc 1/Part A", "."))
            moved_rel = os.path.join("Part A", "Scene 1.md")
            self.assertTrue(os.path.isfile(os.path.join(td, moved_rel)))
            self.assertEqual(win.current_rel_path, moved_rel)
            self.assertEqual(win.tracker.get_status(moved_rel), "Editing")
            self.assertEqual(win.tracker.get_word_cap(moved_rel), 1500)
            self.assertEqual(win.tracker.get_due_date(moved_rel), "2027-01-15")
            self.assertEqual(win.tracker.data.get("synopses", {}).get(moved_rel), "Important beat")
            self.assertTrue(os.path.isfile(os.path.join(notes_dir, "Part A__Scene 1.md.md")))

            # Move file Part A/Scene 1.md up to Project Root (".")
            self.assertTrue(win._move_file_to_folder(moved_rel, "."))
            self.assertTrue(os.path.isfile(os.path.join(td, "Scene 1.md")))
            self.assertEqual(win.current_rel_path, "Scene 1.md")
            self.assertEqual(win.tracker.get_status("Scene 1.md"), "Editing")
            self.assertEqual(win.tracker.get_word_cap("Scene 1.md"), 1500)
            self.assertEqual(win.tracker.get_due_date("Scene 1.md"), "2027-01-15")
            self.assertEqual(win.tracker.data.get("synopses", {}).get("Scene 1.md"), "Important beat")
            self.assertTrue(os.path.isfile(os.path.join(notes_dir, "Scene 1.md.md")))

            # Prevent moving a folder into itself
            self.assertFalse(win._move_folder_to_parent("Part A", "Part A"))

            # 3. Split view close button has zero-padding override and visible glyph
            self.assertEqual(win.ref_close_btn.text(), "×")
            self.assertIn("padding: 0px", win.ref_close_btn.styleSheet())

            # 4. Expanding active tab bar installed on both right-panel tab widgets
            self.assertIsInstance(win.notes_tabs.tabBar(), quire_main._ExpandingActiveTabBar)
            self.assertIsInstance(win.world_tabs.tabBar(), quire_main._ExpandingActiveTabBar)
            win.notes_tabs.setCurrentIndex(1)
            win.world_tabs.setCurrentIndex(2)
            win.notes_tabs.resize(180, 300)
            win.world_tabs.resize(160, 260)
            win.notes_tabs.tabBar().resize(180, 32)
            win.world_tabs.tabBar().resize(160, 32)
            active_w = win.world_tabs.tabBar().tabSizeHint(2).width()
            inactive_w = win.world_tabs.tabBar().tabSizeHint(0).width()
            self.assertGreaterEqual(active_w, inactive_w)

            # 5. Companion Window + Restore All Tabs keeps format bar host intact
            win.set_panel_location("notes", "companion")
            win._close_top_tab(0)
            win._restore_all_tabs()
            self.assertEqual(win.notes_tabs.count(), len(win._top_tab_defs))
            self.assertEqual(win.format_bar_host.sizePolicy().verticalPolicy(), win.format_bar_host.sizePolicy().Policy.Fixed)
            win.dock_all_companion_panels()
            win.close()

    def test_wiki_browse_mode_and_timeline_mode_gating(self):
        from PySide6.QtCore import QUrl

        # 1. Build script no longer copies widget desktop entries into ~/.config/autostart/
        with open(os.path.join(ROOT, "build_release.sh"), "r", encoding="utf-8") as f:
            sh_text = f.read()
        self.assertNotIn('"$HOME/.config/autostart/"', sh_text)
        self.assertIn('rm -f "$HOME/.config/autostart/quire-widget.desktop"', sh_text)
        self.assertIn('rm -f "$HOME/.config/autostart/quire-widget.desktop" "$HOME/.config/autostart/quire-studio-widget.desktop" "$HOME/.config/autostart/quire-public-widget.desktop" "$HOME/.config/autostart/scriptorium-widget.desktop" "$HOME/.config/autostart/scriptorium-public-widget.desktop"', sh_text)

        with tempfile.TemporaryDirectory() as td:
            topic_dir = os.path.join(td, "Lore")
            os.makedirs(topic_dir, exist_ok=True)
            with open(os.path.join(td, "Home.md"), "w", encoding="utf-8") as f:
                f.write("# Home\nSee [[Alchemy]] for details. #index\n")
            with open(os.path.join(topic_dir, "Alchemy.md"), "w", encoding="utf-8") as f:
                f.write("# Alchemy\nLinked from [[Home]]. #magic\n")

            win = quire_main.QuireWindow(td)
            # 2. Story Timeline only visible in story/narrative modes
            for non_tl_mode in ("wiki", "uni", "research", "journal", "poetry", "blog"):
                win.switch_mode(non_tl_mode)
                self.assertTrue(win.timeline_pane_btn.isHidden(), f"timeline_pane_btn should hide in {non_tl_mode}")
                self.assertFalse(win.act_timeline.isVisible(), f"act_timeline should hide in {non_tl_mode}")
                self.assertFalse(win.tl_pos_menu.menuAction().isVisible(), f"tl_pos_menu should hide in {non_tl_mode}")
            for tl_mode in ("book", "campaign", "narrative"):
                win.switch_mode(tl_mode)
                self.assertFalse(win.timeline_pane_btn.isHidden(), f"timeline_pane_btn should show in {tl_mode}")
                self.assertTrue(win.act_timeline.isVisible(), f"act_timeline should show in {tl_mode}")
                self.assertTrue(win.tl_pos_menu.menuAction().isVisible(), f"tl_pos_menu should show in {tl_mode}")

            # 3. Wiki Browse / Use Mode with in-place navigation, history, backlinks & tags
            win.switch_mode("wiki")
            win.open_project(td)
            self.assertEqual(win.read_mode_btn.text(), "Browse Wiki")
            win._open_chapter_rel("Home.md")
            win.toggle_read_mode(True)
            self.assertEqual(win.read_mode_btn.text(), "Edit Page")
            self.assertFalse(win.wiki_nav_bar.isHidden())
            self.assertIs(win.editor_stack.currentWidget(), win.preview_page)
            home_html = win.preview_browser.toHtml()
            self.assertIn("#index", home_html)
            self.assertIn("Backlinks (1)", home_html)
            self.assertIn("Alchemy", home_html)

            # Click [[Alchemy]] wikilink inside Wiki Browse Mode -> navigates in-place
            win._on_preview_anchor_clicked(QUrl("wikilink:Alchemy"))
            self.assertEqual(win.current_rel_path.replace("\\", "/"), "Lore/Alchemy.md")
            self.assertTrue(win.wiki_back_btn.isEnabled())
            self.assertFalse(win.wiki_fwd_btn.isEnabled())
            self.assertIn("Lore › Alchemy", win.wiki_breadcrumb_lbl.text())
            alch_html = win.preview_browser.toHtml()
            self.assertIn("#magic", alch_html)
            self.assertIn("Home", alch_html)

            # Back and Forward history work cleanly
            win._wiki_go_back()
            self.assertEqual(win.current_rel_path.replace("\\", "/"), "Home.md")
            self.assertTrue(win.wiki_fwd_btn.isEnabled())
            win._wiki_go_forward()
            self.assertEqual(win.current_rel_path.replace("\\", "/"), "Lore/Alchemy.md")

            # Returning to edit mode restores the editor on the navigated page
            win.toggle_read_mode(False)
            self.assertIs(win.editor_stack.currentWidget(), win.editor)
            self.assertTrue(win.wiki_nav_bar.isHidden())
            self.assertEqual(win.read_mode_btn.text(), "Browse Wiki")
            self.assertIn("# Alchemy", win.editor.toPlainText())
            win.close()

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

