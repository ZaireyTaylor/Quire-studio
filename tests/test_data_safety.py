"""Regression tests for bugs that could lose or expose writing."""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from unittest import mock

from tests._base import ROOT, QInputDialog, QMessageBox, QuireWindowTestCase, backup, edition, exporter, quire_main, studio_tools, tracker

import feature_pack
import updater
from feature_pack import decrypt_text, encrypt_text, is_encrypted_text
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage


class DataSafetyCase(QuireWindowTestCase):
    def setUp(self):
        super().setUp()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.wins = []

    def tearDown(self):
        for w in self.wins:
            w.close()
        super().tearDown()

    def project(self, name, files):
        d = os.path.join(self._tmp.name, name)
        for rel, text in files.items():
            self.write(d, rel, text)
        return d

    def write(self, d, rel, text):
        fp = os.path.join(d, rel)
        os.makedirs(os.path.dirname(fp), exist_ok=True)
        with open(fp, "w", encoding="utf-8") as f:
            f.write(text)
        st = os.stat(fp)
        os.utime(fp, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000))

    def read(self, *parts):
        with open(os.path.join(*parts), encoding="utf-8") as f:
            return f.read()

    def window(self, folder):
        w = quire_main.QuireWindow(folder)
        w.prompt_breadcrumb_on_close = False
        self.wins.append(w)
        return w

    def unlock(self, w, rel, pw="pw"):
        with mock.patch.object(QInputDialog, "getText", return_value=(pw, bool(pw))):
            w._open_chapter_rel(rel)

    def tree_item(self, w, rel):
        for i in range(w.tree.topLevelItemCount()):
            it = w.tree.topLevelItem(i)
            if it.data(0, Qt.UserRole) == rel:
                return it
        self.fail(f"{rel} not in tree")


class TestLockedFiles(DataSafetyCase):
    def test_close_rename_and_move_keep_file_locked(self):
        d = self.project("p", {"s.md": encrypt_text("secret", "pw"), "F/x.md": "x"})
        w = self.window(d)
        self.unlock(w, "s.md")
        with mock.patch.object(QInputDialog, "getText", return_value=("t", True)):
            w.rename_item_by_rel("s.md")
        w._move_file_to_folder("t.md", "F")
        self.assertEqual(w.current_rel_path, "F/t.md")
        w.editor.setPlainText("secret two")
        w.save_current_chapter()
        with mock.patch.object(QInputDialog, "getText", return_value=("G", True)):
            w.rename_folder_by_name("F")
        w._open_chapter_rel("G/t.md")
        w.editor.setPlainText("secret three")
        w.close()
        raw = self.read(d, "G/t.md")
        self.assertTrue(is_encrypted_text(raw))
        self.assertEqual(decrypt_text(raw, "pw"), "secret three")

    def test_cancelled_unlock_keeps_previous_chapter(self):
        blob = encrypt_text("secret", "pw")
        d = self.project("p", {"a.md": "aaa", "s.md": blob})
        w = self.window(d)
        w._open_chapter_rel("a.md")
        self.unlock(w, "s.md", pw="")
        self.assertEqual(w.current_rel_path, "a.md")
        w.editor.setPlainText("aaa edited")
        w.save_current_chapter()
        self.assertEqual(self.read(d, "s.md"), blob)
        self.assertEqual(self.read(d, "a.md"), "aaa edited")

    def test_clicking_locked_file_asks_for_passphrase(self):
        d = self.project("p", {"a.md": "aaa", "s.md": encrypt_text("secret", "pw")})
        w = self.window(d)
        with mock.patch.object(QInputDialog, "getText", return_value=("pw", True)):
            w.on_tree_clicked(self.tree_item(w, "s.md"), 0)
        self.assertEqual(w.editor.toPlainText(), "secret")

    def test_passphrases_are_per_project(self):
        d1 = self.project("one", {"s.md": encrypt_text("secret", "pw")})
        d2 = self.project("two", {"s.md": "plain"})
        w = self.window(d1)
        self.unlock(w, "s.md")
        w.open_project(d2)
        w._open_chapter_rel("s.md")
        w.editor.setPlainText("still plain")
        w.save_current_chapter()
        self.assertEqual(self.read(d2, "s.md"), "still plain")

    def test_snapshots_and_restore_stay_encrypted(self):
        d = self.project("p", {"s.md": encrypt_text("old words", "pw")})
        w = self.window(d)
        self.unlock(w, "s.md")

        def _use(dlg):
            studio_tools.create_chapter_snapshot(dlg.root_folder, dlg.chapter_rel, "older", passphrase=dlg._passphrase)
            snap_dir = os.path.join(d, ".snapshots")
            blobs = [self.read(dp, fn) for dp, _, fns in os.walk(snap_dir) for fn in fns]
            self.assertTrue(blobs and all(is_encrypted_text(b) for b in blobs))
            dlg.on_restore_callback("older")
        with mock.patch.object(studio_tools.SnapshotDialog, "exec", _use):
            w.open_snapshots_for_rel("s.md")
        self.assertEqual(w.editor.toPlainText(), "older")
        self.assertEqual(decrypt_text(self.read(d, "s.md"), "pw"), "older")

    def test_find_replace_skips_locked_files(self):
        blob = encrypt_text("secret", "pw")
        d = self.project("p", {"s.md": blob, "a.md": "QUIRE cat"})
        dlg = studio_tools.FindReplaceDialog(None, d, lambda: None)
        dlg.find_edit.setText("QUIRE")
        dlg.repl_edit.setText("X")
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            dlg.run_replace()
        self.assertEqual(self.read(d, "s.md"), blob)
        self.assertEqual(self.read(d, "a.md"), "X cat")
        dlg.close()

    def test_locked_words_are_not_credited_to_today(self):
        d = self.project("p", {"s.md": encrypt_text("word " * 300, "pw")})
        w = self.window(d)
        self.unlock(w, "s.md")
        w.save_current_chapter()
        self.assertEqual(w.tracker.get_summary_stats()["today_words"], 0)


class TestSaving(DataSafetyCase):
    def test_tree_click_then_edit_saves(self):
        d = self.project("p", {"a.md": "aaa", "b.md": "bbb"})
        w = self.window(d)
        for rel in ("a.md", "b.md"):
            w.on_tree_clicked(self.tree_item(w, rel), 0)
            w.editor.setPlainText(rel + " edit")
            self.assertTrue(w.save_current_chapter())
        self.assertEqual(self.read(d, "a.md"), "a.md edit")
        self.assertEqual(self.read(d, "b.md"), "b.md edit")

    def test_outside_change_keeps_both_versions(self):
        d = self.project("p", {"a.md": "aaa", "b.md": "bbb"})
        w = self.window(d)
        w._open_chapter_rel("a.md")
        w.editor.setPlainText("mine")
        self.write(d, "a.md", "theirs")
        self.assertFalse(w.save_current_chapter())
        self.assertEqual(self.read(d, "a.md"), "theirs")
        w._open_chapter_rel("b.md")
        copies = [fn for fn in os.listdir(d) if "unsaved edits" in fn]
        self.assertEqual(len(copies), 1)
        self.assertEqual(self.read(d, copies[0]), "mine")
        self.assertTrue(w.tracker.is_ignored(copies[0]))

    def test_find_replace_refreshes_open_chapter(self):
        d = self.project("p", {"a.md": "the cat"})
        w = self.window(d)
        w._open_chapter_rel("a.md")

        def _use(dlg):
            dlg.find_edit.setText("cat")
            dlg.repl_edit.setText("dog")
            dlg.run_replace()
        with mock.patch.object(studio_tools.FindReplaceDialog, "exec", _use), \
                mock.patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            w.open_find_replace()
        self.assertEqual(w.editor.toPlainText(), "the dog")

    def test_viewing_does_not_rewrite_other_encodings(self):
        d = self.project("p", {"b.md": "b"})
        raw = b"caf\xe9 na\xefve"
        with open(os.path.join(d, "a.md"), "wb") as f:
            f.write(raw)
        w = self.window(d)
        w._open_chapter_rel("a.md")
        self.assertEqual(w.editor.toPlainText(), "caf\u00e9 na\u00efve")
        w._open_chapter_rel("b.md")
        with open(os.path.join(d, "a.md"), "rb") as f:
            self.assertEqual(f.read(), raw)

    def test_continuous_view_follows_project_and_keeps_outside_version(self):
        d1 = self.project("one", {"a.md": "aaa"})
        d2 = self.project("two", {"z.md": "zzz"})
        w = self.window(d1)
        w.toggle_continuous_mode(True)
        blk = w.continuous_widget._blocks_by_rel["a.md"]
        blk.editor.setPlainText("mine")
        self.write(d1, "a.md", "theirs")
        w.continuous_widget.save_all()
        self.assertEqual(self.read(d1, "a.md"), "mine")
        snaps = [self.read(dp, fn) for dp, _, fns in os.walk(os.path.join(d1, ".snapshots")) for fn in fns]
        self.assertIn("theirs", snaps)
        w.open_project(d2)
        self.assertFalse(w._continuous_mode)
        w._open_chapter_rel("z.md")
        w.editor.setPlainText("zzz edited")
        w.save_current_chapter()
        self.assertEqual(self.read(d2, "z.md"), "zzz edited")

    def test_failed_save_keeps_window_open(self):
        d = self.project("p", {"a.md": "aaa"})
        w = self.window(d)
        w._open_chapter_rel("a.md")
        w.editor.setPlainText("precious")
        with mock.patch.object(quire_main, "atomic_write_text", side_effect=OSError("disk full")), \
                mock.patch.object(QMessageBox, "warning") as warn:
            self.assertFalse(w.close())
            warn.assert_called_once()
        self.assertEqual(w.editor.toPlainText(), "precious")

    def test_next_step_prompt_on_close(self):
        d = self.project("p", {"a.md": "aaa"})
        w = self.window(d)
        w._open_chapter_rel("a.md")
        w.prompt_breadcrumb_on_close = True
        w.show()
        with mock.patch.object(w, "_prompt_breadcrumb_for_rel") as prompt:
            w.close()
            prompt.assert_called_once()


class TestFiles(DataSafetyCase):
    def test_corrupt_json_is_kept(self):
        d = self.project("p", {"a.md": "aaa", ".project_wordlog.json": '{"daily": {"2026-01-01"'})
        tracker.ProjectTracker(d).save()
        kept = [fn for fn in os.listdir(d) if ".corrupt-" in fn]
        self.assertEqual(len(kept), 1)
        self.assertEqual(self.read(d, kept[0]), '{"daily": {"2026-01-01"')
        with open(quire_main.CFG_PATH, "w", encoding="utf-8") as f:
            f.write("{broken")
        self.assertEqual(quire_main.load_cfg(), {})
        self.assertTrue(any(".corrupt-" in fn for fn in os.listdir(os.path.dirname(quire_main.CFG_PATH))))

    @unittest.skipIf(sys.platform.startswith("win"), "symlinks need privileges on Windows")
    def test_symlinks(self):
        d = self.project("p", {"a.md": "aaa", "elsewhere.txt": "old"})
        os.symlink(os.path.join(d, "missing.md"), os.path.join(d, "broken.md"))
        os.symlink(os.path.join(d, "elsewhere.txt"), os.path.join(d, "link.md"))
        os.chmod(os.path.join(d, "elsewhere.txt"), 0o640)
        w = self.window(d)
        w._open_chapter_rel("link.md")
        w.editor.setPlainText("new")
        w.save_current_chapter()
        self.assertTrue(os.path.islink(os.path.join(d, "link.md")))
        self.assertEqual(self.read(d, "elsewhere.txt"), "new")
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(d, "elsewhere.txt")).st_mode), 0o640)

    def test_folder_stays_when_trash_is_unavailable(self):
        d = self.project("p", {"F/a.md": "aaa"})
        w = self.window(d)
        with mock.patch("project_tree.QFile.moveToTrash", return_value=False), \
                mock.patch.object(QMessageBox, "question", return_value=QMessageBox.Yes), \
                mock.patch.object(QMessageBox, "warning"), \
                mock.patch.object(QInputDialog, "getText", return_value=("F", True)):
            w.delete_folder_by_name("F")
        self.assertEqual(self.read(d, "F/a.md"), "aaa")

    def test_trash_restores_notes_for_underscore_names(self):
        d = self.project("p", {"_intro.md": "aaa", ".notes/chapters/_intro.md.md": "my note"})
        tr = tracker.ProjectTracker(d)
        tr.set_synopsis("_intro.md", "It begins")
        entry = feature_pack.move_to_project_trash(d, "_intro.md", tracker=tr)
        self.assertFalse(os.path.exists(os.path.join(d, ".notes/chapters/_intro.md.md")))
        self.assertEqual(tr.get_synopsis("_intro.md"), "")
        feature_pack.restore_from_project_trash(d, entry, tracker=tr)
        self.assertEqual(self.read(d, ".notes/chapters/_intro.md.md"), "my note")
        self.assertEqual(tr.get_synopsis("_intro.md"), "It begins")


class TestBackup(DataSafetyCase):
    def test_three_way_wordlog_merge(self):
        base = {"ignored_files": ["x.md"], "due_dates": {"x.md": "2026-01-01"}, "word_caps": {"a.md": 10}, "chapter_order": ["x.md"]}
        remote = dict(base, word_caps={"a.md": 20}, lecture_notes=["new.md"])
        local = {"ignored_files": [], "due_dates": {}, "word_caps": {"a.md": 10}, "chapter_order": []}
        merged = backup.merge_wordlog_dicts(local, remote, base)
        self.assertEqual(merged["ignored_files"], [])
        self.assertEqual(merged["due_dates"], {})
        self.assertEqual(merged["chapter_order"], [])
        self.assertEqual(merged["word_caps"], {"a.md": 20})
        self.assertEqual(merged["lecture_notes"], ["new.md"])

    def _fake_rclone(self, remote, delay=0.0):
        bindir = os.path.join(self._tmp.name, "bin")
        os.makedirs(bindir, exist_ok=True)
        fp = os.path.join(bindir, "rclone")
        with open(fp, "w", encoding="utf-8") as f:
            f.write(
                f"#!{sys.executable}\nimport os, shutil, sys, time\nR = {remote!r}\n"
                "def p(a): return os.path.join(R, a[5:]) if a.startswith('fake:') else a\n"
                "c = sys.argv[1]\n"
                "if c == 'lsjson': print('[]')\n"
                f"elif c == 'copy': time.sleep({delay})\n"
                "elif c == 'copyto':\n"
                "    s, d = p(sys.argv[2]), p(sys.argv[3])\n"
                "    if not os.path.exists(s): sys.exit('object not found')\n"
                "    os.makedirs(os.path.dirname(d), exist_ok=True); shutil.copy(s, d)\n"
            )
        os.chmod(fp, 0o755)
        return mock.patch.dict(os.environ, {"PATH": bindir + os.pathsep + os.environ["PATH"]})

    @unittest.skipIf(sys.platform.startswith("win"), "uses a script as rclone")
    def test_backup_keeps_words_counted_meanwhile_and_honours_removals(self):
        remote = os.path.join(self._tmp.name, "remote")
        d = self.project("p", {"a.md": "aaa"})
        tr = tracker.ProjectTracker(d)
        tr.toggle_ignore("a.md")
        with self._fake_rclone(remote):
            for words in (5, 9):
                wk = backup.CloudBackupWorker(d, "fake:Proj", wordlog=tr.data)
                wk.run()
                tr.data["daily"]["2026-01-01"] = {"words": words, "seconds": 1.0}
                tr.data = wk.merge_into(tr.data)
                wk.remember_sync()
                self.assertEqual(tr.data["daily"]["2026-01-01"]["words"], words)
                if words == 5:
                    tr.toggle_ignore("a.md")
        self.assertEqual(tr.data["ignored_files"], [])
        with open(os.path.join(remote, "Proj", ".project_wordlog.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["ignored_files"], [])

    @unittest.skipIf(sys.platform.startswith("win"), "uses a script as rclone")
    def test_running_backup_can_be_stopped(self):
        d = self.project("p", {"a.md": "aaa"})
        with self._fake_rclone(os.path.join(self._tmp.name, "remote"), delay=30):
            wk = backup.CloudBackupWorker(d, "fake:Proj")
            wk.start()
            time.sleep(0.6)
            t0 = time.monotonic()
            self.assertFalse(wk.finish_or_cancel(0))
            self.assertTrue(wk.isFinished())
            self.assertLess(time.monotonic() - t0, 5)

    @unittest.skipUnless(shutil.which("rclone"), "rclone not installed")
    def test_backup_includes_images(self):
        d = self.project("p", {"a.md": "a", "images/p.png": "x", "maps/m.JPG": "x", "notes.txt": "x", ".snapshots/s.md": "x", ".notes/n.md": "x"})
        out = subprocess.run(["rclone", "lsf", "-R", "--files-only", d, *backup.RCLONE_FILTER_ARGS], capture_output=True, text=True, check=True).stdout
        self.assertEqual(sorted(out.split()), [".notes/n.md", "a.md", "images/p.png", "maps/m.JPG"])


class TestExportsAndPackaging(DataSafetyCase):
    def test_images_and_page_breaks_reach_documents(self):
        d = self.project("p", {"arc/a.md": "Hi\n\n![pic](../images/p x.png)\n\nend", "b.md": "two"})
        os.makedirs(os.path.join(d, "images"))
        img = QImage(20, 20, QImage.Format_RGB32)
        img.fill(0xFF0000)
        img.save(os.path.join(d, "images", "p x.png"))
        for ext, part, brk in (("docx", "word/document.xml", 'w:type="page"'), ("odt", "content.xml", 'fo:break-before="page"'), ("epub", None, None)):
            out = os.path.join(d, f"out.{ext}")
            exporter.export_custom(d, out)
            with zipfile.ZipFile(out) as z:
                self.assertTrue(any(n.lower().endswith(".png") for n in z.namelist()), ext)
                if part:
                    self.assertIn(brk, z.read(part).decode("utf-8"), ext)
        out = os.path.join(d, "sub.md")
        exporter.export_custom(d, out)
        self.assertIn("![pic](<images/p x.png>)", self.read(out))

    def test_tracker_runs_beside_only_its_helpers(self):
        d = os.path.join(self._tmp.name, "app")
        os.makedirs(d)
        for name in ("tracker.py", "edition.py", "formatting.py", "focus_state.py"):
            shutil.copy(os.path.join(ROOT, name), d)
        code = "import sys; sys.modules['PySide6'] = None; sys.argv = ['tracker.py', '--main']; import runpy; runpy.run_path('tracker.py', run_name='__main__')"
        res = subprocess.run([sys.executable, "-B", "-c", code], cwd=d, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("ok", json.loads(res.stdout))

    def test_update_checksum(self):
        fp = os.path.join(self._tmp.name, "u.tar.gz")
        with open(fp, "wb") as f:
            f.write(b"abc")
        good = "sha256:ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        self.assertTrue(updater.verify_sha256(fp, good))
        self.assertFalse(updater.verify_sha256(fp, ""))
        with self.assertRaises(ValueError):
            updater.verify_sha256(fp, "sha256:" + "0" * 64)


if __name__ == "__main__":
    unittest.main()
