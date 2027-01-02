import datetime
import os
import shutil

from PySide6.QtCore import QFile, QTimer, Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView, QInputDialog, QMenu, QMessageBox,
    QTreeWidget, QTreeWidgetItem,
)

from edition import atomic_write_text, read_text_file
from modes import get_mode_cfg
from themes import THEMES
from tracker import count_words

ENCRYPTED_PREFIX = "QUIRE-ENC-V1:"

FOLDER_ROLE = Qt.UserRole + 1


def safe_subpath(root_dir, base_dir, raw_rel):
    """Resolve raw_rel under base_dir and ensure it stays strictly inside root_dir."""
    cleaned = str(raw_rel or "").strip().replace("\\", "/").lstrip("/")
    if not cleaned:
        raise ValueError("Path cannot be empty.")
    parts = [p for p in cleaned.split("/") if p]
    if not parts or any(p == ".." for p in parts):
        raise ValueError("Path must stay inside the project folder.")
    root_real = os.path.realpath(root_dir)
    base_real = os.path.realpath(base_dir)
    target_real = os.path.realpath(os.path.normpath(os.path.join(base_real, *parts)))
    try:
        in_root = os.path.commonpath([root_real, target_real]) == root_real
    except ValueError:
        in_root = False
    if not in_root or target_real == root_real:
        raise ValueError("Path must stay inside the project folder.")
    return target_real

class ProjectTreeWidget(QTreeWidget):
    """QTreeWidget supporting chapter drag-and-drop reordering and moving between Arc/Course folders."""

    def __init__(self, window, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._win = window
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.InternalMove)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            local_files = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile() and os.path.isfile(u.toLocalFile())]
            if local_files:
                event.acceptProposedAction()
                return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            local_files = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile() and os.path.isfile(u.toLocalFile())]
            if local_files:
                event.acceptProposedAction()
                return
        super().dragMoveEvent(event)

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            local_files = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile() and os.path.isfile(u.toLocalFile())]
            if local_files:
                target = self.itemAt(event.position().toPoint())
                dest_folder_item = None
                if target is not None:
                    dest_folder_item = target if not target.data(0, Qt.UserRole) else target.parent()
                dest_dir = (dest_folder_item.data(0, FOLDER_ROLE) or dest_folder_item.text(0)) if dest_folder_item is not None else "."
                event.acceptProposedAction()
                self._win._handle_external_tree_drop(local_files, dest_dir)
                return
        dragged = self.currentItem()
        if not dragged:
            event.ignore()
            return
        rel_p = dragged.data(0, Qt.UserRole)
        folder_rel = dragged.data(0, FOLDER_ROLE) if not rel_p else None
        if not rel_p and not folder_rel:
            event.ignore()
            return
        target = self.itemAt(event.position().toPoint())
        pos_ind = self.dropIndicatorPosition()
        dest_folder_item = None
        if target is not None:
            if not target.data(0, Qt.UserRole):
                # Hovering directly on a folder item
                dest_folder_item = target
            elif pos_ind != QAbstractItemView.OnItem:
                dest_folder_item = target.parent()
            else:
                dest_folder_item = target.parent()
        dest_dir = (dest_folder_item.data(0, FOLDER_ROLE) or dest_folder_item.text(0)) if dest_folder_item is not None else "."
        if folder_rel:
            norm_f = folder_rel.replace("\\", "/").strip("/")
            norm_d = dest_dir.replace("\\", "/").strip("/")
            if norm_d == norm_f or norm_d.startswith(norm_f + "/"):
                event.ignore()
                return
            event.acceptProposedAction()
            QTimer.singleShot(0, lambda f=folder_rel, d=dest_dir: self._win._move_folder_to_parent(f, d))
            return
        super().dropEvent(event)
        QTimer.singleShot(0, lambda r=rel_p, d=dest_dir: self._win._handle_tree_drop(r, d))



class ProjectTreeMixin:
    """Project chapter tree and nested Worldbuilding vault tree operations."""

    def _list_all_project_folders(self):
        if not self.tracker or not os.path.isdir(self.tracker.root_folder):
            return ["."]
        root = self.tracker.root_folder
        dirs = []
        for dp, dns, _fns in os.walk(root):
            dns[:] = sorted([d for d in dns if not d.startswith(".")])
            rel_d = os.path.relpath(dp, root)
            if rel_d != ".":
                dirs.append(rel_d)
        return ["."] + sorted(dirs)


    def _selected_tree_folder(self):
        cur = self.tree.currentItem() if hasattr(self, "tree") else None
        if cur is None:
            return "."
        rel_p = cur.data(0, Qt.UserRole)
        if rel_p:
            return os.path.dirname(rel_p) or "."
        f_rel = cur.data(0, FOLDER_ROLE)
        return f_rel if f_rel else "."


    def reload_tree(self):
        if not self.tracker:
            return
        cur_item = self.tree.currentItem()
        selected_rel = cur_item.data(0, Qt.UserRole) if cur_item else self.current_rel_path
        scroll_val = self.tree.verticalScrollBar().value()
        collapsed_dirs = set()
        def _collect_collapsed(parent):
            for idx in range(parent.childCount()):
                ch = parent.child(idx)
                f_rel = ch.data(0, FOLDER_ROLE)
                if f_rel:
                    if not ch.isExpanded():
                        collapsed_dirs.add(f_rel)
                    _collect_collapsed(ch)
        _collect_collapsed(self.tree.invisibleRootItem())
        self.tree.clear()
        root = self.tracker.root_folder
        arc_items, arc_totals, seen_md = {}, {}, set()
        reselect_item = None

        def _ensure_folder_node(rel_dir):
            if rel_dir in arc_items:
                return arc_items[rel_dir]
            parent_dir = os.path.dirname(rel_dir)
            parent_node = _ensure_folder_node(parent_dir) if parent_dir else self.tree.invisibleRootItem()
            arc_node = QTreeWidgetItem([os.path.basename(rel_dir), "", ""])
            arc_node.setFont(0, QFont("Sans", 10, QFont.Bold))
            arc_node.setData(0, FOLDER_ROLE, rel_dir)
            arc_node.setFlags(arc_node.flags() | Qt.ItemIsDropEnabled | Qt.ItemIsDragEnabled)
            if parent_dir:
                parent_node.addChild(arc_node)
            else:
                self.tree.addTopLevelItem(arc_node)
            arc_node.setExpanded(rel_dir not in collapsed_dirs)
            arc_items[rel_dir] = arc_node
            return arc_node

        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted([d for d in dirnames if not d.startswith(".")])
            rel_dir = os.path.relpath(dirpath, root)
            parent_item = _ensure_folder_node(rel_dir) if rel_dir != "." else self.tree.invisibleRootItem()
            md_rels = [os.path.relpath(os.path.join(dirpath, fn), root) for fn in filenames if fn.lower().endswith(".md") and not fn.startswith(".") and fn != "worldbuilding_notes.md"]
            for rel_p in self.tracker.get_ordered_chapters(md_rels):
                full_p = os.path.join(root, rel_p)
                fn = os.path.basename(full_p)
                try:
                    raw = read_text_file(full_p)
                except OSError:
                    continue  # broken symlink or unreadable file
                seen_md.add(rel_p)
                if raw.lstrip().startswith(ENCRYPTED_PREFIX):
                    # Keep the count from when the file was last unlocked
                    wc = int(self.tracker.data["file_totals"].get(rel_p, 0) or 0)
                else:
                    wc = count_words(raw, exclude_references=(self.app_mode in ("uni", "research")), exclude_cover=(self.app_mode in ("uni", "research")))
                    self.tracker.data["file_totals"][rel_p] = wc
                ignored = self.tracker.is_ignored(rel_p)
                is_lec = (self.app_mode == "uni") and self.tracker.is_lecture_note(rel_p)
                due_days = None
                if self.app_mode in ("uni", "research"):
                    if is_lec:
                        stage = "Lecture Note"
                        wc_col = f"{wc:,}"
                    else:
                        cap = self.tracker.get_word_cap(rel_p)
                        due = self.tracker.get_due_countdown(rel_p)
                        due_iso = self.tracker.get_due_date(rel_p)
                        if due_iso:
                            try:
                                due_days = (datetime.date.fromisoformat(due_iso) - datetime.date.today()).days
                            except Exception:
                                due_days = None
                        st = "Ignored" if ignored else self.tracker.get_status(rel_p)
                        stage = f"{st} ({due})" if due else st
                        wc_col = f"{wc:,}/{cap:,}" if cap > 0 else f"{wc:,}"
                else:
                    stage = "Ignored (excluded)" if ignored else self.tracker.get_status(rel_p)
                    wc_col = f"{wc:,}"
                disp_title = os.path.splitext(fn)[0]
                if self.app_mode in ("uni", "research") and not is_lec and not ignored and due_days is not None:
                    pill = "[OVERDUE]" if due_days < 0 else ("[DUE]" if due_days == 0 else f"[{due_days}d]")
                    disp_title = f"{disp_title}  {pill}"
                item = QTreeWidgetItem([disp_title, wc_col, stage])
                item.setData(0, Qt.UserRole, rel_p)
                item.setFlags((item.flags() | Qt.ItemIsDragEnabled) & ~Qt.ItemIsDropEnabled)
                if ignored:
                    for c in range(3):
                        item.setForeground(c, QColor("#6c7086"))
                elif is_lec:
                    item.setForeground(2, QColor(THEMES[self.current_theme]["stages"].get("Outlining", THEMES[self.current_theme]["muted"])))
                elif due_days is not None and due_days <= 0:
                    item.setForeground(0, QColor("#e05a47"))
                    item.setForeground(2, QColor("#e05a47"))
                elif due_days is not None and due_days <= 3:
                    item.setForeground(0, QColor("#e69524"))
                    item.setForeground(2, QColor("#e69524"))
                else:
                    raw_st = self.tracker.get_status(rel_p)
                    item.setForeground(2, QColor(THEMES[self.current_theme]["stages"].get(raw_st, THEMES[self.current_theme]["text"])))
                parent_item.addChild(item)
                if selected_rel and rel_p == selected_rel:
                    reselect_item = item
                if not ignored and not is_lec and rel_dir != ".":
                    d = rel_dir
                    while d:
                        arc_totals[d] = arc_totals.get(d, 0) + wc
                        d = os.path.dirname(d)
        for arc_name, node in arc_items.items():
            node.setText(1, f"{arc_totals.get(arc_name, 0):,}")
        if reselect_item is not None:
            self.tree.setCurrentItem(reselect_item)
        self.tree.verticalScrollBar().setValue(scroll_val)
        for k in [k for k in self.tracker.data["file_totals"] if k not in seen_md]:
            del self.tracker.data["file_totals"][k]
        self.tracker.save()
        self._refresh_ref_combo(sorted(seen_md))
        self._sync_timeline_chapters()
        if getattr(self, "_continuous_mode", False) and hasattr(self, "continuous_widget"):
            self.continuous_widget.sync_files()
        if hasattr(self, "tree_filter_edit") and self.tree_filter_edit.text().strip():
            self._filter_tree(self.tree_filter_edit.text())


    def _filter_tree(self, query):
        q = (query or "").strip().lower()
        def _filter_node(node, ancestor_text=""):
            rel_p = node.data(0, Qt.UserRole)
            if rel_p:
                hay = f"{ancestor_text} {node.text(0)} {rel_p} {node.text(2)}".lower()
                hide = bool(q) and q not in hay
                node.setHidden(hide)
                return not hide
            cur_anc = f"{ancestor_text} {node.text(0)}".strip()
            any_vis = False
            for idx in range(node.childCount()):
                if _filter_node(node.child(idx), cur_anc):
                    any_vis = True
            node.setHidden(bool(q) and not any_vis)
            if q and any_vis:
                node.setExpanded(True)
            return any_vis
        root_it = self.tree.invisibleRootItem()
        for i in range(root_it.childCount()):
            _filter_node(root_it.child(i))


    def _update_tree_row_words(self, rel_p, wc):
        if not self.tracker:
            return
        def _find_item(parent):
            for idx in range(parent.childCount()):
                ch = parent.child(idx)
                if ch.data(0, Qt.UserRole) == rel_p:
                    return ch
                hit = _find_item(ch)
                if hit is not None:
                    return hit
            return None
        def _sum_subtree(node):
            total = 0
            for idx in range(node.childCount()):
                ch = node.child(idx)
                child_rel = ch.data(0, Qt.UserRole)
                if child_rel:
                    if not self.tracker.is_ignored(child_rel) and not (self.app_mode == "uni" and self.tracker.is_lecture_note(child_rel)):
                        total += self.tracker.data["file_totals"].get(child_rel, 0)
                else:
                    total += _sum_subtree(ch)
            return total
        found = _find_item(self.tree.invisibleRootItem())
        if found is None:
            self.reload_tree()
            return
        if self.app_mode in ("uni", "research"):
            if self.app_mode == "uni" and self.tracker.is_lecture_note(rel_p):
                found.setText(1, f"{wc:,}")
            else:
                cap = self.tracker.get_word_cap(rel_p)
                found.setText(1, f"{wc:,}/{cap:,}" if cap > 0 else f"{wc:,}")
        else:
            found.setText(1, f"{wc:,}")
        parent = found.parent()
        while parent is not None:
            parent.setText(1, f"{_sum_subtree(parent):,}")
            parent = parent.parent()


    def on_tree_clicked(self, item, col):
        if getattr(self, "_continuous_mode", False) and self.tracker and hasattr(self, "continuous_widget"):
            rel_p = item.data(0, Qt.UserRole)
            if rel_p:
                if not self.continuous_widget.scroll_to_rel(rel_p):
                    self.continuous_widget.set_folder(os.path.dirname(rel_p).replace("\\", "/"))
                    self.continuous_widget.scroll_to_rel(rel_p)
                return
            folder_rel = item.data(0, FOLDER_ROLE)
            if folder_rel is not None:
                self.continuous_widget.set_folder(folder_rel)
                return
        rel_p = item.data(0, Qt.UserRole)
        if not rel_p or not self.tracker:
            return
        if (
            self.app_mode == "wiki"
            and getattr(self, "_read_mode", False)
            and not getattr(self, "_wiki_nav_guard", False)
            and self.current_rel_path
            and self.current_rel_path != rel_p
        ):
            self._wiki_nav_back.append(self.current_rel_path)
            if len(self._wiki_nav_back) > 50:
                self._wiki_nav_back = self._wiki_nav_back[-50:]
            self._wiki_nav_fwd.clear()
        if rel_p == self.current_rel_path:
            self.save_current_chapter()
            return
        self._open_chapter_rel(rel_p)


    def on_tree_context_menu(self, pos):
        item = self.tree.itemAt(pos)
        menu = QMenu(self)
        if not item:
            if self.tracker:
                menu.addAction("New File...", lambda: self.create_new_chapter(default_folder="."))
                menu.addAction("New Folder...", lambda: self.create_new_arc(default_parent="."))
                menu.exec(self.tree.viewport().mapToGlobal(pos))
            return
        rel_p = item.data(0, Qt.UserRole)
        if not rel_p:
            folder_rel = item.data(0, FOLDER_ROLE) or item.text(0)
            disp_name = os.path.basename(folder_rel)
            nf_act = menu.addAction("New File Here...")
            nf_act.triggered.connect(lambda checked=False, f=folder_rel: self.create_new_chapter(default_folder=f))
            ns_act = menu.addAction("New Subfolder...")
            ns_act.triggered.connect(lambda checked=False, f=folder_rel: self.create_new_arc(default_parent=f))
            menu.addSeparator()
            act = menu.addAction(f"Export '{disp_name}'...")
            act.triggered.connect(lambda checked=False, a=folder_rel: self.open_export_dialog(default_scope="arc", default_arc=a))
            ren_dir_act = menu.addAction(f"Rename Folder '{disp_name}'...")
            ren_dir_act.triggered.connect(lambda checked=False, a=folder_rel: self.rename_folder_by_name(a))
            if os.path.dirname(folder_rel):
                parent_up = os.path.dirname(os.path.dirname(folder_rel)) or "."
                up_dir_act = menu.addAction("Move Folder Up a Level")
                up_dir_act.triggered.connect(lambda checked=False, a=folder_rel, d=parent_up: self._move_folder_to_parent(a, d))
            mv_dir_act = menu.addAction("Move Folder to...")
            mv_dir_act.triggered.connect(lambda checked=False, a=folder_rel: self.move_folder_to_parent_dialog(a))
            menu.addSeparator()
            del_dir_act = menu.addAction(f"Delete Folder '{disp_name}'...")
            del_dir_act.triggered.connect(lambda checked=False, a=folder_rel: self.delete_folder_by_name(a))
            menu.exec(self.tree.viewport().mapToGlobal(pos))
            return
        active_stages = get_mode_cfg(self.app_mode)["stages"]
        for st in active_stages:
            act = menu.addAction(f"Mark as: {st}")
            act.triggered.connect(lambda checked=False, s=st, r=rel_p: self.set_item_stage(r, s))
        menu.addSeparator()
        snap_act = menu.addAction("Snapshots...")
        snap_act.triggered.connect(lambda checked=False, r=rel_p: self.open_snapshots_for_rel(r))
        if self.app_mode == "uni":
            lec_lbl = "Convert to Assessment" if self.tracker.is_lecture_note(rel_p) else "Mark as Lecture Note"
            lec_act = menu.addAction(lec_lbl)
            lec_act.triggered.connect(lambda checked=False, r=rel_p: self.toggle_item_lecture_note(r))
        ign_lbl = "Include in Word Goals" if self.tracker.is_ignored(rel_p) else "Ignore from Word Goals"
        ign_act = menu.addAction(ign_lbl)
        ign_act.triggered.connect(lambda checked=False, r=rel_p: self.toggle_item_ignore(r))
        menu.addSeparator()
        menu.addAction("Move Up", lambda: self.move_chapter_by_rel(rel_p, -1))
        menu.addAction("Move Down", lambda: self.move_chapter_by_rel(rel_p, 1))
        cur_dir = os.path.dirname(rel_p)
        if cur_dir:
            parent_up = os.path.dirname(cur_dir) or "."
            menu.addAction("Move Up a Level", lambda r=rel_p, d=parent_up: self._move_file_to_folder(r, d))
        menu.addAction("Move to Folder...", lambda r=rel_p: self.move_file_to_folder_dialog(r))
        menu.addSeparator()
        ren_act = menu.addAction("Rename...")
        ren_act.triggered.connect(lambda checked=False, r=rel_p: self.rename_item_by_rel(r))
        dup_act = menu.addAction("Duplicate")
        dup_act.triggered.connect(lambda checked=False, r=rel_p: self.duplicate_item_by_rel(r))
        if rel_p == self.current_rel_path:
            menu.addAction("Split Chapter at Cursor...", self.split_current_chapter_at_cursor)
            menu.addAction("Merge with Next Chapter...", self.merge_current_chapter_with_next)
        del_act = menu.addAction("Delete...")
        del_act.triggered.connect(lambda checked=False, r=rel_p: self.delete_item_by_rel(r))
        menu.exec(self.tree.viewport().mapToGlobal(pos))


    def _collect_tree_chapter_order(self):
        order = []
        def _walk(parent):
            for i in range(parent.childCount()):
                ch = parent.child(i)
                rel = ch.data(0, Qt.UserRole)
                if rel:
                    order.append(rel)
                else:
                    _walk(ch)
        _walk(self.tree.invisibleRootItem())
        return order


    def _move_file_to_folder(self, rel_p, dest_dir):
        if not self.tracker or not rel_p:
            return False
        root = self.tracker.root_folder
        dest_dir = (dest_dir or ".").replace("\\", "/").strip("/") or "."
        old_dir = (os.path.dirname(rel_p) or ".").replace("\\", "/").strip("/") or "."
        if dest_dir == old_dir:
            return False
        fn = os.path.basename(rel_p)
        new_rel = fn if dest_dir == "." else os.path.join(dest_dir, fn)
        src_p = os.path.join(root, rel_p)
        dst_p = os.path.join(root, new_rel)
        if not os.path.exists(src_p):
            return False
        if os.path.exists(dst_p):
            self.show_toast(f"Move skipped: '{fn}' already exists in {dest_dir}")
            self.reload_tree()
            return False
        if self.current_rel_path == rel_p or getattr(self, "_continuous_mode", False):
            self.save_current_chapter()
            self.save_chapter_note()
        os.makedirs(os.path.dirname(dst_p), exist_ok=True)
        shutil.move(src_p, dst_p)
        self._migrate_sidecar_paths(rel_p, new_rel)
        self.tracker.rename_file_metadata(rel_p, new_rel)
        if self.current_rel_path == rel_p:
            self.current_rel_path = new_rel
            self.current_full_path = dst_p
            if hasattr(self, "chapter_note_lbl"):
                self.chapter_note_lbl.setText(f"Notes for: {new_rel}")
        self.reload_tree()
        self.update_banner()
        self.refresh_bottom_bar()
        dest_label = "Project Root" if dest_dir == "." else dest_dir
        self.show_toast(f"Moved '{fn}' -> {dest_label}")
        return True


    def _move_folder_to_parent(self, folder_rel, dest_parent):
        if not self.tracker or not folder_rel:
            return False
        root = self.tracker.root_folder
        norm_f = folder_rel.replace("\\", "/").strip("/")
        norm_d = (dest_parent or ".").replace("\\", "/").strip("/")
        if norm_d == "":
            norm_d = "."
        if not norm_f:
            return False
        if norm_d == norm_f or norm_d.startswith(norm_f + "/"):
            self.show_toast("Cannot move a folder into itself or a subfolder.")
            self.reload_tree()
            return False
        base_name = os.path.basename(norm_f)
        old_parent = (os.path.dirname(norm_f) or ".").replace("\\", "/").strip("/") or "."
        if norm_d == old_parent:
            return False
        new_folder = base_name if norm_d == "." else os.path.join(norm_d, base_name)
        old_full = os.path.join(root, norm_f)
        new_full = os.path.join(root, new_folder)
        if not os.path.isdir(old_full):
            return False
        if os.path.exists(new_full):
            dest_label = "Project Root" if norm_d == "." else norm_d
            self.show_toast(f"Move skipped: '{base_name}' already exists in {dest_label}")
            self.reload_tree()
            return False
        self.save_current_chapter()
        self.save_notes()
        old_p = norm_f.rstrip("/") + "/"
        new_p = new_folder.replace("\\", "/").rstrip("/") + "/"
        affected = []
        for dp, dns, fns in os.walk(old_full):
            dns[:] = [d for d in dns if not d.startswith(".")]
            for fn in fns:
                if fn.lower().endswith(".md"):
                    o_rel = os.path.relpath(os.path.join(dp, fn), root)
                    n_rel = new_p + o_rel.replace("\\", "/")[len(old_p):]
                    affected.append((o_rel, n_rel))
        os.makedirs(os.path.dirname(new_full), exist_ok=True)
        shutil.move(old_full, new_full)
        for o_rel, n_rel in affected:
            self._migrate_sidecar_paths(o_rel, n_rel)
        self.tracker.rename_folder_metadata(norm_f, new_folder)
        if self.current_rel_path and self.current_rel_path.replace("\\", "/").startswith(old_p):
            self.current_rel_path = new_p + self.current_rel_path.replace("\\", "/")[len(old_p):]
            self.current_full_path = os.path.join(root, self.current_rel_path)
            if hasattr(self, "chapter_note_lbl"):
                self.chapter_note_lbl.setText(f"Notes for: {self.current_rel_path}")
        self.reload_tree()
        self.update_banner()
        self.refresh_bottom_bar()
        dest_label = "Project Root" if norm_d == "." else norm_d
        self.show_toast(f"Moved folder '{base_name}' -> {dest_label}")
        return True


    def move_file_to_folder_dialog(self, rel_p):
        if not self.tracker or not rel_p:
            return
        cur_dir = (os.path.dirname(rel_p) or ".").replace("\\", "/").strip("/") or "."
        folders = self._list_all_project_folders()
        choices = ["(Project Root)" if d == "." else d for d in folders]
        cur_idx = folders.index(cur_dir) if cur_dir in folders else 0
        pick, ok = QInputDialog.getItem(
            self,
            "Move File to Folder",
            f"Destination folder for '{os.path.basename(rel_p)}':",
            choices,
            cur_idx,
            False,
        )
        if not ok or not pick:
            return
        dest = "." if pick == "(Project Root)" else pick
        self._move_file_to_folder(rel_p, dest)


    def move_folder_to_parent_dialog(self, folder_rel):
        if not self.tracker or not folder_rel:
            return
        norm_f = folder_rel.replace("\\", "/").strip("/")
        old_parent = (os.path.dirname(norm_f) or ".").replace("\\", "/").strip("/") or "."
        folders = [
            d for d in self._list_all_project_folders()
            if d.replace("\\", "/") != norm_f and not d.replace("\\", "/").startswith(norm_f + "/")
        ]
        choices = ["(Project Root)" if d == "." else d for d in folders]
        cur_idx = folders.index(old_parent) if old_parent in folders else 0
        pick, ok = QInputDialog.getItem(
            self,
            "Move Folder",
            f"Destination parent folder for '{os.path.basename(norm_f)}':",
            choices,
            cur_idx,
            False,
        )
        if not ok or not pick:
            return
        dest = "." if pick == "(Project Root)" else pick
        self._move_folder_to_parent(norm_f, dest)


    def _handle_tree_drop(self, rel_p, dest_dir):
        if not self.tracker:
            return
        old_dir = (os.path.dirname(rel_p) or ".").replace("\\", "/").strip("/") or "."
        norm_dest = (dest_dir or ".").replace("\\", "/").strip("/") or "."
        if norm_dest != old_dir:
            self._move_file_to_folder(rel_p, norm_dest)
            return
        new_order = self._collect_tree_chapter_order()
        if new_order:
            self.tracker.data["chapter_order"] = new_order
            self.tracker.save()
            self.show_toast("Reordered chapters")
        self.reload_tree()
        self.update_banner()


    def rename_folder_by_name(self, folder_rel):
        if not self.tracker or not folder_rel:
            return
        old_name = os.path.basename(folder_rel)
        new_name, ok = QInputDialog.getText(self, "Rename Folder", "New folder name:", text=old_name)
        if not ok or not new_name.strip():
            return
        clean = new_name.strip()
        if "/" in clean or "\\" in clean:
            QMessageBox.warning(self, "Invalid Name", "Folder name cannot contain path separators.")
            return
        parent_dir = os.path.dirname(folder_rel)
        new_folder = os.path.join(parent_dir, clean) if parent_dir else clean
        if new_folder == folder_rel:
            return
        old_full = os.path.join(self.tracker.root_folder, folder_rel)
        new_full = os.path.join(self.tracker.root_folder, new_folder)
        if os.path.exists(new_full):
            QMessageBox.warning(self, "Rename Failed", f"Folder '{new_folder}' already exists.")
            return
        self.save_current_chapter()
        self.save_notes()
        old_p = folder_rel.replace("\\", "/").rstrip("/") + "/"
        new_p = new_folder.replace("\\", "/").rstrip("/") + "/"
        # Migrate sidecars for all .md files inside folder
        affected = []
        for dp, dns, fns in os.walk(old_full):
            dns[:] = [d for d in dns if not d.startswith(".")]
            for fn in fns:
                if fn.lower().endswith(".md"):
                    o_rel = os.path.relpath(os.path.join(dp, fn), self.tracker.root_folder)
                    n_rel = new_p + o_rel.replace("\\", "/")[len(old_p):]
                    affected.append((o_rel, n_rel))
        os.rename(old_full, new_full)
        for o_rel, n_rel in affected:
            self._migrate_sidecar_paths(o_rel, n_rel)
        self.tracker.rename_folder_metadata(folder_rel, new_folder)
        if self.current_rel_path and self.current_rel_path.replace("\\", "/").startswith(old_p):
            self.current_rel_path = new_p + self.current_rel_path.replace("\\", "/")[len(old_p):]
            self.current_full_path = os.path.join(self.tracker.root_folder, self.current_rel_path)
            self.chapter_note_lbl.setText(f"Notes for: {self.current_rel_path}")
        self.reload_tree()
        self.update_banner()
        self.refresh_bottom_bar()


    def delete_folder_by_name(self, folder_rel):
        if not self.tracker or not folder_rel:
            return
        full_dir = os.path.join(self.tracker.root_folder, folder_rel)
        if not os.path.isdir(full_dir):
            return
        md_count = sum(
            1
            for _dp, _dns, fns in os.walk(full_dir)
            for fn in fns
            if fn.lower().endswith(".md") and not fn.startswith(".")
        )
        detail = f"\n\nThis folder contains {md_count} document(s)." if md_count > 0 else "\n\nThis folder is empty."
        ans = QMessageBox.question(
            self,
            "Delete Folder",
            f"Move folder '{folder_rel}' to Trash?{detail}",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ans != QMessageBox.Yes:
            return
        if getattr(self, "_continuous_mode", False):
            self.save_current_chapter()
        norm_prefix = folder_rel.replace("\\", "/").rstrip("/") + "/"
        if self.current_rel_path and self.current_rel_path.replace("\\", "/").startswith(norm_prefix):
            self._clear_active_editor()
        moved = bool(QFile.moveToTrash(full_dir))
        if not moved and os.path.exists(full_dir):
            QMessageBox.warning(
                self, "Folder Not Deleted",
                f"The system Trash isn't available here, so '{folder_rel}' was left in place.",
            )
            self.reload_tree()
            return
        for dkey in ("file_totals", "file_statuses", "word_caps", "due_dates", "synopses"):
            if isinstance(self.tracker.data.get(dkey), dict):
                stale = [k for k in self.tracker.data[dkey] if k.replace("\\", "/").startswith(norm_prefix)]
                for k in stale:
                    del self.tracker.data[dkey][k]
        for lkey in ("ignored_files", "lecture_notes", "chapter_order"):
            if isinstance(self.tracker.data.get(lkey), list):
                self.tracker.data[lkey] = [p for p in self.tracker.data[lkey] if not p.replace("\\", "/").startswith(norm_prefix)]
        self.tracker.save()
        self.reload_tree()
        if self._show_timeline_dock and self.panel_layout.get("timeline") == "bottom":
            self._mount_bottom_timeline(select_tab=False)
        self.refresh_bottom_bar()
        if not self._switching_tab and 0 <= self._active_tab_idx < len(self.workspace_sessions):
            self._capture_active_tab_state()
            self._refresh_workspace_tab_ui()
            self._persist_workspace_tabs()


    def _world_vault_root(self):
        if not self.tracker:
            return None
        return os.path.join(self.tracker.root_folder, ".notes", "world")


    def _reload_world_vault_tree(self):
        if not hasattr(self, "world_vault_tree"):
            return
        collapsed = set()
        def _collect_collapsed(parent):
            for idx in range(parent.childCount()):
                ch = parent.child(idx)
                f_rel = ch.data(0, FOLDER_ROLE)
                if f_rel:
                    if not ch.isExpanded():
                        collapsed.add(f_rel)
                    _collect_collapsed(ch)
        _collect_collapsed(self.world_vault_tree.invisibleRootItem())
        self.world_vault_tree.clear()
        wv_root = self._world_vault_root()
        if not wv_root or not os.path.isdir(wv_root):
            return
        folder_items = {}
        reselect = None

        def _ensure_dir(rel_dir):
            if rel_dir in folder_items:
                return folder_items[rel_dir]
            parent_dir = os.path.dirname(rel_dir)
            parent_node = _ensure_dir(parent_dir) if parent_dir else self.world_vault_tree.invisibleRootItem()
            node = QTreeWidgetItem([os.path.basename(rel_dir)])
            node.setFont(0, QFont("Sans", 9, QFont.Bold))
            node.setData(0, FOLDER_ROLE, rel_dir)
            if parent_dir:
                parent_node.addChild(node)
            else:
                self.world_vault_tree.addTopLevelItem(node)
            node.setExpanded(rel_dir not in collapsed)
            folder_items[rel_dir] = node
            return node

        for dp, dns, fns in os.walk(wv_root):
            dns[:] = sorted([d for d in dns if not d.startswith(".")])
            rel_dir = os.path.relpath(dp, wv_root)
            parent_node = _ensure_dir(rel_dir) if rel_dir != "." else self.world_vault_tree.invisibleRootItem()
            for fn in sorted(fns):
                if fn.lower().endswith(".md") and not fn.startswith("."):
                    rel_f = os.path.relpath(os.path.join(dp, fn), wv_root)
                    it = QTreeWidgetItem([os.path.splitext(fn)[0]])
                    it.setData(0, Qt.UserRole, rel_f)
                    parent_node.addChild(it)
                    if self._world_vault_rel_path and rel_f == self._world_vault_rel_path:
                        reselect = it
        if reselect is not None:
            self.world_vault_tree.setCurrentItem(reselect)


    def _list_world_vault_folders(self):
        wv_root = self._world_vault_root()
        if not wv_root or not os.path.isdir(wv_root):
            return ["."]
        dirs = []
        for dp, dns, _fns in os.walk(wv_root):
            dns[:] = sorted([d for d in dns if not d.startswith(".")])
            rel_d = os.path.relpath(dp, wv_root)
            if rel_d != ".":
                dirs.append(rel_d)
        return ["."] + sorted(dirs)


    def _selected_world_vault_folder(self):
        if not hasattr(self, "world_vault_tree"):
            return "."
        cur = self.world_vault_tree.currentItem()
        if cur is None:
            return "."
        rel_f = cur.data(0, Qt.UserRole)
        if rel_f:
            return os.path.dirname(rel_f) or "."
        return cur.data(0, FOLDER_ROLE) or "."


    def _on_world_vault_item_clicked(self, item, _col):
        rel_f = item.data(0, Qt.UserRole) if item else None
        if rel_f:
            self._open_world_vault_file(rel_f)


    def _open_world_vault_file(self, rel_p):
        wv_root = self._world_vault_root()
        if not wv_root or not rel_p:
            return
        fp = os.path.join(wv_root, rel_p)
        if not os.path.isfile(fp):
            return
        self._save_world_vault_file()
        self._world_vault_rel_path = rel_p
        self._loading = True
        with open(fp, "r", encoding="utf-8", errors="replace") as f:
            self.world_vault_editor.setPlainText(f.read())
        self.world_vault_editor.setEnabled(True)
        self._loading = False


    def _save_world_vault_file(self):
        if self._loading or not self._world_vault_rel_path:
            return
        wv_root = self._world_vault_root()
        if not wv_root:
            return
        fp = os.path.join(wv_root, self._world_vault_rel_path)
        atomic_write_text(fp, self.world_vault_editor.toPlainText())


    def _create_world_vault_file(self, default_folder=None):
        wv_root = self._world_vault_root()
        if not wv_root:
            return
        folders = self._list_world_vault_folders()
        target_default = default_folder if default_folder is not None else self._selected_world_vault_folder()
        idx = folders.index(target_default) if target_default in folders else 0
        folder, ok = QInputDialog.getItem(self, "New Worldbuilding File", "Folder:", folders, idx, False)
        if not ok:
            return
        name, ok = QInputDialog.getText(self, "New Worldbuilding File", "File name (use / for subfolders):")
        if not ok or not name.strip():
            return
        raw = name.strip().replace("\\", "/").lstrip("/")
        fn = raw if raw.lower().endswith(".md") else f"{raw}.md"
        base_dir = wv_root if folder == "." else os.path.join(wv_root, folder)
        try:
            full_p = safe_subpath(wv_root, base_dir, fn)
        except ValueError as err:
            QMessageBox.warning(self, "Invalid Path", str(err))
            return
        os.makedirs(os.path.dirname(full_p), exist_ok=True)
        if not os.path.exists(full_p):
            atomic_write_text(full_p, "")
        rel_p = os.path.relpath(full_p, wv_root)
        self._reload_world_vault_tree()
        self._open_world_vault_file(rel_p)
        self._refresh_ref_combo()


    def _create_world_vault_folder(self, default_parent=None):
        wv_root = self._world_vault_root()
        if not wv_root:
            return
        folders = self._list_world_vault_folders()
        target_default = default_parent if default_parent is not None else self._selected_world_vault_folder()
        idx = folders.index(target_default) if target_default in folders else 0
        parent_f, ok = QInputDialog.getItem(self, "New Worldbuilding Folder", "Parent folder:", folders, idx, False)
        if not ok:
            return
        name, ok = QInputDialog.getText(self, "New Worldbuilding Folder", "Folder name (use / for nested folders):")
        if not ok or not name.strip():
            return
        raw = name.strip().replace("\\", "/").lstrip("/")
        base_dir = wv_root if parent_f == "." else os.path.join(wv_root, parent_f)
        try:
            target_dir = safe_subpath(wv_root, base_dir, raw)
        except ValueError as err:
            QMessageBox.warning(self, "Invalid Path", str(err))
            return
        os.makedirs(target_dir, exist_ok=True)
        self._reload_world_vault_tree()


    def _rename_world_vault_item(self, item):
        wv_root = self._world_vault_root()
        if not wv_root or not item:
            return
        rel_f = item.data(0, Qt.UserRole)
        rel_d = item.data(0, FOLDER_ROLE)
        rel_target = rel_f or rel_d
        if not rel_target:
            return
        is_file = bool(rel_f)
        old_base = os.path.basename(rel_target)
        default_txt = os.path.splitext(old_base)[0] if is_file else old_base
        new_name, ok = QInputDialog.getText(self, "Rename Worldbuilding Item", "New name:", text=default_txt)
        if not ok or not new_name.strip():
            return
        clean = new_name.strip()
        if "/" in clean or "\\" in clean:
            QMessageBox.warning(self, "Invalid Name", "Name cannot contain path separators.")
            return
        new_base = (clean if clean.lower().endswith(".md") else f"{clean}.md") if is_file else clean
        parent_dir = os.path.dirname(rel_target)
        new_rel = os.path.join(parent_dir, new_base) if parent_dir else new_base
        if new_rel == rel_target:
            return
        old_full = os.path.join(wv_root, rel_target)
        new_full = os.path.join(wv_root, new_rel)
        if os.path.exists(new_full):
            QMessageBox.warning(self, "Rename Failed", f"'{new_rel}' already exists.")
            return
        self._save_world_vault_file()
        shutil.move(old_full, new_full)
        if is_file and self._world_vault_rel_path == rel_target:
            self._world_vault_rel_path = new_rel
        elif not is_file and self._world_vault_rel_path:
            op = rel_target.replace("\\", "/").rstrip("/") + "/"
            np = new_rel.replace("\\", "/").rstrip("/") + "/"
            if self._world_vault_rel_path.replace("\\", "/").startswith(op):
                self._world_vault_rel_path = np + self._world_vault_rel_path.replace("\\", "/")[len(op):]
        self._reload_world_vault_tree()
        self._refresh_ref_combo()


    def _delete_world_vault_item(self, item):
        wv_root = self._world_vault_root()
        if not wv_root or not item:
            return
        rel_f = item.data(0, Qt.UserRole)
        rel_d = item.data(0, FOLDER_ROLE)
        rel_target = rel_f or rel_d
        if not rel_target:
            return
        ans = QMessageBox.question(
            self, "Delete Worldbuilding Item",
            f"Move '{rel_target}' to Trash?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if ans != QMessageBox.Yes:
            return
        full_p = os.path.join(wv_root, rel_target)
        if rel_f and self._world_vault_rel_path == rel_f:
            self._world_vault_rel_path = None
            self.world_vault_editor.setPlainText("")
            self.world_vault_editor.setEnabled(False)
        elif rel_d and self._world_vault_rel_path:
            if self._world_vault_rel_path.replace("\\", "/").startswith(rel_d.replace("\\", "/").rstrip("/") + "/"):
                self._world_vault_rel_path = None
                self.world_vault_editor.setPlainText("")
                self.world_vault_editor.setEnabled(False)
        QFile.moveToTrash(full_p)
        self._reload_world_vault_tree()
        self._refresh_ref_combo()


    def _on_world_vault_context_menu(self, pos):
        if not self.tracker:
            return
        item = self.world_vault_tree.itemAt(pos)
        menu = QMenu(self)
        if not item:
            menu.addAction("New File...", lambda: self._create_world_vault_file(default_folder="."))
            menu.addAction("New Folder...", lambda: self._create_world_vault_folder(default_parent="."))
        elif item.data(0, FOLDER_ROLE):
            f_rel = item.data(0, FOLDER_ROLE)
            menu.addAction("New File Here...", lambda checked=False, f=f_rel: self._create_world_vault_file(default_folder=f))
            menu.addAction("New Subfolder...", lambda checked=False, f=f_rel: self._create_world_vault_folder(default_parent=f))
            menu.addSeparator()
            menu.addAction("Rename...", lambda checked=False, it=item: self._rename_world_vault_item(it))
            menu.addAction("Delete...", lambda checked=False, it=item: self._delete_world_vault_item(it))
        else:
            rel_f = item.data(0, Qt.UserRole)
            wv_root = self._world_vault_root()
            if wv_root and rel_f:
                fp = os.path.join(wv_root, rel_f)
                menu.addAction("Open in Split Reference", lambda checked=False, p=fp: self._open_abs_in_split_view(p))
                menu.addSeparator()
            menu.addAction("Rename...", lambda checked=False, it=item: self._rename_world_vault_item(it))
            menu.addAction("Delete...", lambda checked=False, it=item: self._delete_world_vault_item(it))
        menu.exec(self.world_vault_tree.viewport().mapToGlobal(pos))

