from tests._base import *
from tests._base import _APP


class TestUITools(QuireWindowTestCase):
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
            "https://github.com/ZaireyTaylor/Scriptorium.git",
            "Crash on save",
            md_with,
            labels=("bug",),
        )
        parsed = urlparse(url)
        self.assertEqual(parsed.netloc, "github.com")
        self.assertEqual(parsed.path, "/ZaireyTaylor/Scriptorium/issues/new")
        qs = parse_qs(parsed.query)
        self.assertEqual(qs["labels"], ["bug"])
        self.assertEqual(qs["title"], ["Crash on save"])
        self.assertIn("Scroll glitch", qs["body"][0])

        long_url = bug_reporter.build_github_issue_url(
            "https://github.com/ZaireyTaylor/Scriptorium.git",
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
            env.pop("XDG_CONFIG_HOME", None)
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

    def test_whats_changed_help_dialog(self):
        import updater

        # Synthetic changelog verifies empty [Unreleased] stripping & personal-item filtering
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "CHANGELOG.md"), "w", encoding="utf-8") as f:
                f.write(
                    "# Quire Changelog\n\n"
                    "> Tracks all major and minor changes.\n\n"
                    "## [Unreleased]\n\n### Major Changes\n\n### Minor Changes\n\n"
                    "## [2.1.0] — 2026-12-28\n\n### Major Changes\n"
                    "- **Public Feature:** Works everywhere.\n\n"
                    "### Minor Changes\n"
                    "- **Spotify mini-player fix:** Personal only.\n"
                    "  - Continued detail.\n"
                    "- **Massey cover tweak:** Personal only.\n"
                )
            pub_md = updater.load_changelog_markdown(is_public=True, base_dir=td)
            self.assertIn("2.1.0", pub_md)
            self.assertIn("Public Feature", pub_md)
            self.assertNotIn("[Unreleased]", pub_md)
            for kw in ("spotify", "massey", "sardinia", "Continued detail", "### Minor Changes"):
                self.assertNotIn(kw.lower(), pub_md.lower())

        # Real CHANGELOG.md under public filter
        real_pub = updater.load_changelog_markdown(is_public=True)
        self.assertIn("2.1.0", real_pub)
        for kw in ("spotify", "massey", "sardinia"):
            self.assertNotIn(kw, real_pub.lower())

        with tempfile.TemporaryDirectory() as td:
            win = quire_main.QuireWindow(td)
            self.assertTrue(hasattr(win, "act_whats_changed"))
            help_titles = [title for title, _md in win._build_help_pages()]
            self.assertIn("What's Changed", help_titles)
            dlg = updater.WhatsChangedDialog(win, "2.1.0")
            self.assertIn("2.1.0", dlg.notes_view.toHtml())
            dlg.close()
            win.close()

    def test_balance_and_link_map_window_openers(self):
        from unittest.mock import patch
        import feature_pack

        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "Ch1.md"), "w", encoding="utf-8") as f:
                f.write("# Chapter 1\nHello [[Ch2]].\n")
            with open(os.path.join(td, "Ch2.md"), "w", encoding="utf-8") as f:
                f.write("# Chapter 2\nWorld.\n")

            win = quire_main.QuireWindow(td)
            win.open_project(td)
            win._open_chapter_rel("Ch1.md")

            with patch.object(feature_pack.ChapterBalanceDialog, "exec", return_value=0) as mock_bal:
                win.open_chapter_balance_dialog()
                self.assertEqual(mock_bal.call_count, 1)

            with patch.object(feature_pack.LocalLinkMapDialog, "exec", return_value=0) as mock_map:
                win.open_local_link_map_dialog()
                self.assertEqual(mock_map.call_count, 1)
            win.close()

    def test_preferences_cloud_backup_controls_and_effective_target(self):
        from dialogs import PreferencesDialog

        with tempfile.TemporaryDirectory() as td:
            proj_dir = os.path.join(td, "UniWork")
            os.makedirs(proj_dir)
            with open(os.path.join(proj_dir, "Essay.md"), "w", encoding="utf-8") as f:
                f.write("# Essay\nDraft.\n")

            win = quire_main.QuireWindow(proj_dir)
            win.open_project(proj_dir)
            win.backup_remote = "gdrive:Quire/Backup"
            win.backup_per_project_subfolder = True
            self.assertEqual(win._effective_backup_remote(), "gdrive:Quire/Backup/UniWork")

            dlg = PreferencesDialog(win)
            self.assertEqual(dlg.reconnect_btn.text(), "Reconnect Account")
            self.assertTrue(dlg.bkp_sub_chk.isChecked())
            self.assertIn("gdrive:Quire/Backup/UniWork", dlg.bkp_preview_lbl.text())

            # Unchecking subfolder switches preview to flat base path
            dlg.bkp_sub_chk.setChecked(False)
            self.assertIn("Effective destination: gdrive:Quire/Backup", dlg.bkp_preview_lbl.text())
            self.assertNotIn("/UniWork", dlg.bkp_preview_lbl.text())

            # Per-project override wins over base path + checkbox
            dlg.proj_remote_ed.setText("gdrive:Uni/2026")
            self.assertEqual(dlg.bkp_preview_lbl.text(), "Effective destination: gdrive:Uni/2026")
            vals = dlg.get_values()
            self.assertFalse(vals["backup_per_project_subfolder"])
            self.assertEqual(vals["project_backup_remote"], "gdrive:Uni/2026")
            dlg.close()

            # Override persists through effective target lookup
            win.project_backup_remotes[os.path.abspath(proj_dir)] = "gdrive:Uni/2026"
            self.assertEqual(win._effective_backup_remote(), "gdrive:Uni/2026")
            win.close()

    def test_external_change_guard_and_ux_bundle(self):
        from PySide6.QtCore import QUrl

        with tempfile.TemporaryDirectory() as td:
            ch1 = os.path.join(td, "Ch1.md")
            ch2 = os.path.join(td, "Ch2.md")
            with open(ch1, "w", encoding="utf-8") as f:
                f.write("# One\nAlpha needle.\n\n[^1]: Footnote explanation.\n")
            with open(ch2, "w", encoding="utf-8") as f:
                f.write("# Two\nBeta needle.\n")

            win = quire_main.QuireWindow(td)
            win.open_project(td)
            win._open_chapter_rel("Ch1.md")

            # 1. External change while dirty triggers conflict banner instead of overwriting
            win.editor.insertPlainText("\nLocal edit")
            win.is_dirty = True
            with open(ch1, "w", encoding="utf-8") as f:
                f.write("# One\nExternal edit from sync.\n")
            # Bump mtime forward explicitly for fast filesystems
            cur_st = os.stat(ch1)
            os.utime(ch1, ns=(cur_st.st_atime_ns, cur_st.st_mtime_ns + 5_000_000_000))
            win.save_current_chapter(show_toast_msg=False, force=False)
            self.assertFalse(win.ext_change_bar.isHidden())
            with open(ch1, "r", encoding="utf-8") as f:
                self.assertIn("External edit from sync.", f.read())

            # Reload from disk brings external content and clears conflict banner
            win._reload_external_file_change()
            self.assertTrue(win.ext_change_bar.isHidden())
            self.assertIn("External edit from sync.", win.editor.toPlainText())

            # 2. Reading width control & zoom toast
            win.set_editor_max_width(920)
            self.assertEqual(win.editor_max_width, 920)
            self.assertEqual(win.editor.maximumWidth(), 920)
            win.zoom_editor(1)
            self.assertIn("Zoom:", win.toast_lbl.text())
            win.reset_editor_zoom()
            self.assertIn("100%", win.toast_lbl.text())

            # 3. Footnote hover preview in status bar
            with open(ch1, "w", encoding="utf-8") as f:
                f.write("# One\nAlpha needle.[^1]\n\n[^1]: Footnote explanation.\n")
            win._reload_external_file_change()
            win._on_preview_link_hovered(QUrl("#fn-1"))
            self.assertIn("Footnote explanation.", win.statusBar().currentMessage())

            # 4. Continuous View Ctrl+F searches across sections
            win.toggle_continuous_mode(True)
            _APP.processEvents()
            win.open_find_bar()
            win.continuous_widget.find_edit.setText("needle")
            _APP.processEvents()
            self.assertEqual(win.continuous_widget.find_cnt.text(), "1 / 2")
            self.assertTrue(win.continuous_widget.find_step(forward=True))
            self.assertEqual(win.continuous_widget.find_cnt.text(), "2 / 2")
            win.continuous_widget.close_find()
            win.toggle_continuous_mode(False)

            # 5. Corkboard stage filter & card reordering
            win.toggle_corkboard_mode(True)
            _APP.processEvents()
            self.assertEqual(len(win.corkboard_widget._cards), 2)
            first_before = win.corkboard_widget._cards[0]["rel_path"]
            self.assertTrue(win.corkboard_widget.move_card(first_before, 1))
            self.assertEqual(win.corkboard_widget._cards[1]["rel_path"], first_before)
            win.toggle_corkboard_mode(False)

            # 6. First-run mode tip recorded once
            win.seen_mode_tips.discard("journal")
            win._maybe_show_mode_tip("journal")
            self.assertIn("journal", win.seen_mode_tips)
            win.close()

    def test_cross_platform_updater_assets_and_dialog(self):
        from unittest import mock
        from PySide6.QtCore import QUrl
        import updater

        self.assertEqual(updater.detect_os_tag("linux"), "Linux")
        self.assertEqual(updater.detect_os_tag("win32"), "Windows")
        self.assertEqual(updater.detect_os_tag("darwin"), "macOS")

        self.assertEqual(updater.detect_platform_arch("AMD64", "win32"), "x86_64")
        self.assertEqual(updater.detect_platform_arch("arm64", "darwin"), "arm64")
        self.assertEqual(updater.detect_platform_arch("arm64", "linux"), "aarch64")

        with mock.patch("updater.platform.machine", return_value="AMD64"):
            self.assertTrue(
                updater.expected_asset_name(platform_name="win32").endswith("-Windows-x86_64.zip")
            )
        with mock.patch("updater.platform.machine", return_value="arm64"):
            self.assertTrue(
                updater.expected_asset_name(platform_name="darwin").endswith("-macOS-arm64.zip")
            )
        with mock.patch("updater.platform.machine", return_value="x86_64"):
            self.assertTrue(
                updater.expected_asset_name(platform_name="linux").endswith("-Linux-x86_64.tar.gz")
            )

        ok_win, msg_win = updater.can_self_update("win32")
        self.assertFalse(ok_win)
        self.assertIn("Windows", msg_win)

        ok_mac, msg_mac = updater.can_self_update("darwin")
        self.assertFalse(ok_mac)
        self.assertIn("macOS", msg_mac)

        dl_url = "https://github.com/ZaireyTaylor/Quire-studio/releases/download/v2.3.0/QuireStudio-Windows-x86_64.zip"
        from PySide6.QtWidgets import QWidget
        parent = QWidget()
        dlg = None
        try:
            dlg = updater.UpdateDialog(
                parent,
                "2.2.0",
                {
                    "version": "2.3.0",
                    "body": "Windows build ready.",
                    "asset_name": "QuireStudio-Windows-x86_64.zip",
                    "download_url": dl_url,
                    "html_url": "https://github.com/ZaireyTaylor/Quire-studio/releases/tag/v2.3.0",
                },
                platform_name="win32",
            )
            self.assertEqual(dlg.btn_install.text(), "Download Windows Update")
            self.assertTrue(dlg.btn_install.isEnabled())
            self.assertIn("Windows", dlg.status_lbl.text())

            with (
                mock.patch("updater.QDesktopServices.openUrl") as open_mock,
                mock.patch("updater.UpdateDownloadWorker") as worker_mock,
            ):
                dlg._start_download()
                open_mock.assert_called_once_with(QUrl(dl_url))
                worker_mock.assert_not_called()
        finally:
            if dlg is not None:
                dlg.close()
            parent.close()
