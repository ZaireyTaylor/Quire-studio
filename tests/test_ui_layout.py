from tests._base import *
from tests._base import _APP


class TestUILayout(QuireWindowTestCase):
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

    def test_continuous_multi_file_view(self):
        import feature_pack

        with tempfile.TemporaryDirectory() as td:
            arc1 = os.path.join(td, "Arc 1")
            arc2 = os.path.join(td, "Arc 2")
            os.makedirs(arc1)
            os.makedirs(arc2)
            ch1_p = os.path.join(arc1, "01_Harbor.md")
            ch2_p = os.path.join(arc1, "02_Market.md")
            ch3_p = os.path.join(arc1, "03_Secret.md")
            ch4_p = os.path.join(arc2, "04_Storm.md")
            with open(ch1_p, "w", encoding="utf-8") as f:
                f.write("Fog rolled across the quay before dawn.")
            with open(ch2_p, "w", encoding="utf-8") as f:
                f.write("By midday the square smelled of salt.")
            with open(ch3_p, "w", encoding="utf-8") as f:
                f.write(feature_pack.encrypt_text("Hidden vault notes inside chapter three.", "s3cr3t"))
            with open(ch4_p, "w", encoding="utf-8") as f:
                f.write("Lightning split the sky over the bay.")

            win = quire_main.QuireWindow(td)
            win.open_project(td)
            win.tracker.data["chapter_order"] = [
                "Arc 1/01_Harbor.md",
                "Arc 1/02_Market.md",
                "Arc 1/03_Secret.md",
                "Arc 2/04_Storm.md",
            ]
            win.tracker.save()
            win.tracker.set_status("Arc 1/01_Harbor.md", "Drafting")
            win._open_chapter_rel("Arc 1/01_Harbor.md")

            # Enabling Continuous View switches out of Corkboard if active
            win.toggle_corkboard_mode(True)
            self.assertTrue(win._corkboard_mode)
            win.toggle_continuous_mode(True)
            self.assertFalse(win._corkboard_mode)
            self.assertTrue(win._continuous_mode)
            self.assertIs(win.center_stack.currentWidget(), win.continuous_widget)

            # Default folder filter follows active chapter ("Arc 1")
            rels = win.continuous_widget.list_section_rels()
            self.assertEqual(rels, ["Arc 1/01_Harbor.md", "Arc 1/02_Market.md", "Arc 1/03_Secret.md"])
            self.assertTrue(win.continuous_widget.scroll_to_rel("Arc 1/02_Market.md"))
            self.assertFalse(win.continuous_widget.scroll_to_rel("Arc 2/04_Storm.md"))

            # Encrypted section renders as locked placeholder, never exposing ciphertext
            blk3 = win.continuous_widget._blocks_by_rel["Arc 1/03_Secret.md"]
            self.assertTrue(blk3._locked)
            self.assertIsNone(blk3.editor)
            self.assertFalse(blk3._unlock_with_passphrase("wrong"))
            self.assertTrue(blk3._unlock_with_passphrase("s3cr3t"))
            self.assertFalse(blk3._locked)
            self.assertIn("Hidden vault notes", blk3.editor.toPlainText())

            # Editing unlocked sections and saving writes back cleanly (and re-encrypts locked file)
            blk1 = win.continuous_widget._blocks_by_rel["Arc 1/01_Harbor.md"]
            blk1.editor.setPlainText("Fog rolled across the quay before dawn. Ships waited silently.")
            blk3.editor.setPlainText("Updated secret vault prose.")
            saved = win.continuous_widget.save_all()
            self.assertIn("Arc 1/01_Harbor.md", saved)
            self.assertIn("Arc 1/03_Secret.md", saved)
            with open(ch1_p, "r", encoding="utf-8") as f:
                self.assertIn("Ships waited silently.", f.read())
            with open(ch3_p, "r", encoding="utf-8") as f:
                raw3 = f.read()
                self.assertTrue(feature_pack.is_encrypted_text(raw3))
                self.assertEqual(feature_pack.decrypt_text(raw3, "s3cr3t"), "Updated secret vault prose.")
            self.assertEqual(win.tracker.data["file_totals"]["Arc 1/01_Harbor.md"], 10)

            # All Folders reveals Arc 2 as well
            self.assertTrue(win.continuous_widget.set_folder(""))
            self.assertEqual(len(win.continuous_widget.list_section_rels()), 4)

            # Exiting Continuous View reloads edited active file without overwriting from stale single editor
            win.current_rel_path = "Arc 1/01_Harbor.md"
            win.toggle_continuous_mode(False)
            self.assertFalse(win._continuous_mode)
            self.assertIn("Ships waited silently.", win.editor.toPlainText())
            win.close()

    def test_format_bar_horizontal_wheel_scroll(self):
        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtGui import QWheelEvent

        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "Ch1.md"), "w", encoding="utf-8") as f:
                f.write("# Chapter 1\nSome text.\n")
            win = quire_main.QuireWindow(td)
            win.open_project(td)
            win.show()

            # Narrow window enables horizontal scrollbar and grows bar height from 34 -> 40
            win.resize(520, 600)
            _APP.processEvents()
            sb = win.format_bar.horizontalScrollBar()
            self.assertGreater(sb.maximum(), 0)
            self.assertEqual(win.format_bar.height(), 40)

            # Vertical wheel over viewport scrolls horizontally right, then back to 0
            ev_down = QWheelEvent(
                QPointF(50, 15), QPointF(50, 15), QPoint(0, 0), QPoint(0, -120),
                Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False,
            )
            _APP.sendEvent(win.format_bar.viewport(), ev_down)
            self.assertGreater(sb.value(), 0)

            ev_up = QWheelEvent(
                QPointF(50, 15), QPointF(50, 15), QPoint(0, 0), QPoint(0, 120),
                Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False,
            )
            _APP.sendEvent(win.format_bar.viewport(), ev_up)
            self.assertEqual(sb.value(), 0)

            # Wide window with side panes collapsed hides scrollbar and restores compact 34px height
            win.toggle_left_pane(False)
            win.toggle_notes_pane(False)
            win.resize(1800, 700)
            _APP.processEvents()
            self.assertEqual(sb.maximum(), 0)
            self.assertEqual(win.format_bar.height(), 34)
            win.close()

    def test_window_and_timeline_state_persistence(self):
        quire_main.save_cfg({"window_state": "fullscreen", "window_size": [1280, 720]})
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "Ch1.md"), "w", encoding="utf-8") as f:
                f.write("# Chapter 1\nHello.\n")

            win = quire_main.QuireWindow(td)
            self.assertEqual(win._initial_window_state, "fullscreen")
            self.assertEqual([win.width(), win.height()], [1280, 720])
            win.show_with_saved_state()
            self.assertTrue(win.fullscreen_act.isChecked())
            win.open_project(td)
            win.toggle_timeline_dock(False)
            self.assertTrue(win.bottom_dock.isHidden())
            self.assertTrue(win.bottom_expand_btn.isHidden())
            win.close()

            saved = quire_main.load_cfg()
            self.assertIn(saved.get("window_state"), ("fullscreen", "normal", "maximized"))
            self.assertEqual(saved.get("window_size"), [1280, 720])

            win2 = quire_main.QuireWindow(td)
            win2.open_project(td)
            self.assertFalse(win2._show_timeline_dock)
            self.assertTrue(win2.bottom_dock.isHidden())
            self.assertTrue(win2.bottom_expand_btn.isHidden())

            win2.toggle_timeline_dock(True)
            self.assertTrue(win2._show_timeline_dock)
            self.assertFalse(win2.bottom_dock.isHidden())
            win2.close()

            win3 = quire_main.QuireWindow(td)
            win3.open_project(td)
            self.assertTrue(win3._show_timeline_dock)
            self.assertEqual(win3.panel_layout["timeline"], "bottom")
            self.assertFalse(win3.bottom_dock.isHidden())
            win3.close()

    def test_cleaned_menu_hierarchy_and_theme_checkmarks(self):
        win = quire_main.QuireWindow()
        top_acts = win.menuBar().actions()
        self.assertEqual(len(top_acts), 5)

        project_menu = top_acts[0].menu()
        write_menu = top_acts[1].menu()
        view_menu = top_acts[3].menu()

        def _submenu_titles(menu):
            return [a.text() for a in menu.actions() if a.menu() is not None]

        # Project menu groups import, history/recovery, export, and backup; holds Preferences
        proj_subs = _submenu_titles(project_menu)
        for expected in ("Import && Convert", "History && Recovery", "Export && Print", "Backup"):
            self.assertIn(expected, proj_subs)
        self.assertIn(win.act_prefs, project_menu.actions())
        self.assertNotIn(win.act_prefs, view_menu.actions())

        # Write menu stays compact (<= 12 visible non-separator actions) with focused submenus
        write_subs = _submenu_titles(write_menu)
        for expected in ("Insert", "Links && Research", "Proofread && Review"):
            self.assertIn(expected, write_subs)
        vis_write = [a for a in write_menu.actions() if a.isVisible() and not a.isSeparator()]
        self.assertLessEqual(len(vis_write), 12)

        # View menu stays calm and streamlined; settings live in Preferences and Command Palette
        view_subs = _submenu_titles(view_menu)
        self.assertEqual(view_subs, [], f"Expected flat View menu, got submenus: {view_subs}")
        vis_view = [a for a in view_menu.actions() if a.isVisible() and not a.isSeparator()]
        self.assertLessEqual(len(vis_view), 16, f"View menu too long: {len(vis_view)}")
        win.close()

    def test_phase2_simplified_window_and_presets(self):
        import dialogs
        import panel_layout as _pl  # noqa: F401

        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "ch1.md"), "w", encoding="utf-8") as f:
                f.write("# Chapter 1\n" + " ".join(["word"] * 120) + "\n")
            win = quire_main.QuireWindow(td)
            try:
                win._open_chapter_rel("ch1.md")

                # 1. Alignment buttons hidden by default on fresh config
                self.assertFalse(win.format_bar_items["alignment"])
                self.assertTrue(all(b.isHidden() for b in win.align_btns.values()))

                # 2. At 1366x768 and 1000x650, all view switcher buttons are visible and format bar has no sideways scroll
                for w, h in ((1366, 768), (1000, 650)):
                    win.resize(w, h)
                    win.show()
                    for _ in range(4):
                        _APP.processEvents()
                    win._apply_initial_splitter_sizes(use_saved=False)
                    for _ in range(4):
                        _APP.processEvents()
                    for name in ("read_mode_btn", "corkboard_btn", "continuous_btn", "split_btn", "left_pane_btn", "notes_pane_btn", "timeline_pane_btn"):
                        btn = getattr(win, name)
                        self.assertFalse(btn.isHidden(), f"{name} hidden at {w}x{h}")
                        self.assertLessEqual(
                            btn.geometry().right(),
                            win.view_bar.width(),
                            f"{name} clipped at {w}x{h}: {btn.geometry().right()} > {win.view_bar.width()}",
                        )
                    self.assertEqual(
                        win.format_bar.horizontalScrollBar().maximum(),
                        0,
                        f"format_bar overflows horizontally at {w}x{h}",
                    )

                # 3. Bottom bar shows today's words, save dot and sprint button; no permanent backup/pause buttons
                self.assertFalse(hasattr(win, "backup_btn"))
                self.assertFalse(hasattr(win, "pause_btn"))
                self.assertIn("Today:", win.stats_label.text())
                self.assertTrue(any("Backup" in s or "Project total:" in s for s in win._full_stats_lines))
                self.assertIn("Click for more stats", win.stats_label.toolTip())
                self.assertFalse(win.save_dot_lbl.isHidden())
                self.assertFalse(win.sprint_btn.isHidden())

                # Academic modes keep the word-cap meter visible
                win.switch_mode("uni")
                win.open_project(td)
                win.tracker.set_word_cap("ch1.md", 150)
                win._open_chapter_rel("ch1.md")
                win.refresh_bottom_bar()
                self.assertIn("150w", win.stats_label.text())
                win.switch_mode("research")
                win.open_project(td)
                win._open_chapter_rel("ch1.md")
                win.refresh_bottom_bar()
                self.assertIn("150w", win.stats_label.text())
                win.switch_mode("book")
                win.open_project(td)

                # 4. Panel layout presets apply and custom saved layout survives Preferences untouched
                win.apply_panel_layout_preset("wide")
                self.assertEqual(win.panel_layout["notes"], "bottom")
                win.apply_panel_layout_preset("classic")
                self.assertEqual(win.panel_layout, {"chapters": "left", "notes": "right", "timeline": "bottom"})

                custom_layout = {"chapters": "left", "notes": "right", "timeline": "popout"}
                win.panel_layout = dict(custom_layout)
                pref = dialogs.PreferencesDialog(win)
                try:
                    self.assertEqual(pref.layout_preset_cb.currentData(), "custom")
                    vals = pref.get_values()
                    self.assertEqual(vals["panel_layout"], custom_layout)
                finally:
                    pref.close()
            finally:
                win.close()

        # Pre-saved alignment=True preference is preserved on startup
        quire_main.save_cfg({"format_bar_items": {"alignment": True}})
        win_al = quire_main.QuireWindow()
        try:
            self.assertTrue(win_al.format_bar_items["alignment"])
        finally:
            win_al.close()

    def test_phase1_shortcuts_notes_tabs_and_theme_controls(self):
        import re
        from PySide6.QtGui import QKeySequence, QShortcut
        from PySide6.QtWidgets import QTabBar
        import dialogs
        import themes

        # 1. No default shortcut clashes across DEFAULT_SHORTCUTS, menu actions, or QShortcuts
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "ch1.md"), "w", encoding="utf-8") as f:
                f.write("# Chapter 1\nSample text.\n")
            win = quire_main.QuireWindow(td)
            try:
                self.assertEqual(win.act_insert_lookup.shortcut().toString(QKeySequence.PortableText), "Ctrl+Shift+L")
                self.assertEqual(win.act_lookup.shortcut().toString(QKeySequence.PortableText), "Ctrl+Shift+K")

                seen = {}

                def _check_menu(menu, prefix=""):
                    for act in menu.actions():
                        if act.menu() is not None:
                            _check_menu(act.menu(), prefix + act.text() + " > ")
                            continue
                        sc = act.shortcut().toString(QKeySequence.PortableText)
                        if sc:
                            label = prefix + act.text()
                            self.assertNotIn(sc, seen, f"Shortcut clash {sc}: {seen.get(sc)} vs {label}")
                            seen[sc] = label

                _check_menu(win.menuBar())
                for sc_obj in win.findChildren(QShortcut):
                    sc = sc_obj.key().toString(QKeySequence.PortableText)
                    if sc:
                        self.assertNotIn(sc, seen, f"QShortcut clash {sc}: {seen.get(sc)} vs QShortcut")
                        seen[sc] = f"QShortcut({sc})"

                # 2. Notes tabs show close button only on active tab and remain readable at 1366x768
                win.resize(1366, 768)
                win.show()
                _APP.processEvents()
                bar = win.notes_tabs.tabBar()
                self.assertEqual(bar.count(), 3)
                bar._sync_close_buttons()
                _APP.processEvents()
                cur_idx = bar.currentIndex()
                for i in range(bar.count()):
                    btn = bar.tabButton(i, QTabBar.RightSide) or bar.tabButton(i, QTabBar.LeftSide)
                    if btn is not None:
                        if i == cur_idx:
                            self.assertTrue(btn.isVisible())
                        else:
                            self.assertFalse(btn.isVisible())
                            self.assertEqual(btn.width(), 0)
                    self.assertGreaterEqual(bar.tabRect(i).width(), 52, f"Notes tab {i} too narrow: {bar.tabRect(i).width()}")
            finally:
                win.close()

        # Saved custom shortcuts are respected on startup
        quire_main.save_cfg({"shortcuts": {"lookup": "Ctrl+Alt+L", "insert_lookup": "Ctrl+Alt+I"}})
        win_custom = quire_main.QuireWindow()
        try:
            self.assertEqual(win_custom.act_lookup.shortcut().toString(QKeySequence.PortableText), "Ctrl+Alt+L")
            self.assertEqual(win_custom.act_insert_lookup.shortcut().toString(QKeySequence.PortableText), "Ctrl+Alt+I")
        finally:
            win_custom.close()

        # 3. Every theme generates existing SVG icons for checked checkboxes and combobox arrows
        url_re = re.compile(r'url\("([^"]+)"\)')
        for t_name, t_vals in themes.THEMES.items():
            qss = themes.build_stylesheet(t_vals)
            self.assertIn("QCheckBox::indicator:checked", qss, t_name)
            self.assertIn("QComboBox::down-arrow", qss, t_name)
            urls = url_re.findall(qss)
            self.assertGreaterEqual(len(urls), 2, f"Expected check and arrow URLs in {t_name}")
            for u in urls:
                self.assertTrue(os.path.isfile(u), f"Missing theme icon SVG {u} for {t_name}")
