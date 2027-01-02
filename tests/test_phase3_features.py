from tests._base import *
import dialogs
import feature_pack
import studio_tools


class TestPhase3Features(QuireWindowTestCase):
    def test_auto_daily_snapshots_encryption_and_pruning(self):
        with tempfile.TemporaryDirectory() as td:
            ch_rel = "ch1.md"
            ch_path = os.path.join(td, ch_rel)
            with open(ch_path, "w", encoding="utf-8") as f:
                f.write("Original morning draft.")

            win = quire_main.QuireWindow(td)
            try:
                win._open_chapter_rel(ch_rel)
                # First edit & save of the day captures pre-edit text
                win.editor.setPlainText("Second version after edit one.")
                self.assertTrue(win.save_current_chapter())
                snap_dir = os.path.join(td, ".snapshots", ch_rel)
                autos = sorted(fn for fn in os.listdir(snap_dir) if studio_tools.is_auto_snapshot_name(fn))
                self.assertEqual(len(autos), 1)
                with open(os.path.join(snap_dir, autos[0]), "r", encoding="utf-8") as f:
                    self.assertEqual(f.read(), "Original morning draft.")

                # Second edit & save same day does NOT create another auto snapshot
                win.editor.setPlainText("Third version later the same day.")
                self.assertTrue(win.save_current_chapter())
                autos_after = sorted(fn for fn in os.listdir(snap_dir) if studio_tools.is_auto_snapshot_name(fn))
                self.assertEqual(autos_after, autos)

                # Manual snapshot is never deleted when auto snapshots are pruned
                manual = studio_tools.create_chapter_snapshot(td, ch_rel, "Manual backup text", label="milestone")
                base_day = datetime.date(2026, 1, 1)
                for offset in range(18):
                    d = base_day + datetime.timedelta(days=offset)
                    studio_tools.maybe_create_daily_auto_snapshot(
                        td, ch_rel, f"Day {offset} text", max_auto=5, day=d,
                    )
                remaining_autos = sorted(fn for fn in os.listdir(snap_dir) if studio_tools.is_auto_snapshot_name(fn))
                self.assertEqual(len(remaining_autos), 5)
                self.assertTrue(os.path.isfile(manual))

                # Locked chapter daily auto snapshot stays encrypted on disk
                sec_rel = "secret.md"
                sec_path = os.path.join(td, sec_rel)
                with open(sec_path, "w", encoding="utf-8") as f:
                    f.write(feature_pack.encrypt_text("Secret original text.", "pw123"))
                win._session_passphrases[sec_rel] = "pw123"
                with patch.object(win, "_unlock_text", return_value="Secret original text."):
                    win._open_chapter_rel(sec_rel)
                win._session_passphrases[sec_rel] = "pw123"
                win.editor.setPlainText("Secret updated text.")
                self.assertTrue(win.save_current_chapter())
                sec_snap_dir = os.path.join(td, ".snapshots", sec_rel)
                sec_autos = [fn for fn in os.listdir(sec_snap_dir) if studio_tools.is_auto_snapshot_name(fn)]
                self.assertEqual(len(sec_autos), 1)
                with open(os.path.join(sec_snap_dir, sec_autos[0]), "r", encoding="utf-8") as f:
                    raw_snap = f.read()
                self.assertTrue(feature_pack.is_encrypted_text(raw_snap))
                self.assertEqual(feature_pack.decrypt_text(raw_snap, "pw123"), "Secret original text.")
            finally:
                win.close()

    def test_continuous_view_daily_auto_snapshot_locked_and_unlocked(self):
        with tempfile.TemporaryDirectory() as td:
            ch1 = os.path.join(td, "01_one.md")
            ch2 = os.path.join(td, "02_sec.md")
            with open(ch1, "w", encoding="utf-8") as f:
                f.write("Before continuous edit.")
            with open(ch2, "w", encoding="utf-8") as f:
                f.write(feature_pack.encrypt_text("Locked before continuous edit.", "s3cr3t"))

            win = quire_main.QuireWindow(td)
            try:
                win.toggle_continuous_mode(True)
                blk1 = win.continuous_widget._blocks_by_rel["01_one.md"]
                blk1.editor.setPlainText("After continuous edit.")
                self.assertTrue(blk1.save_if_dirty())
                snap_dir1 = os.path.join(td, ".snapshots", "01_one.md")
                autos1 = [fn for fn in os.listdir(snap_dir1) if studio_tools.is_auto_snapshot_name(fn)]
                self.assertEqual(len(autos1), 1)
                with open(os.path.join(snap_dir1, autos1[0]), "r", encoding="utf-8") as f:
                    self.assertEqual(f.read(), "Before continuous edit.")

                blk2 = win.continuous_widget._blocks_by_rel["02_sec.md"]
                self.assertTrue(blk2._unlock_with_passphrase("s3cr3t"))
                blk2.editor.setPlainText("Locked after continuous edit.")
                self.assertTrue(blk2.save_if_dirty())
                snap_dir2 = os.path.join(td, ".snapshots", "02_sec.md")
                autos2 = [fn for fn in os.listdir(snap_dir2) if studio_tools.is_auto_snapshot_name(fn)]
                self.assertEqual(len(autos2), 1)
                with open(os.path.join(snap_dir2, autos2[0]), "r", encoding="utf-8") as f:
                    raw2 = f.read()
                self.assertTrue(feature_pack.is_encrypted_text(raw2))
                self.assertEqual(feature_pack.decrypt_text(raw2, "s3cr3t"), "Locked before continuous edit.")
            finally:
                win.close()

    def test_finish_date_goal_pace_and_dialog(self):
        from PySide6.QtCore import QDate

        with tempfile.TemporaryDirectory() as td:
            tr = tracker.ProjectTracker(td)
            today = datetime.date(2027, 1, 2)
            target = (today + datetime.timedelta(days=14)).isoformat()
            tr.set_goals(500, 2000, 10000, writing_days=4, finish_date=target)
            self.assertEqual(tr.data["finish_date"], target)
            pace = tr.get_finish_date_pace(current_book_total=2000, today=today)
            self.assertEqual(pace["words_remaining"], 8000)
            self.assertEqual(pace["writing_days_left"], 8)
            self.assertEqual(pace["words_per_writing_day"], 1000)

            # Goal already reached
            done_pace = tr.get_finish_date_pace(current_book_total=10500, today=today)
            self.assertEqual(done_pace["words_remaining"], 0)
            self.assertEqual(done_pace["words_per_writing_day"], 0)

            # Past date
            past = (today - datetime.timedelta(days=3)).isoformat()
            tr.set_goals(500, 2000, 10000, writing_days=4, finish_date=past)
            past_pace = tr.get_finish_date_pace(current_book_total=9000, today=today)
            self.assertEqual(past_pace["writing_days_left"], 0)
            self.assertEqual(past_pace["words_per_writing_day"], 1000)

            # GoalsDialog keeps 5-tuple get_values() and returns finish date via get_finish_date()
            dlg = dialogs.GoalsDialog(
                None, daily_goal=500, weekly_goal=2000, book_goal=10000,
                writing_days=4, finish_date="", current_book_words=2000,
            )
            try:
                self.assertLessEqual(dlg.width(), 1280)
                self.assertLessEqual(dlg.height(), 720)
                self.assertFalse(dlg.finish_date_edit.isEnabled())
                self.assertEqual(dlg.get_finish_date(), "")
                dlg.finish_date_chk.setChecked(True)
                self.assertTrue(dlg.finish_date_edit.isEnabled())
                fut = QDate.currentDate().addDays(14)
                dlg.finish_date_edit.setDate(fut)
                self.assertEqual(dlg.get_finish_date(), fut.toString("yyyy-MM-dd"))
                self.assertIn("words/writing day", dlg.summary_lbl.text())
                self.assertEqual(len(dlg.get_values()), 5)
            finally:
                dlg.close()

    def test_split_and_merge_chapters_with_metadata_and_encryption(self):
        with tempfile.TemporaryDirectory() as td:
            ch1_rel = "01_Alpha.md"
            ch3_rel = "03_Gamma.md"
            with open(os.path.join(td, ch1_rel), "w", encoding="utf-8") as f:
                f.write("First half words here.\n\nSecond half words here.")
            with open(os.path.join(td, ch3_rel), "w", encoding="utf-8") as f:
                f.write("Third chapter text.")
            notes_dir = os.path.join(td, ".notes", "chapters")
            os.makedirs(notes_dir, exist_ok=True)
            with open(os.path.join(notes_dir, "01_Alpha.md.md"), "w", encoding="utf-8") as f:
                f.write("Alpha note.")

            win = quire_main.QuireWindow(td)
            try:
                win.tracker.data["chapter_order"] = [ch1_rel, ch3_rel]
                win.tracker.set_status(ch1_rel, "Done")
                win.tracker.data["file_totals"][ch1_rel] = 8
                win.tracker.data["file_totals"][ch3_rel] = 3
                win.tracker.save()
                win._open_chapter_rel(ch1_rel)
                today_before = win.tracker.data.get("daily", {}).get(datetime.date.today().isoformat(), {}).get("words", 0)

                # Split at paragraph break
                cur = win.editor.textCursor()
                cur.setPosition(len("First half words here."))
                win.editor.setTextCursor(cur)
                new_rel = win.split_current_chapter_at_cursor(new_title="02_Beta")
                self.assertEqual(new_rel, "02_Beta.md")
                self.assertEqual(win.tracker.data["chapter_order"], [ch1_rel, "02_Beta.md", ch3_rel])
                self.assertEqual(win.tracker.get_status("02_Beta.md"), "Done")
                with open(os.path.join(td, ch1_rel), "r", encoding="utf-8") as f:
                    self.assertEqual(f.read(), "First half words here.")
                with open(os.path.join(td, "02_Beta.md"), "r", encoding="utf-8") as f:
                    self.assertEqual(f.read(), "Second half words here.")
                with open(os.path.join(notes_dir, "02_Beta.md.md"), "r", encoding="utf-8") as f:
                    self.assertEqual(f.read(), "Alpha note.")
                # Snapshot taken before split
                snaps1 = os.listdir(os.path.join(td, ".snapshots", ch1_rel))
                self.assertTrue(any("before_split" in fn for fn in snaps1))
                # Today's word count is not inflated by splitting
                today_after = win.tracker.data.get("daily", {}).get(datetime.date.today().isoformat(), {}).get("words", 0)
                self.assertEqual(today_after, today_before)

                # Merge 01_Alpha.md with 02_Beta.md
                with open(os.path.join(notes_dir, "02_Beta.md.md"), "w", encoding="utf-8") as f:
                    f.write("Beta extra note.")
                self.assertTrue(win.merge_current_chapter_with_next(confirm=False))
                self.assertFalse(os.path.exists(os.path.join(td, "02_Beta.md")))
                self.assertEqual(win.tracker.data["chapter_order"], [ch1_rel, ch3_rel])
                with open(os.path.join(td, ch1_rel), "r", encoding="utf-8") as f:
                    merged = f.read()
                self.assertIn("First half words here.", merged)
                self.assertIn("Second half words here.", merged)
                with open(os.path.join(notes_dir, "01_Alpha.md.md"), "r", encoding="utf-8") as f:
                    merged_note = f.read()
                self.assertIn("Alpha note.", merged_note)
                self.assertIn("Beta extra note.", merged_note)
                self.assertTrue(any("before_merge" in fn for fn in os.listdir(os.path.join(td, ".snapshots", ch1_rel))))
                self.assertTrue(any("before_merge" in fn for fn in os.listdir(os.path.join(td, ".snapshots", "02_Beta.md"))))
                self.assertEqual(len(feature_pack.list_project_trash(td)), 1)

                # Locked chapter split & merge stay encrypted on disk
                lk_rel = "04_Locked.md"
                with open(os.path.join(td, lk_rel), "w", encoding="utf-8") as f:
                    f.write(feature_pack.encrypt_text("Secret part A.\n\nSecret part B.", "key99"))
                win._session_passphrases[lk_rel] = "key99"
                with patch.object(win, "_unlock_text", return_value="Secret part A.\n\nSecret part B."):
                    win._open_chapter_rel(lk_rel)
                win._session_passphrases[lk_rel] = "key99"
                cur2 = win.editor.textCursor()
                cur2.setPosition(len("Secret part A."))
                win.editor.setTextCursor(cur2)
                lk_part2 = win.split_current_chapter_at_cursor(new_title="05_Locked2")
                self.assertEqual(lk_part2, "05_Locked2.md")
                for p_rel in (lk_rel, lk_part2):
                    with open(os.path.join(td, p_rel), "r", encoding="utf-8") as f:
                        self.assertTrue(feature_pack.is_encrypted_text(f.read()), f"{p_rel} should remain encrypted")
                self.assertTrue(win.merge_current_chapter_with_next(confirm=False))
                with open(os.path.join(td, lk_rel), "r", encoding="utf-8") as f:
                    raw_merged_lk = f.read()
                self.assertTrue(feature_pack.is_encrypted_text(raw_merged_lk))
                self.assertIn("Secret part A.", feature_pack.decrypt_text(raw_merged_lk, "key99"))
                self.assertIn("Secret part B.", feature_pack.decrypt_text(raw_merged_lk, "key99"))
            finally:
                win.close()

    def test_standard_manuscript_word_export_preset_and_docx_xml(self):
        self.assertIn("Standard Manuscript (Word .docx)", exporter.DEFAULT_EXPORT_PRESETS)

        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "Ch1.md"), "w", encoding="utf-8") as f:
                f.write("First opening paragraph.\n\nSecond indented paragraph.\n\n---\n\nAfter scene break.\n")
            with open(os.path.join(td, "Ch2.md"), "w", encoding="utf-8") as f:
                f.write("Chapter two begins here.\n")

            exp = dialogs.ExportDialog(None, td, [], None, cfg_loader=lambda: {}, cfg_saver=lambda _d: None)
            try:
                idx = exp.preset_combo.findData("Standard Manuscript (Word .docx)")
                self.assertNotEqual(idx, -1)
                exp.preset_combo.setCurrentIndex(idx)
                self.assertEqual(exp.fmt_combo.currentData(), ".docx")
                self.assertTrue(exp.manuscript_chk.isChecked())
                self.assertFalse(exp.academic_chk.isChecked())
                self.assertLessEqual(exp.width(), 1280)
                self.assertLessEqual(exp.height(), 720)
            finally:
                exp.close()

            out_docx = os.path.join(td, "manuscript.docx")
            exporter.export_custom(
                td,
                out_docx,
                scope="book",
                manuscript_style=True,
                manuscript_meta={
                    "author": "Jane Writer",
                    "contact": "jane@example.com",
                    "short_title": "HARBOR MIST",
                },
            )
            self.assertTrue(os.path.isfile(out_docx))
            with zipfile.ZipFile(out_docx, "r") as z:
                styles_xml = z.read("word/styles.xml").decode("utf-8")
                doc_xml = z.read("word/document.xml").decode("utf-8")
                rels_xml = z.read("word/_rels/document.xml.rels").decode("utf-8")
                self.assertIn("Times New Roman", styles_xml)
                self.assertIn('w:val="24"', styles_xml)
                self.assertIn('w:line="480"', styles_xml)
                self.assertIn('w:firstLine="720"', styles_xml)
                self.assertIn('w:w="12240"', doc_xml)
                self.assertIn('w:h="15840"', doc_xml)
                self.assertIn('w:left="1440"', doc_xml)
                self.assertIn("titlePg", doc_xml)
                self.assertIn("About", doc_xml)
                self.assertIn("# # #", doc_xml)
                # Find the header XML generated by Pandoc from our reference doc
                hdr_names = [n for n in z.namelist() if n.startswith("word/header") and n.endswith(".xml")]
                self.assertTrue(hdr_names, f"No header XML found in exported docx; rels={rels_xml}")
                hdr_combined = "".join(z.read(n).decode("utf-8") for n in hdr_names)
                self.assertIn("WRITER / HARBOR MIST", hdr_combined)
                self.assertIn("PAGE", hdr_combined)
