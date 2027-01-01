import datetime
import json
import os
import tempfile
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

import tests._base  # noqa: F401  (redirects the config folder first)
import checker
import edition
import focus_tools
import tracker


_APP = QApplication.instance() or QApplication([])


class TestFocusToolsUnit(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        self._cfg_dir = os.path.join(self.root, "_cfg")
        os.makedirs(self._cfg_dir, exist_ok=True)
        self._orig_xdg = os.environ.get("XDG_CONFIG_HOME")
        self._orig_home = os.environ.get("HOME")
        os.environ["XDG_CONFIG_HOME"] = self._cfg_dir
        os.environ["HOME"] = self.root

    def tearDown(self):
        if self._orig_xdg is None:
            os.environ.pop("XDG_CONFIG_HOME", None)
        else:
            os.environ["XDG_CONFIG_HOME"] = self._orig_xdg
        if self._orig_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self._orig_home
        self._tmp.cleanup()

    def test_local_cursor_and_breadcrumb_never_touch_wordlog(self):
        proj = os.path.join(self.root, "novel")
        os.makedirs(proj, exist_ok=True)
        focus_tools.save_local_cursor_pos(proj, "ch1.md", 12, 7, 140)
        focus_tools.save_file_breadcrumb(proj, "ch1.md", "Write Aria's reply", "7pm at desk")

        self.assertFalse(os.path.exists(os.path.join(proj, ".project_wordlog.json")))
        cur = focus_tools.get_local_cursor_pos(proj, "ch1.md")
        self.assertEqual(cur, {"line": 12, "col": 7, "scroll": 140})

        bc = focus_tools.get_active_project_breadcrumb(proj)
        self.assertEqual(bc["rel_path"], "ch1.md")
        self.assertEqual(bc["next_step"], "Write Aria's reply")
        self.assertEqual(bc["line"], 12)

        # Prune deleted file
        removed = focus_tools.prune_local_cursor_state(proj, ["ch2.md"])
        self.assertEqual(removed, 2)
        self.assertIsNone(focus_tools.get_local_cursor_pos(proj, "ch1.md"))
        self.assertIsNone(focus_tools.get_active_project_breadcrumb(proj))

    def test_reentry_context_speaker_and_incomplete_sentence(self):
        txt = "The bell rang across the yard.\n\nARIA: Did you hear that"
        lines, speaker, sug = focus_tools.extract_reentry_context(txt, 3)
        self.assertEqual(speaker, "ARIA")
        self.assertIn("ARIA", sug)
        self.assertTrue(any("bell" in ln for ln in lines))

        txt2 = "She opened the letter and paused halfway through"
        _l2, spk2, sug2 = focus_tools.extract_reentry_context(txt2, 1)
        self.assertEqual(spk2, "")
        self.assertTrue(sug2.startswith("Finish sentence"))

    def test_essay_micro_chunker_and_parser(self):
        md = focus_tools.generate_essay_chunks(1500)
        tasks = focus_tools.parse_unchecked_chunks(md)
        self.assertGreaterEqual(len(tasks), 5)
        self.assertTrue(all(t.startswith(("Draft ", "Check ")) for t in tasks))

        mixed = "- [x] Done step\n- [ ] Next step\n- [ ] Last step\n"
        self.assertEqual(focus_tools.parse_unchecked_chunks(mixed), ["Next step", "Last step"])

    def test_parking_lot_round_trip(self):
        proj = os.path.join(self.root, "proj")
        os.makedirs(proj, exist_ok=True)
        self.assertTrue(focus_tools.append_parking_lot_item(proj, "Check Smith 2021 citation"))
        self.assertTrue(focus_tools.append_parking_lot_item(proj, "Email tutor"))
        items = focus_tools.load_parking_lot_items(proj)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["text"], "Check Smith 2021 citation")
        self.assertFalse(items[0]["done"])
        items[0]["done"] = True
        focus_tools.save_parking_lot_items(proj, items)
        reloaded = focus_tools.load_parking_lot_items(proj)
        self.assertTrue(reloaded[0]["done"])

    def test_scan_lookup_markers(self):
        proj = os.path.join(self.root, "wiki")
        os.makedirs(proj, exist_ok=True)
        fp = os.path.join(proj, "a.md")
        with open(fp, "w", encoding="utf-8") as f:
            f.write("Line one [[LOOKUP: date of treaty]]\nLine two\n")
        found = focus_tools.scan_lookup_markers(proj)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["rel"], "a.md")
        self.assertEqual(found[0]["line"], 1)
        self.assertEqual(found[0]["text"], "date of treaty")

    def test_compassionate_streak_and_days_this_month(self):
        today = datetime.date.today()
        d_map = {
            today.isoformat(): 10,  # below 50w threshold, still counts toward days_written_this_month
            (today - datetime.timedelta(days=1)).isoformat(): 100,
            (today - datetime.timedelta(days=3)).isoformat(): 120,  # 1 missed day in between
        }
        strict = tracker.compute_streak_from_daily(d_map, min_words=50, grace_days_per_week=0)
        self.assertEqual(strict["current_streak"], 1)
        self.assertGreaterEqual(strict["days_written_this_month"], 1)

        # Verify grace day bridges the single gap
        grace = tracker.compute_streak_from_daily(d_map, min_words=50, grace_days_per_week=1)
        self.assertEqual(grace["current_streak"], 2)

    def test_sessions_left_insufficient_range_and_chunks(self):
        proj = os.path.join(self.root, "uni")
        os.makedirs(proj, exist_ok=True)
        tr = tracker.ProjectTracker(proj, mode="uni")
        tr.set_word_cap("essay.md", 2000)

        # Chunk count wins immediately
        c_info = tr.get_sessions_left("essay.md", current_words=200, unchecked_chunks=4)
        self.assertEqual(c_info["mode"], "chunks")
        self.assertEqual(c_info["label"], "4 chunks left")

        # < 5 sessions shows honest insufficient message
        ins = tr.get_sessions_left("essay.md", current_words=200, unchecked_chunks=0)
        self.assertEqual(ins["mode"], "insufficient")
        self.assertIn("more sessions", ins["label"])

        # Add 5 daily entries of 400w each -> 1800w left -> ceil(1800/400)=5, 1.5x buffer=8
        today = datetime.date.today()
        for i in range(5):
            d = (today - datetime.timedelta(days=i)).isoformat()
            tr.data["daily"][d] = {"words": 400, "backlog_words": 0, "seconds": 1800.0}
        rng = tr.get_sessions_left("essay.md", current_words=200, unchecked_chunks=0)
        self.assertEqual(rng["mode"], "range")
        self.assertEqual((rng["low"], rng["high"]), (5, 8))
        self.assertEqual(rng["label"], "5–8 sessions")

    def test_natural_pause_timestamp_helper(self):
        proj = os.path.join(self.root, "p")
        os.makedirs(proj, exist_ok=True)
        tr = tracker.ProjectTracker(proj)
        self.assertEqual(tr.seconds_since_last_keystroke(), float("inf"))
        tr.record_keystroke()
        self.assertLess(tr.seconds_since_last_keystroke(), 1.0)
        self.assertEqual(tr.last_keystroke_ts, tr.last_key_ts)

    def test_delayed_spellhighlighter_skips_active_block(self):
        from PySide6.QtGui import QTextDocument
        doc = QTextDocument("teh wrld\nteh wrld")
        hl = checker.SpellHighlighter(doc)
        hl.delayed_mode = True
        hl.active_block_num = 0
        hl.rehighlight()
        # Active block 0 should have no SpellCheckUnderline; block 1 should
        b0_fmts = [r.format.underlineStyle() for r in doc.findBlockByNumber(0).layout().formats()]
        b1_fmts = [r.format.underlineStyle() for r in doc.findBlockByNumber(1).layout().formats()]
        from PySide6.QtGui import QTextCharFormat
        self.assertNotIn(QTextCharFormat.SpellCheckUnderline, b0_fmts)
        self.assertIn(QTextCharFormat.SpellCheckUnderline, b1_fmts)

    def test_single_instance_ipc_round_trip(self):
        name = f"quire_test_ipc_{os.getpid()}_{int(time.time() * 1000)}"
        received = []
        srv = focus_tools.SingleInstanceServer(server_name=name)
        srv.open_requested.connect(received.append)
        self.assertTrue(srv.start())
        try:
            ok = focus_tools.send_to_running_instance({"folder": "/tmp", "open": "ch1.md", "line": 42}, server_name=name)
            self.assertTrue(ok)
            for _ in range(20):
                _APP.processEvents()
                if received:
                    break
                time.sleep(0.02)
            self.assertEqual(received, [{"folder": "/tmp", "open": "ch1.md", "line": 42}])
        finally:
            srv.stop()

    def test_main_window_typewriter_cursor_memory_and_calm_overcap(self):
        import main as qmain
        proj = os.path.join(self.root, "book")
        os.makedirs(proj, exist_ok=True)
        with open(os.path.join(proj, "ch1.md"), "w", encoding="utf-8") as f:
            f.write("\n".join(f"Paragraph line {i} with a few words." for i in range(1, 30)))
        with open(os.path.join(proj, "ch2.md"), "w", encoding="utf-8") as f:
            f.write("Second chapter short.\n")

        orig_cfg = qmain.CFG_PATH
        qmain.CFG_PATH = os.path.join(self._cfg_dir, "quire-test.json")
        win = None
        try:
            win = qmain.QuireWindow(proj)
            win.resize(1200, 720)
            win.open_project(proj)
            win._open_chapter_rel("ch1.md")
            _APP.processEvents()

            # Typewriter centering sets top/bottom rootFrame margins > 0
            win.toggle_typewriter_mode(True)
            _APP.processEvents()
            rf_fmt = win.editor.document().rootFrame().frameFormat()
            self.assertGreater(rf_fmt.topMargin(), 0)
            self.assertEqual(rf_fmt.topMargin(), rf_fmt.bottomMargin())
            win.toggle_typewriter_mode(False)
            self.assertEqual(win.editor.document().rootFrame().frameFormat().topMargin(), 0)

            # Move cursor in ch1, switch to ch2, switch back -> cursor (line, col) restored
            blk = win.editor.document().findBlockByNumber(9)
            cur = win.editor.textCursor()
            cur.setPosition(blk.position() + 5)
            win.editor.setTextCursor(cur)
            win._open_chapter_rel("ch2.md")
            self.assertEqual(focus_tools.get_local_cursor_pos(proj, "ch1.md")["line"], 10)
            self.assertEqual(focus_tools.get_local_cursor_pos(proj, "ch1.md")["col"], 5)

            # Calm over-cap warning in Uni mode uses neutral amber wording, not red exclamation
            win.app_mode = "uni"
            win.tracker.set_word_cap("ch1.md", 50)
            win._open_chapter_rel("ch1.md")
            win.refresh_bottom_bar()
            self.assertIn("over cap — trim when editing", win.stats_label.text())
            self.assertNotIn("#f38ba8", win.stats_label.styleSheet())

            # Calm Focus Bar hides stats_label in Focus Mode
            win.calm_focus_bar = True
            win.focus_mode = True
            win.refresh_bottom_bar()
            self.assertFalse(win.stats_label.isVisible())

            # Personal-only buttons exist iff not IS_PUBLIC
            self.assertEqual(win.reentry_banner.hemingway_btn is not None, not edition.IS_PUBLIC)
        finally:
            if win is not None:
                win.close()
            qmain.CFG_PATH = orig_cfg

    def test_focus_presets_load_and_normalize(self):
        presets, active = focus_tools.load_focus_presets({})
        names = [p["name"] for p in presets]
        self.assertEqual(names, ["Classic Focus", "Deep Draft", "Paper Zen"])
        self.assertEqual(active, "Classic Focus")

        presets2, active2 = focus_tools.load_focus_presets({
            "focus_presets": [{"name": "Night Sprint", "theme": "Nordic Slate (Cool Dark)", "reading_width": 9999, "typewriter_mode": True}],
            "active_focus_preset": "Missing Name",
        })
        self.assertEqual(len(presets2), 1)
        self.assertEqual(presets2[0]["reading_width"], 1400)
        self.assertTrue(presets2[0]["typewriter_mode"])
        self.assertEqual(active2, "Night Sprint")

    def test_focus_preset_apply_switch_and_restore(self):
        import main as qmain
        proj = os.path.join(self.root, "preset_book")
        os.makedirs(proj, exist_ok=True)
        with open(os.path.join(proj, "ch1.md"), "w", encoding="utf-8") as f:
            f.write("Hello world.\n")

        orig_cfg = qmain.CFG_PATH
        qmain.CFG_PATH = os.path.join(self._cfg_dir, "quire-preset-test.json")
        win = None
        try:
            win = qmain.QuireWindow(proj)
            win.resize(1200, 720)
            win.apply_theme("Catppuccin Mocha (Dark)", save_pref=False)
            win.editor_max_width = 760
            win.typewriter_mode = False
            win.dim_paragraphs = False
            win.calm_focus_bar = False
            win.delayed_spellcheck = False
            win.set_format_bar_minimized(False, save=False)
            win._show_left_pane = True
            win._show_notes_pane = True

            custom = focus_tools.normalize_focus_preset({
                "name": "Sepia Notes",
                "theme": "Warm Sepia (Parchment)",
                "show_left_pane": False,
                "show_notes_pane": True,
                "show_timeline_dock": False,
                "show_workspace_bar": False,
                "minimize_format_bar": True,
                "typewriter_mode": True,
                "dim_paragraphs": True,
                "calm_focus_bar": True,
                "delayed_spellcheck": True,
                "reading_width": 640,
                "fullscreen": False,
            })
            win.focus_presets.append(custom)
            win.select_focus_preset("Sepia Notes")

            # Enter Focus Mode -> preset applied live
            win.toggle_focus_mode(True)
            _APP.processEvents()
            self.assertEqual(win.current_theme, "Warm Sepia (Parchment)")
            self.assertEqual(win.editor_max_width, 640)
            self.assertTrue(win.typewriter_mode)
            self.assertTrue(win.dim_paragraphs)
            self.assertTrue(win.calm_focus_bar)
            self.assertTrue(win.delayed_spellcheck)
            self.assertTrue(win.format_bar_minimized)
            self.assertTrue(win.left_box.isHidden())
            self.assertFalse(win.notes_box.isHidden())

            # Switch preset while already in Focus Mode -> updates live without losing pre-focus state
            win.select_focus_preset("Classic Focus")
            _APP.processEvents()
            self.assertEqual(win.current_theme, "Catppuccin Mocha (Dark)")
            self.assertEqual(win.editor_max_width, 760)
            self.assertFalse(win.typewriter_mode)
            self.assertTrue(win.notes_box.isHidden())

            # Exit Focus Mode -> exact normal-mode settings restored
            win.toggle_focus_mode(False)
            _APP.processEvents()
            self.assertEqual(win.current_theme, "Catppuccin Mocha (Dark)")
            self.assertEqual(win.editor_max_width, 760)
            self.assertFalse(win.typewriter_mode)
            self.assertFalse(win.dim_paragraphs)
            self.assertFalse(win.calm_focus_bar)
            self.assertFalse(win.delayed_spellcheck)
            self.assertFalse(win.format_bar_minimized)
            self.assertFalse(win.left_box.isHidden())
            self.assertFalse(win.notes_box.isHidden())
        finally:
            if win is not None:
                win.close()
            qmain.CFG_PATH = orig_cfg


if __name__ == "__main__":
    unittest.main()
