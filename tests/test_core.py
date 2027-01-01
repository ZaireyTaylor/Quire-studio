from tests._base import *

class TestFormattingAndTracker(unittest.TestCase):
    def test_block_roundtrip_and_word_count_exclusions(self):
        self.assertEqual(formatting.format_block("title", "left", "Ch 1"), "# Ch 1")
        self.assertEqual(formatting.format_block("title", "center", "Ch 1"), '<h1 align="center">Ch 1</h1>')
        self.assertEqual(formatting.parse_block('<h2 align="right">Sub</h2>')[:3], ("subtitle", "right", "Sub"))
        essay = (
            "# MASSEY UNIVERSITY\n**Student:** Z\n\\pagebreak\n"
            "Intro paragraph here. [[TODO: verify]]\n"
            "[[NOTE: standalone]]\n"
            '<h1 align="center">Section</h1>\n'
            "Final words.\n"
            "## References\n\n"
            "Smith, J. (2024). *Book*. Press.\n"
        )
        self.assertEqual(tracker.count_words(essay, exclude_references=True, exclude_cover=True), 6)

    def test_apa7_helpers(self):
        self.assertEqual(formatting.format_apa7_intext("Smith, J.; Jones, K.", "2024", "15"), "(Smith & Jones, 2024, p. 15)")
        self.assertEqual(formatting.format_apa7_intext("Smith, J.; Jones, K.; Lee, M.", "2023"), "(Smith et al., 2023)")
        ref = formatting.format_apa7_reference(
            "Journal Article", "Smith, J.", "2024", "Title", "NZ Journal", "12", "3", "45-60", "10.1234/abc"
        )
        self.assertIn("*NZ Journal*, *12*(3), 45-60.", ref)
        self.assertIn("https://doi.org/10.1234/abc", ref)

    def test_streaks_pace_lecture_notes_and_rename(self):
        with tempfile.TemporaryDirectory() as td:
            tr = tracker.ProjectTracker(td, mode="uni")
            today = datetime.date.today()
            for offset in (0, 1, 2):
                tr.data["daily"][(today - datetime.timedelta(days=offset)).isoformat()] = {"words": 300, "seconds": 600.0}
            st = tr.get_streak_stats()
            self.assertEqual(st["current_streak"], 3)
            self.assertEqual(st["longest_streak"], 3)

            tr.set_word_cap("Course/Essay.md", 2000)
            tr.set_due_date("Course/Essay.md", (today + datetime.timedelta(days=4)).isoformat())
            pace = tr.get_due_pace("Course/Essay.md", 1200)
            self.assertEqual(pace["words_per_day"], 200)

            self.assertTrue(tr.is_lecture_note("Lecture Notes/Week 1.md"))
            tr.set_lecture_note("Course/Notes.md", True)
            self.assertTrue(tr.is_lecture_note("Course/Notes.md"))
            tr.rename_file_metadata("Course/Essay.md", "Course/Essay_Final.md")
            self.assertEqual(tr.get_word_cap("Course/Essay_Final.md"), 2000)
            tr.rename_folder_metadata("Course", "230.111")
            self.assertEqual(tr.get_word_cap("230.111/Essay_Final.md"), 2000)
            tr.remove_file_metadata("230.111/Essay_Final.md")
            self.assertNotIn("230.111/Essay_Final.md", tr.data["word_caps"])


class TestCheckerAndBackup(unittest.TestCase):
    def test_nz_spell_and_prose_analyzer(self):
        for w in ("colour", "colours", "organising", "realising", "defence", "programmes"):
            self.assertFalse(checker._SPELL.unknown([w]), f"Expected known NZ word: {w}")
        sample = (
            "He walked down the pier. He turned left. He stopped.\n"
            '"I think it is cold," she said.\n'
            "Suddenly she began to shiver and he noticed the lantern.\n"
            "He runs across the wet timber toward the ferry.\n"
        )
        rep = checker.analyze_prose(sample, academic_mode=False)
        self.assertEqual(rep["stats"]["dominant_tense"], "Past")
        self.assertTrue(any("runs" in msg for _ln, msg in rep["tense_issues"]))
        self.assertFalse(any(ln == 2 for ln, _msg in rep["tense_issues"]))
        self.assertTrue(any("Filter/distancing" in msg for _ln, msg in rep["craft_issues"]))
        self.assertTrue(any("Sentence-start echo" in msg for _ln, msg in rep["craft_issues"]))

        # Interactive Spellcheck Walkthrough
        ed = quire_main.QTextEdit()
        ed.setPlainText("Teh harbour had teh boat and a wrng word.")
        hits = checker.find_misspelled_words(ed.toPlainText())
        self.assertEqual([h[3] for h in hits], ["Teh", "teh", "wrng"])
        dlg = studio_tools.SpellCheckDialog(None, ed)
        dlg.repl_edit.setText("the")
        dlg.replace_all_current()
        self.assertIn("The harbour had the boat", ed.toPlainText())
        dlg.ignore_once()
        self.assertIn("Spellcheck complete", dlg.progress_lbl.text())
        dlg.close()

    def test_wordlog_merge_and_remote_dict_path(self):
        merged = backup.merge_wordlog_dicts(
            {"daily": {"2026-12-20": {"words": 400, "seconds": 900.0}}, "lecture_notes": ["w1.md"], "chapter_order": ["a.md"]},
            {"daily": {"2026-12-20": {"words": 600, "seconds": 500.0}}, "lecture_notes": ["w2.md"], "chapter_order": ["a.md", "b.md"]},
        )
        self.assertEqual(merged["daily"]["2026-12-20"]["words"], 600)
        self.assertEqual(merged["daily"]["2026-12-20"]["seconds"], 900.0)
        self.assertEqual(merged["lecture_notes"], ["w1.md", "w2.md"])
        self.assertEqual(merged["chapter_order"], ["a.md", "b.md"])
        self.assertEqual(backup._remote_dict_path("gdrive:Quire/Backup"), f"gdrive:Quire/{edition.PROFILE['dict_filename']}")
        self.assertEqual(
            backup.merge_dict_words(["mara", "valerian", "Oakhaven"], ["Mara", "oakhaven", "Kael"]),
            ["Kael", "Mara", "Oakhaven", "valerian"],
        )

    def test_themes_cover_all_stages(self):
        all_stages = tracker.ALL_MODE_STAGES
        for tname, t in themes.THEMES.items():
            for st in all_stages:
                self.assertIn(st, t["stages"], f"{st} missing in {tname}")
            qss = themes.build_stylesheet(t)
            for token in ("QTabBar::tab:selected", "QPushButton:checked", "QLineEdit", "QTableWidget"):
                self.assertIn(token, qss, f"{token} missing in stylesheet for {tname}")


class TestExporterAndTools(unittest.TestCase):
    def test_exports_strip_markers_and_apply_academic_spacing(self):
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "Lecture Notes"))
            with open(os.path.join(td, "Lecture Notes", "Week 1.md"), "w", encoding="utf-8") as f:
                f.write("Lecture note excluded")
            with open(os.path.join(td, "a.md"), "w", encoding="utf-8") as f:
                f.write("Body text [[TODO: remove]] here.")
            with open(os.path.join(td, "b.md"), "w", encoding="utf-8") as f:
                f.write("Second chapter text.")
            meta = {"name": "Student", "student_id": "123", "paper": "230.111", "lecturer": "Dr X"}
            compiled = exporter.compile_export_markdown(td, scope="book", academic_style=True, references_text="Ref A.", massey_meta=meta)
            self.assertNotIn("[[TODO", compiled)
            self.assertNotIn("Lecture note excluded", compiled)

            docx_p = os.path.join(td, "out.docx")
            epub_p = os.path.join(td, "out.epub")
            pdf_p = os.path.join(td, "out.pdf")
            exporter.export_custom(td, docx_p, scope="book", academic_style=True, references_text="Ref A.", massey_meta=meta)
            exporter.export_custom(td, epub_p, scope="book", academic_style=False)
            exporter.export_custom(td, pdf_p, scope="book", page_size_name="A4 (Standard)", academic_style=True, references_text="Ref A.", massey_meta=meta)
            self.assertGreater(os.path.getsize(pdf_p), 1000)
            self.assertGreater(os.path.getsize(epub_p), 500)
            with zipfile.ZipFile(docx_p) as z:
                self.assertIn("480", z.read("word/styles.xml").decode("utf-8"))

    def test_snapshots_markers_sources_and_antigravity_bridge(self):
        with tempfile.TemporaryDirectory() as td:
            ch_p = os.path.join(td, "ch1.md")
            with open(ch_p, "w", encoding="utf-8") as f:
                f.write("Aria walked.\n[[TODO: check]]\n")
            fr = studio_tools.FindReplaceDialog(None, td, None)
            fr.find_edit.setText("Aria")
            fr.repl_edit.setText("Kiri")
            with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
                fr.run_replace()
            snaps = os.listdir(os.path.join(td, ".snapshots", "ch1.md"))
            self.assertTrue(any("before_bulk_replace" in s for s in snaps))

            with open(ch_p, "r", encoding="utf-8") as f:
                ch_txt = f.read()
            sd = studio_tools.SnapshotDialog(None, td, "ch1.md", ch_txt, None)
            self.assertIn("Aria", sd.diff_left.toPlainText())
            self.assertIn("Kiri", sd.diff_right.toPlainText())
            sd.close()

            mn = studio_tools.MarkerNavigatorDialog(None, td)
            self.assertEqual(mn.tbl.rowCount(), 1)
            mn.close()

            studio_tools.save_source_library(td, [{"author": "King, M.", "year": "2003", "title": "History", "quotes": [{"text": "Q", "page": "1", "tags": ["#nz"]}]}])
            self.assertIn("#nz", studio_tools.extract_lookup_terms(td))

            prompt = antigrav_bridge.build_review_prompt("Prose & Pacing Critique", "ch1.md", "Sample text.")
            self.assertGreater(antigrav_bridge.estimate_tokens(prompt), 5)
            os.makedirs(os.path.join(td, "Arc 1"), exist_ok=True)
            os.makedirs(os.path.join(td, "Arc 2"), exist_ok=True)
            with open(os.path.join(td, "Arc 1", "c1.md"), "w", encoding="utf-8") as f:
                f.write("Arc one chapter one.")
            with open(os.path.join(td, "Arc 2", "c2.md"), "w", encoding="utf-8") as f:
                f.write("Arc two chapter two.")
            arc_title, arc_docs = antigrav_bridge.collect_scope_documents(td, scope="arc", arc_name="Arc 1")
            self.assertEqual(arc_title, "Arc: Arc 1")
            self.assertEqual([r for r, _ in arc_docs], [os.path.join("Arc 1", "c1.md")])
            book_title, book_docs = antigrav_bridge.collect_scope_documents(td, scope="book")
            self.assertGreaterEqual(len(book_docs), 3)
            book_prompt = antigrav_bridge.build_review_prompt(
                "Full Book / Arc Continuity & Pacing Audit", "", "", scope="book", documents=book_docs, scope_title=book_title
            )
            self.assertIn("Arc one chapter one.", book_prompt)
            self.assertIn("Arc two chapter two.", book_prompt)

            dlg = antigrav_bridge.AntigravityReviewDialog(
                None, td, "ch1.md", "Sample text.", arcs=["Arc 1", "Arc 2"], default_scope="arc", default_arc="Arc 1"
            )
            self.assertEqual(dlg.scope_cb.currentData(), "arc")
            self.assertIn("Arc one chapter one.", dlg._current_prompt())
            dlg.scope_cb.setCurrentIndex(dlg.scope_cb.findData("book"))
            self.assertIn("Arc two chapter two.", dlg._current_prompt())
            dlg.close()

            class _FakeProc:
                def __init__(self, stdout="Looks good!", stderr="", rc=0, slow_once=False):
                    self.stdout = stdout
                    self.stderr = stderr
                    self.returncode = rc
                    self._slow_once = slow_once
                def poll(self):
                    return self.returncode
                def communicate(self, timeout=None):
                    if self._slow_once:
                        self._slow_once = False
                        raise subprocess.TimeoutExpired(["agy"], timeout or 1.5)
                    return self.stdout, self.stderr

            worker = antigrav_bridge.AntigravityWorker(prompt, td, "default")
            out, confirmed = [], []
            worker.finished_ok.connect(out.append)
            worker.prompt_received.connect(lambda: confirmed.append(True))
            with patch("shutil.which", return_value="/usr/bin/agy"), patch("subprocess.Popen", return_value=_FakeProc(slow_once=True)) as mock_small:
                worker.run()
            self.assertEqual(out, ["Looks good!"])
            self.assertEqual(confirmed, [True])
            small_cmd = mock_small.call_args.args[0]
            self.assertTrue(any(a.startswith("--print=") for a in small_cmd))
            self.assertEqual(small_cmd[1:3], ["--output-format", "text"])
            self.assertNotIn("--model", small_cmd)

            # Large full-book prompt (>90KB) stages to .notes/.antigrav_review_input.md and cleans up
            big_worker = antigrav_bridge.AntigravityWorker("word " * 20000, td, "Gemini Helium (Medium)")
            big_out = []
            big_worker.finished_ok.connect(big_out.append)
            with patch("shutil.which", return_value="/usr/bin/agy"), patch("subprocess.Popen", return_value=_FakeProc()) as mock_run:
                big_worker.run()
            self.assertEqual(big_out, ["Looks good!"])
            big_cmd = mock_run.call_args.args[0]
            self.assertIn("Gemini Helium (Medium)", big_cmd)
            self.assertTrue(any(".antigrav_review_input.md" in a for a in big_cmd))
            self.assertFalse(os.path.exists(os.path.join(td, ".notes", ".antigrav_review_input.md")))
            self.assertGreaterEqual(antigrav_bridge.estimate_review_seconds(25000, "Gemini Neon (High)"), 40)

            # Universal AI client detection
            with patch("shutil.which", return_value=None):
                self.assertEqual(antigrav_bridge.detect_installed_ai_clients(), [])
            with patch("shutil.which", side_effect=lambda b: f"/usr/bin/{b}" if b in ("claude", "agy") else None):
                det = antigrav_bridge.detect_installed_ai_clients()
                self.assertEqual([c["id"] for c in det], ["agy", "claude"])
            with patch("shutil.which", side_effect=lambda b: "/usr/bin/ollama" if b == "ollama" else None), \
                 patch("subprocess.run") as mock_olist:
                mock_olist.return_value.returncode = 0
                mock_olist.return_value.stdout = "NAME\tID\tSIZE\nllama3.2:latest\tabc\t2GB\n"
                det_ol = antigrav_bridge.detect_installed_ai_clients()
                self.assertEqual([c["id"] for c in det_ol], ["ollama"])
                self.assertEqual(det_ol[0]["models"], [("llama3.2:latest", "llama3.2:latest")])

            # Stripped-back Copy & Paste mode when no AI clients are detected
            cp_dlg = antigrav_bridge.AntigravityReviewDialog(
                None, td, "ch1.md", "Sample text for copy mode.", detected_clients=[]
            )
            self.assertTrue(cp_dlg.send_btn.isHidden())
            self.assertTrue(cp_dlg.client_cb.isHidden())
            self.assertTrue(cp_dlg.model_cb.isHidden())
            self.assertTrue(cp_dlg.save_note_btn.isHidden())
            self.assertTrue(cp_dlg.copy_resp_btn.isHidden())
            self.assertEqual(cp_dlg.copy_prompt_btn.text(), "Copy Prompt to Clipboard")
            self.assertIn("Sample text for copy mode.", cp_dlg.output_view.toPlainText())
            cp_dlg.close()

            # Full client mode dynamically switches models & button label
            fake_clients = [
                {"id": "claude", "name": "Claude Code", "binary": "claude", "transport": "stdin", "models": [("Default (CLI Setting)", "default"), ("sonnet", "sonnet")]},
                {"id": "ollama", "name": "Ollama (Local)", "binary": "ollama", "transport": "stdin", "models": [("llama3.2", "llama3.2")]},
            ]
            ai_dlg = antigrav_bridge.AIReviewDialog(
                None, td, "ch1.md", "Sample text.", detected_clients=fake_clients
            )
            self.assertFalse(ai_dlg.send_btn.isHidden())
            self.assertFalse(ai_dlg.model_cb.isHidden())
            self.assertEqual(ai_dlg.send_btn.text(), "Send to Claude Code")
            ai_dlg.client_cb.setCurrentIndex(1)
            self.assertEqual(ai_dlg.send_btn.text(), "Send to Ollama (Local)")
            self.assertEqual(ai_dlg.model_cb.itemData(0), "llama3.2")
            ai_dlg.close()

            # Stdin-based AIReviewWorker (claude) writes prompt to stdin
            written = []
            class _FakeStdin:
                def write(self, data):
                    written.append(data)
                def close(self):
                    pass
            class _FakeStdinProc(_FakeProc):
                def __init__(self):
                    super().__init__(stdout="Claude feedback!")
                    self.stdin = _FakeStdin()
            c_worker = antigrav_bridge.AIReviewWorker("Review me!", td, "sonnet", client_id="claude")
            c_out = []
            c_worker.finished_ok.connect(c_out.append)
            with patch("shutil.which", return_value="/usr/bin/claude"), patch("subprocess.Popen", return_value=_FakeStdinProc()) as mock_c:
                c_worker.run()
            self.assertEqual(c_out, ["Claude feedback!"])
            self.assertEqual(mock_c.call_args.args[0], ["/usr/bin/claude", "-p", "--output-format", "text", "--model", "sonnet"])
            self.assertEqual("".join(written), "Review me!")

            # Horizontal Story Timeline (characters, locations over time, chapter assignment & persistence)
            os.makedirs(os.path.join(td, ".notes"), exist_ok=True)
            with open(os.path.join(td, ".notes", "characters.md"), "w", encoding="utf-8") as f:
                f.write("# Aria\n- **Kiri**: Navigator\n")
            self.assertEqual(timeline_view.parse_character_names_from_notes(td), ["Aria", "Kiri"])
            tl = timeline_view.TimelineDialog(None, td, chapters=["Arc 1/c1.md", "Arc 2/c2.md"])
            tl.add_character("Aria")
            tl.add_timepoint("Day 1 — Dawn", "Harbour Arrival", "Arc 1/c1.md")
            tl.add_timepoint("Day 2 — Dusk", "Storm Crossing", "Arc 2/c2.md")
            tl.table.item(1, 0).setText("Red Harbour")
            tl.table.item(1, 1).setText("Open Sea")
            tl.move_selected_timepoint(-1)
            tl.close()
            reloaded = timeline_view.load_story_timeline(td)
            self.assertEqual(len(reloaded["characters"]), 1)
            self.assertEqual([p["time_label"] for p in reloaded["points"]], ["Day 2 — Dusk", "Day 1 — Dawn"])
            self.assertEqual(reloaded["points"][0]["chapter_rel"], "Arc 2/c2.md")
            cid = reloaded["characters"][0]["id"]
            self.assertEqual(reloaded["points"][0]["locations"][cid], "Open Sea")
            self.assertEqual(reloaded["points"][1]["locations"][cid], "Red Harbour")

            # Auto-import from .notes/timeline.md (headings + bullets) & table parsing
            with tempfile.TemporaryDirectory() as td_md:
                os.makedirs(os.path.join(td_md, ".notes"), exist_ok=True)
                with open(os.path.join(td_md, ".notes", "timeline.md"), "w", encoding="utf-8") as f:
                    f.write(
                        "# Timeline\n"
                        "## Day 1 — Dawn: Arrival\n"
                        "- Chapter: c1\n"
                        "- **Aria**: Red Harbour\n"
                        "- Kiri: Tavern\n"
                        "- Notes: First landing\n"
                    )
                tl_auto = timeline_view.TimelineDialog(None, td_md, chapters=["Arc 1/c1.md", "Arc 2/c2.md"])
                self.assertEqual(len(tl_auto.data["points"]), 1)
                self.assertEqual(tl_auto.data["points"][0]["chapter_rel"], "Arc 1/c1.md")
                self.assertEqual({c["name"] for c in tl_auto.data["characters"]}, {"Aria", "Kiri"})
                # Re-importing should be non-destructive & idempotent
                tl_auto.import_from_timeline_md()
                self.assertEqual(len(tl_auto.data["points"]), 1)
                tl_auto.close()

            with tempfile.TemporaryDirectory() as td_tbl:
                with open(os.path.join(td_tbl, "timeline.md"), "w", encoding="utf-8") as f:
                    f.write(
                        "| Time | Event | Chapter | Aria | Kiri |\n"
                        "| --- | --- | --- | --- | --- |\n"
                        "| Day 3 | Siege | Arc 2/c2.md | Walls | Gate |\n"
                    )
                parsed_tbl = timeline_view.parse_timeline_from_markdown(td_tbl, chapters=["Arc 1/c1.md", "Arc 2/c2.md"])
                self.assertEqual(parsed_tbl["characters"], ["Aria", "Kiri"])
                self.assertEqual(parsed_tbl["points"][0]["chapter_rel"], "Arc 2/c2.md")
                self.assertEqual(parsed_tbl["points"][0]["char_locations"], {"Aria": "Walls", "Kiri": "Gate"})

            # Timeline QoL: ghost carry-forward, Ctrl+D fill, unassigned chapters, filter, export .md round-trip
            with tempfile.TemporaryDirectory() as td_qol:
                tl_q = timeline_view.TimelineDialog(None, td_qol, chapters=["Arc 1/c1.md", "Arc 2/c2.md"])
                tl_q.add_character("Aria")
                tl_q.add_character("Kiri")
                tl_q.add_timepoint("Day 1", "Start", "Arc 1/c1.md")
                tl_q.add_timepoint("Day 2", "Continue", "")
                self.assertEqual(tl_q.get_unassigned_chapters(), ["Arc 2/c2.md"])
                tl_q.table.item(1, 0).setText("Lighthouse")
                tl_q._rebuild_ghosts_only()
                self.assertEqual(tl_q.table.item(1, 1).data(0x0100), "ghost")
                self.assertIn("Lighthouse", tl_q.table.item(1, 1).text())
                tl_q.table.setCurrentCell(1, 1)
                tl_q.fill_location_from_previous()
                self.assertEqual(tl_q.data["points"][1]["locations"][tl_q.data["characters"][0]["id"]], "Lighthouse")
                tl_q.apply_filter("kiri")
                self.assertTrue(tl_q.table.isRowHidden(1))
                self.assertFalse(tl_q.table.isRowHidden(2))
                tl_q.apply_filter("")
                exp_p = tl_q.export_to_timeline_md()
                self.assertTrue(os.path.isfile(exp_p))
                re_parsed = timeline_view.parse_timeline_from_markdown(td_qol, chapters=["Arc 1/c1.md", "Arc 2/c2.md"])
                self.assertEqual(len(re_parsed["points"]), 2)
                self.assertEqual(re_parsed["points"][1]["char_locations"].get("Aria"), "Lighthouse")
                tl_q.close()

            # Multiple chapters assigned to the same timepoint (persist + toggle + md round-trip)
            with tempfile.TemporaryDirectory() as td_mc:
                tl_mc = timeline_view.TimelineDialog(None, td_mc, chapters=["Arc 1/c1.md", "Arc 2/c2.md"])
                tl_mc.add_timepoint("Day 1", "Converge", "Arc 1/c1.md")
                tl_mc._toggle_col_chapter(0, "Arc 2/c2.md")
                self.assertEqual(timeline_view.get_point_chapters(tl_mc.data["points"][0]), ["Arc 1/c1.md", "Arc 2/c2.md"])
                self.assertEqual(tl_mc.data["points"][0]["chapter_rel"], "Arc 1/c1.md")
                self.assertIn("Arc 1/c1.md", tl_mc.table.item(0, 0).text())
                self.assertIn("Arc 2/c2.md", tl_mc.table.item(0, 0).text())
                self.assertEqual(tl_mc.get_unassigned_chapters(), [])
                tl_mc.export_to_timeline_md()
                tl_mc.close()

                reloaded_mc = timeline_view.load_story_timeline(td_mc)
                self.assertEqual(reloaded_mc["points"][0]["chapters"], ["Arc 1/c1.md", "Arc 2/c2.md"])
                self.assertEqual(reloaded_mc["points"][0]["chapter_rel"], "Arc 1/c1.md")

                parsed_tbl_mc = timeline_view.parse_timeline_from_markdown(td_mc, chapters=["Arc 1/c1.md", "Arc 2/c2.md"])
                self.assertEqual(parsed_tbl_mc["points"][0]["chapters"], ["Arc 1/c1.md", "Arc 2/c2.md"])

                tl_mc2 = timeline_view.TimelineDialog(None, td_mc, chapters=["Arc 1/c1.md", "Arc 2/c2.md"])
                tl_mc2._toggle_col_chapter(0, "Arc 1/c1.md")
                self.assertEqual(tl_mc2.data["points"][0]["chapters"], ["Arc 2/c2.md"])
                self.assertEqual(tl_mc2.data["points"][0]["chapter_rel"], "Arc 2/c2.md")
                tl_mc2.close()

            with tempfile.TemporaryDirectory() as td_h_mc:
                os.makedirs(os.path.join(td_h_mc, ".notes"), exist_ok=True)
                with open(os.path.join(td_h_mc, ".notes", "timeline.md"), "w", encoding="utf-8") as f:
                    f.write("## Day 2 — Split\n- Chapters: Arc 1/c1.md, Arc 2/c2.md\n")
                parsed_h_mc = timeline_view.parse_timeline_from_markdown(td_h_mc, chapters=["Arc 1/c1.md", "Arc 2/c2.md"])
                self.assertEqual(parsed_h_mc["points"][0]["chapters"], ["Arc 1/c1.md", "Arc 2/c2.md"])

            # Timeline UX: ghost-cell delegate strips '↳ ', col_width persists, 3+ chapters compact in Row 0
            with tempfile.TemporaryDirectory() as td_ux:
                tl_ux = timeline_view.TimelineDialog(None, td_ux, chapters=["Arc 1/c1.md", "Arc 1/c2.md", "Arc 2/c3.md"])
                tl_ux.add_character("Aria")
                tl_ux.add_timepoint("Day 1", "Converge", chapters=["Arc 1/c1.md", "Arc 1/c2.md", "Arc 2/c3.md"])
                tl_ux.add_timepoint("Day 2", "After", "")
                tl_ux.table.item(1, 0).setText("Citadel")
                tl_ux._rebuild_ghosts_only()
                row0_txt = tl_ux.table.item(0, 0).text()
                self.assertIn("c1", row0_txt)
                self.assertIn("c3", row0_txt)
                self.assertNotIn("Arc 1/c1.md", row0_txt)
                self.assertIn("Arc 1/c1.md", tl_ux.table.item(0, 0).toolTip())
                tl_ux.set_col_width(145)
                self.assertEqual(tl_ux.data["col_width"], 145)
                ghost_ed = quire_main.QLineEdit()
                delegate = tl_ux.table.itemDelegate()
                delegate.setEditorData(ghost_ed, tl_ux.table.model().index(1, 1))
                self.assertEqual(ghost_ed.text(), "Citadel")
                tl_ux.close()
                self.assertEqual(timeline_view.load_story_timeline(td_ux).get("col_width"), 145)

    def test_backup_helpers_auth_detection_and_per_project_targets(self):
        from backup import extract_rclone_remote_name, is_rclone_auth_error, resolve_project_backup_target

        self.assertEqual(extract_rclone_remote_name("gdrive:Quire/Backup"), "gdrive:")
        self.assertEqual(extract_rclone_remote_name("  onedrive:Notes  "), "onedrive:")
        self.assertEqual(extract_rclone_remote_name("/tmp/local"), "")
        self.assertEqual(extract_rclone_remote_name(":bad"), "")

        exact_err = (
            '2026/12/28 14:50:00 CRITICAL: Failed to create file system for "gdrive:Scriptorium/Chapters": '
            'couldn\'t fetch token: invalid_grant: maybe token expired? - try refreshing with "rclone config reconnect gdrive:"'
        )
        self.assertTrue(is_rclone_auth_error(exact_err))
        self.assertTrue(is_rclone_auth_error("oauth2: cannot fetch token: 400 Bad Request"))
        self.assertFalse(is_rclone_auth_error("network timeout contacting server"))

        # Per-project subfolder resolution, no double-nesting, flat mode, and override
        self.assertEqual(
            resolve_project_backup_target("gdrive:Quire/Backup", "/home/u/MyNovel", per_project_subfolder=True),
            "gdrive:Quire/Backup/MyNovel",
        )
        self.assertEqual(
            resolve_project_backup_target("gdrive:", "/home/u/UniWork", per_project_subfolder=True),
            "gdrive:UniWork",
        )
        self.assertEqual(
            resolve_project_backup_target("gdrive:Quire/MyNovel/", "/home/u/MyNovel", per_project_subfolder=True),
            "gdrive:Quire/MyNovel",
        )
        self.assertEqual(
            resolve_project_backup_target("gdrive:Quire/Backup", "/home/u/MyNovel", per_project_subfolder=False),
            "gdrive:Quire/Backup",
        )
        self.assertEqual(
            resolve_project_backup_target(
                "gdrive:Quire/Backup", "/home/u/MyNovel",
                per_project_subfolder=True, override_remote="gdrive:Custom/Uni",
            ),
            "gdrive:Custom/Uni",
        )

    def test_mermaid_flowchart_svg_rendering_in_preview(self):
        import base64
        import re
        from formatting import render_markdown_preview_html

        md = (
            "# Wiki Process\n\n"
            "```mermaid\n"
            "flowchart TD\n"
            "    subgraph Review\n"
            "        A([Draft]) --> B{Valid?}\n"
            "        B -->|Yes| C[Publish]\n"
            "        B -->|No| A\n"
            "    end\n"
            "```\n\n"
            "```mermaid\n"
            "flowchart LR\n"
            "    Start(Begin) --> Mid[Process] --> End([Done])\n"
            "```\n\n"
            "```mermaid\n"
            "sequenceDiagram\n"
            "    Alice->>Bob: Hi\n"
            "```\n\n"
            "```python\n"
            "print('hello')\n"
            "```\n"
        )
        html_out = render_markdown_preview_html(md, theme={})
        imgs = re.findall(r"<img src='data:image/svg\+xml;base64,([^']+)'", html_out)
        self.assertEqual(len(imgs), 2)

        svg_td = base64.b64decode(imgs[0]).decode("utf-8")
        for needle in ("Review", "Draft", "Valid?", "Yes", "Publish", "No", "<polygon"):
            self.assertIn(needle, svg_td)
        self.assertNotIn("<marker", svg_td)

        svg_lr = base64.b64decode(imgs[1]).decode("utf-8")
        for needle in ("Begin", "Process", "Done", "<polygon"):
            self.assertIn(needle, svg_lr)

        # Unsupported Mermaid diagrams and normal code blocks stay as <pre>
        self.assertIn("sequenceDiagram", html_out)
        self.assertIn("print(&#x27;hello&#x27;)", html_out)
        self.assertEqual(html_out.count("<pre "), 2)

    def test_preview_toc_callouts_missing_wikilinks_and_clickable_checkboxes(self):
        from formatting import render_markdown_preview_html

        md = (
            "# Guide Home\n"
            "> [!NOTE] Overview\n"
            "> Helpful note body.\n\n"
            "> [!WARNING]\n"
            "> Double check citations.\n\n"
            "## Section One\n"
            "See [[Existing]] and [[Missing Page]].\n"
            "- [ ] Unchecked item\n"
            "- [x] Checked item\n\n"
            "### Detail Sub\n"
            "More text.\n"
        )
        html_out = render_markdown_preview_html(
            md,
            theme={},
            existing_pages={"existing"},
            include_toc=True,
        )
        # Auto-TOC with 3 headings & anchors
        self.assertIn("On This Page", html_out)
        for anchor in ("hd-0", "hd-1", "hd-2"):
            self.assertIn(f"name='{anchor}'", html_out)
            self.assertIn(f"href='#{anchor}'", html_out)
        # Callout boxes
        self.assertIn("Overview", html_out)
        self.assertIn("Helpful note body.", html_out)
        self.assertIn("Warning", html_out)
        self.assertIn("Double check citations.", html_out)
        # Existing vs missing wikilink styling
        self.assertIn("href='wikilink:Existing'", html_out)
        self.assertNotIn("Existing<sup>+</sup>", html_out)
        self.assertIn("Missing Page<sup>+</sup>", html_out)
        # Clickable checkboxes referencing 0-based source line indices
        self.assertIn("href='togglechk:9'", html_out)
        self.assertIn("href='togglechk:10'", html_out)

    def test_spellchecker_skips_fenced_code_image_paths_and_urls(self):
        from checker import find_misspelled_words

        fence = chr(96) * 3
        sample = (
            "This line has a teh misspeld word.\n"
            "![Harbour sketch](images/harbour_sketch.png)\n"
            "See [Docs](https://example.invalid/foo_bar.html) and https://example.invalid/bazqux\n"
            f"{fence}mermaid\n"
            "flowchart TD\n"
            "    xyzabc[qwrtyuiop] --> asdfghjk\n"
            f"{fence}\n"
            f"{fence}python\n"
            "def frobnicator():\n"
            "    return zzzxxyy\n"
            f"{fence}\n"
        )
        hits = find_misspelled_words(sample)
        flagged = {raw.lower() for _blk, _col, _ln, raw, _line in hits}
        self.assertIn("teh", flagged)
        self.assertIn("misspeld", flagged)
        for skip_tok in ("png", "harbour_sketch", "bazqux", "xyzabc", "qwrtyuiop", "asdfghjk", "frobnicator", "zzzxxyy"):
            self.assertNotIn(skip_tok, flagged)

    def test_fuzzy_match_and_export_mermaid_preprocessing(self):
        from dialogs import fuzzy_match_score
        from exporter import _build_print_document, _replace_mermaid_blocks_with_pngs

        # Ranking: prefix > substring > ordered subsequence > non-match
        self.assertGreater(fuzzy_match_score("alch", "Alchemy.md"), fuzzy_match_score("alch", "Lore/Alchemy.md"))
        self.assertGreater(fuzzy_match_score("alch", "Lore/Alchemy.md"), fuzzy_match_score("alch", "a_l_c_h.md"))
        self.assertEqual(fuzzy_match_score("zzz", "Lore/Alchemy.md"), 0)

        fence = chr(96) * 3
        md = (
            "# Export Test\n\n"
            "> [!NOTE] Export Callout\n"
            "> Styled callout body.\n\n"
            f"{fence}mermaid\n"
            "flowchart LR\n"
            "    A([Start]) --> B[End]\n"
            f"{fence}\n"
        )
        # PDF/print document embeds image + callout text without crashing
        doc = _build_print_document(md, academic_style=False)
        self.assertIn("Export Callout", doc.toPlainText())
        self.assertIn("\ufffc", doc.toPlainText())

        # Pandoc preprocessor replaces mermaid block with PNG file link
        with tempfile.TemporaryDirectory() as td:
            out_md = _replace_mermaid_blocks_with_pngs(md, td)
            self.assertIn("![Flowchart 1](", out_md)
            self.assertTrue(os.path.isfile(os.path.join(td, "flowchart_1.png")))

    def test_cross_platform_config_paths_and_bug_sanitizer(self):
        import bug_reporter
        from edition import get_config_dir, get_config_file_path

        # Linux default and XDG_CONFIG_HOME
        self.assertEqual(
            get_config_file_path("quire-studio.json", platform_name="linux", env={}),
            os.path.join(os.path.expanduser("~/.config"), "quire-studio.json"),
        )
        self.assertEqual(
            get_config_dir(platform_name="linux", env={"XDG_CONFIG_HOME": "/tmp/custom_cfg"}),
            "/tmp/custom_cfg",
        )
        # Windows APPDATA
        win_dir = get_config_dir(platform_name="win32", env={"APPDATA": r"C:\Users\Alice\AppData\Roaming"})
        self.assertTrue(win_dir.endswith("Quire"))
        self.assertIn("Alice", win_dir)
        # macOS Application Support
        mac_file = get_config_file_path("quire-studio.json", platform_name="darwin", env={})
        self.assertTrue(mac_file.endswith(os.path.join("Library", "Application Support", "Quire", "quire-studio.json")))

        # Bug reporter path sanitizer scrubs Linux, macOS, and Windows user homes
        raw = (
            r"Linux /home/alice/Book/ch1.md | "
            r"macOS /Users/bob/Docs/ch2.md | "
            r"Win C:\Users\Carol\Notes\ch3.md | "
            r"WinSlash C:/Users/Dave/Notes/ch4.md"
        )
        cleaned = bug_reporter._sanitize_paths(raw)
        for name in ("alice", "bob", "Carol", "Dave"):
            self.assertNotIn(name, cleaned)
        self.assertIn("~/Book/ch1.md", cleaned)
        self.assertIn("~/Docs/ch2.md", cleaned)
        self.assertIn(r"~\Notes\ch3.md", cleaned)
        self.assertIn("~/Notes/ch4.md", cleaned)

    def test_cross_platform_subprocess_tts_and_fonts(self):
        from edition import default_mono_font, default_serif_font, subprocess_kwargs
        from feature_pack import detect_tts_backend

        self.assertEqual(subprocess_kwargs("win32"), {"creationflags": 0x08000000})
        self.assertEqual(subprocess_kwargs("linux"), {})
        self.assertEqual(subprocess_kwargs("darwin"), {})

        self.assertEqual(default_serif_font("linux"), "Liberation Serif")
        self.assertEqual(default_serif_font("win32"), "Times New Roman")
        self.assertEqual(default_serif_font("darwin"), "Times New Roman")
        self.assertEqual(default_mono_font("linux"), "Monospace")
        self.assertEqual(default_mono_font("win32"), "Consolas")
        self.assertEqual(default_mono_font("darwin"), "Menlo")

        self.assertEqual(detect_tts_backend("darwin", which_fn=lambda c: "/usr/bin/say" if c == "say" else None), "say")
        self.assertIsNone(detect_tts_backend("darwin", which_fn=lambda _c: None))
        self.assertEqual(detect_tts_backend("win32", which_fn=lambda c: "C:\\pwsh.exe" if c == "pwsh" else None), "pwsh")
        self.assertEqual(detect_tts_backend("win32", which_fn=lambda c: "C:\\powershell.exe" if c == "powershell" else None), "powershell")
        self.assertEqual(detect_tts_backend("linux", which_fn=lambda c: "/usr/bin/espeak-ng" if c == "espeak-ng" else None), "espeak-ng")

    def test_windows_icon_and_build_script_contract(self):
        import importlib.util
        import struct
        import updater

        ico_path = os.path.join(ROOT, "assets", "quire-studio.ico")
        self.assertTrue(os.path.isfile(ico_path))
        with open(ico_path, "rb") as f:
            raw = f.read()
        self.assertEqual(raw[:4], b"\x00\x00\x01\x00")
        frame_count = struct.unpack("<H", raw[4:6])[0]
        self.assertGreaterEqual(frame_count, 4)

        spec = importlib.util.spec_from_file_location("build_windows", os.path.join(ROOT, "scripts", "build_windows.py"))
        bw = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bw)

        self.assertEqual(bw.archive_name("x86_64"), "QuireStudio-Windows-x86_64.zip")
        self.assertTrue(updater.expected_asset_name(arch="x86_64", platform_name="win32").endswith("-Windows-x86_64.zip"))

        cmd = bw.build_pyinstaller_cmd("pyinstaller.exe", r"C:\en.json.gz", ico_path, path_sep=";")
        self.assertIn("--icon", cmd)
        self.assertIn(ico_path, cmd)
        self.assertIn("sardinia_map", cmd)
        self.assertIn("--exclude-module", cmd)
        self.assertIn("dicts;dicts", cmd)
        self.assertIn(r"C:\en.json.gz;spellchecker/resources", cmd)
        joined = " ".join(cmd)
        self.assertNotIn("personal_overlay.json", joined)
        self.assertNotIn("QuirePersonal", joined)

        wf_path = os.path.join(ROOT, ".github", "workflows", "build-windows.yml")
        self.assertTrue(os.path.isfile(wf_path))
        with open(wf_path, "r", encoding="utf-8") as f:
            wf_text = f.read()
        for token in ("windows-latest", "scripts/build_windows.py", "QuireStudio-Windows-x86_64.zip"):
            self.assertIn(token, wf_text)

    def test_macos_icon_and_build_script_contract(self):
        import importlib.util
        import struct
        import updater

        icns_path = os.path.join(ROOT, "assets", "quire-studio.icns")
        self.assertTrue(os.path.isfile(icns_path))
        with open(icns_path, "rb") as f:
            raw = f.read()
        self.assertEqual(raw[:4], b"icns")
        declared_len = struct.unpack(">I", raw[4:8])[0]
        self.assertEqual(declared_len, len(raw))
        ostypes = set()
        pos = 8
        while pos + 8 <= len(raw):
            ostypes.add(raw[pos:pos + 4])
            chunk_len = struct.unpack(">I", raw[pos + 4:pos + 8])[0]
            self.assertGreater(chunk_len, 8)
            pos += chunk_len
        for tag in (b"icp4", b"ic08", b"ic10"):
            self.assertIn(tag, ostypes)

        spec = importlib.util.spec_from_file_location("build_macos", os.path.join(ROOT, "scripts", "build_macos.py"))
        bm = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bm)

        self.assertEqual(bm.archive_name("arm64"), "QuireStudio-macOS-arm64.zip")
        self.assertTrue(updater.expected_asset_name(arch="arm64", platform_name="darwin").endswith("-macOS-arm64.zip"))

        cmd = bm.build_pyinstaller_cmd("pyinstaller", "/tmp/en.json.gz", icns_path)
        self.assertIn("--icon", cmd)
        self.assertIn(icns_path, cmd)
        self.assertIn("--osx-bundle-identifier", cmd)
        self.assertIn("--exclude-module", cmd)
        self.assertIn("sardinia_map", cmd)
        joined = " ".join(cmd)
        self.assertNotIn("personal_overlay.json", joined)
        self.assertNotIn("QuirePersonal", joined)

        wf_path = os.path.join(ROOT, ".github", "workflows", "build-macos.yml")
        self.assertTrue(os.path.isfile(wf_path))
        with open(wf_path, "r", encoding="utf-8") as f:
            wf_text = f.read()
        for token in ("macos-latest", "scripts/build_macos.py", "QuireStudio-macOS-arm64.zip"):
            self.assertIn(token, wf_text)




