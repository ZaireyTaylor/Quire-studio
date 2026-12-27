from tests._base import *


class TestFeaturePack(QuireWindowTestCase):
    def test_citations_tables_footnotes_and_export_templates(self):
        import feature_pack

        # Multi-style in-text & reference formatting
        self.assertEqual(formatting.format_intext_citation("APA 7th", "Smith, J.", "2024", "12"), "(Smith, 2024, p. 12)")
        self.assertEqual(formatting.format_intext_citation("MLA 9th", "Smith, J.; Jones, K.", "2024", "12"), "(Smith and Jones 12)")
        self.assertEqual(formatting.format_intext_citation("Chicago (Author-Date)", "Smith, J.", "2024", "12"), "(Smith 2024, 12)")
        self.assertEqual(formatting.format_intext_citation("IEEE", "Smith, J.", "2024", "12", ref_num=3), "[3, p. 12]")
        mla_ref = formatting.format_reference_entry("MLA 9th", "Journal Article", "Smith, Jane", "2024", "Title", "Journal X", "2", "1", "10-20")
        chi_ref = formatting.format_reference_entry("Chicago (Author-Date)", "Book", "Smith, Jane", "2024", "My Book", "Press")
        ieee_ref = formatting.format_reference_entry("IEEE", "Journal Article", "J. Smith", "2024", "Title", "IEEE Trans", "5", "2", "1-9", ref_num=2)
        self.assertIn("vol. 2, no. 1, 2024, pp. 10-20", mla_ref)
        self.assertIn("*My Book*.", chi_ref)
        self.assertTrue(ieee_ref.startswith("[2]"))

        # Footnotes & Markdown table builder
        ed = quire_main.QTextEdit()
        ed.setPlainText("Opening line.")
        cur = ed.textCursor()
        cur.movePosition(QTextCursor.End)
        ed.setTextCursor(cur)
        self.assertEqual(feature_pack.insert_next_footnote(ed), 1)
        self.assertIn("[^1]", ed.toPlainText())
        self.assertIn("[^1]: ", ed.toPlainText())

        tbl = feature_pack.build_markdown_table(["Name", "Role"], [["Mara", "Healer"]], align="center")
        self.assertIn("| Name | Role |", tbl)
        self.assertIn("| :---: | :---: |", tbl)
        self.assertIn("| Mara | Healer |", tbl)

        # EPUB cover & custom .docx reference-doc flags forwarded to Pandoc
        with tempfile.TemporaryDirectory() as td:
            cover = os.path.join(td, "cover.png")
            ref_doc = os.path.join(td, "tpl.docx")
            for fp in (cover, ref_doc):
                with open(fp, "wb") as f:
                    f.write(b"dummy")
            captured = []
            def _fake_run(cmd, **_kw):
                captured.append(cmd)
                class _R:
                    returncode = 0
                    stderr = ""
                return _R()
            with patch.object(exporter.subprocess, "run", side_effect=_fake_run):
                exporter.export_markdown_to_doc("# Hi", os.path.join(td, "out.epub"), epub_cover_path=cover)
                exporter.export_markdown_to_doc("# Hi", os.path.join(td, "out.docx"), reference_doc_path=ref_doc)
            self.assertIn("--epub-cover-image", captured[0])
            self.assertIn(cover, captured[0])
            self.assertIn("--reference-doc", captured[1])
            self.assertIn(ref_doc, captured[1])

            dlg = quire_main.ExportDialog(None, td, [], None)
            self.assertTrue(hasattr(dlg, "epub_cover_edit"))
            self.assertTrue(hasattr(dlg, "ref_doc_edit"))
            dlg.close()

    def test_trash_vault_health_link_map_completer_and_balance(self):
        import feature_pack
        import tracker as tr_mod

        with tempfile.TemporaryDirectory() as td:
            tr = tr_mod.ProjectTracker(td)
            p1 = os.path.join(td, "Home.md")
            p2 = os.path.join(td, "Lore.md")
            p3 = os.path.join(td, "Orphan.md")
            with open(p1, "w", encoding="utf-8") as f:
                f.write("# Home\nSee [[Lore]] and [[Missing Page]].\n" + "word " * 100)
            with open(p2, "w", encoding="utf-8") as f:
                f.write("# Lore\nBack to [[Home]].\n" + "word " * 10)
            with open(p3, "w", encoding="utf-8") as f:
                f.write("# Orphan\nIsolated note.\n" + "word " * 50)
            tr.set_status("Lore.md", "Done")
            tr.set_word_cap("Lore.md", 500)
            sc_dir = os.path.join(td, ".notes", "chapters")
            os.makedirs(sc_dir, exist_ok=True)
            with open(os.path.join(sc_dir, "Lore.md.md"), "w", encoding="utf-8") as f:
                f.write("Sidecar note")

            # Vault health
            report = feature_pack.analyze_vault_health(td)
            self.assertIn(("Home.md", "Missing Page"), report["broken"])
            self.assertEqual(report["orphans"], ["Orphan.md"])

            # Local link map dialog & chapter balance dialog
            bal = feature_pack.compute_chapter_balance(td, tr)
            self.assertEqual(len(bal["entries"]), 3)
            self.assertGreater(bal["mean"], 0)
            bal_dlg = feature_pack.ChapterBalanceDialog(None, td, tracker=tr)
            lm_dlg = feature_pack.LocalLinkMapDialog(None, td, "Home.md")
            bal_dlg.close()
            lm_dlg.close()

            # Trash move + restore preserves sidecar & metadata
            eid = feature_pack.move_to_project_trash(td, "Lore.md", tracker=tr)
            self.assertIsNotNone(eid)
            self.assertFalse(os.path.exists(p2))
            self.assertEqual(len(feature_pack.list_project_trash(td)), 1)
            restored = feature_pack.restore_from_project_trash(td, eid, tracker=tr)
            self.assertEqual(restored, "Lore.md")
            self.assertTrue(os.path.isfile(p2))
            self.assertTrue(os.path.isfile(os.path.join(sc_dir, "Lore.md.md")))
            self.assertEqual(tr.data["file_statuses"].get("Lore.md"), "Done")
            self.assertEqual(tr.data["word_caps"].get("Lore.md"), 500)

            # Inline [[Wiki-Link]] autocomplete query & completion
            self.assertEqual(feature_pack.extract_open_wikilink_query("See [[Lor"), (4, "Lor"))
            self.assertIsNone(feature_pack.extract_open_wikilink_query("See [[TODO: fix"))
            self.assertIsNone(feature_pack.extract_open_wikilink_query("See [[Lore]] "))
            ed = quire_main.QTextEdit()
            ed.setPlainText("See [[Lor")
            cur = ed.textCursor()
            cur.movePosition(QTextCursor.End)
            ed.setTextCursor(cur)
            popup = feature_pack.WikiLinkCompleterPopup()
            self.assertTrue(popup.show_for_editor(ed, ["Home", "Lore"], "Lor"))
            self.assertTrue(popup.complete_into(ed))
            self.assertEqual(ed.toPlainText(), "See [[Lore]]")
            popup.close()

    def test_encryption_tts_and_git_checkpoints(self):
        import feature_pack

        # Pure-stdlib authenticated encryption
        ct = feature_pack.encrypt_text("Secret journal entry — day 1.", "hunter2!")
        self.assertTrue(feature_pack.is_encrypted_text(ct))
        self.assertEqual(feature_pack.decrypt_text(ct, "hunter2!"), "Secret journal entry — day 1.")
        with self.assertRaises(ValueError):
            feature_pack.decrypt_text(ct, "wrong-pass")
        tampered = ct[:-4] + ("AAAA" if not ct.endswith("AAAA\n") else "BBBB")
        with self.assertRaises(ValueError):
            feature_pack.decrypt_text(tampered, "hunter2!")

        # Encrypted files are skipped in whole-book export and raise on single-chapter export
        with tempfile.TemporaryDirectory() as td_enc:
            with open(os.path.join(td_enc, "Open.md"), "w", encoding="utf-8") as f:
                f.write("# Open\nVisible prose.\n")
            with open(os.path.join(td_enc, "Locked.md"), "w", encoding="utf-8") as f:
                f.write(ct)
            book_md = exporter.compile_export_markdown(td_enc, scope="book")
            self.assertIn("Visible prose.", book_md)
            self.assertNotIn("QUIRE-ENC-V1:", book_md)
            with self.assertRaises(ValueError):
                exporter.compile_export_markdown(td_enc, scope="chapter", chapter_rel="Locked.md")

        # TTS text stripping & controller safety
        cleaned = feature_pack.prepare_tts_text("# Title\nHello **world** [[TODO: fix]] [[Lore]]!")
        self.assertNotIn("[[TODO", cleaned)
        self.assertIn("world", cleaned)
        self.assertIn("Lore", cleaned)
        ctrl = feature_pack.ReadAloudController(backend="")
        self.assertFalse(ctrl.speak("Hello"))
        ctrl.stop()

        # Local Git checkpoints (skip if git absent)
        if feature_pack.git_is_available():
            with tempfile.TemporaryDirectory() as td:
                self.assertFalse(feature_pack.git_is_repo(td))
                self.assertTrue(feature_pack.git_init_repo(td))
                self.assertTrue(feature_pack.git_is_repo(td))
                fp = os.path.join(td, "Ch 1.md")
                with open(fp, "w", encoding="utf-8") as f:
                    f.write("# Ch 1\nFirst draft.\n")
                self.assertTrue(feature_pack.git_create_checkpoint(td, "Initial draft"))
                with open(fp, "w", encoding="utf-8") as f:
                    f.write("# Ch 1\nRevised draft.\n")
                self.assertTrue(feature_pack.git_create_checkpoint(td, "Revision 1"))
                commits = feature_pack.git_list_commits(td)
                self.assertEqual(len(commits), 2)
                self.assertIn("Revised draft", feature_pack.git_commit_diff(td, commits[0]["rev"]))
                feature_pack.git_restore_file(td, commits[1]["rev"], "Ch 1.md")
                with open(fp, "r", encoding="utf-8") as f:
                    self.assertIn("First draft", f.read())

