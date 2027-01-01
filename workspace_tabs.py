import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QFileDialog, QMenu

from dialogs import _asset_path
from modes import CORE_MODES, MODES, MODE_ORDER, get_mode_cfg


class WorkspaceTabsMixin:
    """Multi-tab workspace bar and per-tab mode/folder session state."""

    def _init_workspace_tabs(self, cfg, initial_folder=None):
        raw_tabs = cfg.get("workspace_tabs") if (not initial_folder and isinstance(cfg.get("workspace_tabs"), list)) else []
        loaded = []
        for entry in raw_tabs:
            if not isinstance(entry, dict):
                continue
            m = str(entry.get("mode", "book"))
            if m not in MODES:
                m = "book"
            fp = str(entry.get("folder", "") or "")
            if fp and not os.path.isdir(fp):
                fp = ""
            else:
                fp = os.path.abspath(fp) if fp else ""
            rel = str(entry.get("rel_path", "") or "")
            if rel and (not fp or not os.path.isfile(os.path.join(fp, rel))):
                rel = ""
            loaded.append({
                "mode": m,
                "folder": fp,
                "rel_path": rel,
                "cursor_line": int(entry.get("cursor_line", 0) or 0),
                "scroll_pos": int(entry.get("scroll_pos", 0) or 0),
            })

        self.workspace_tabs.blockSignals(True)
        while self.workspace_tabs.count() > 0:
            self.workspace_tabs.removeTab(0)

        if loaded:
            self.workspace_sessions = loaded
            for _s in self.workspace_sessions:
                self.workspace_tabs.addTab("")
            act_idx = int(cfg.get("active_workspace_tab", 0) or 0)
            act_idx = max(0, min(len(self.workspace_sessions) - 1, act_idx))
            self._active_tab_idx = act_idx
            self.workspace_tabs.setCurrentIndex(act_idx)
            self._refresh_workspace_tab_ui()
            self.workspace_tabs.blockSignals(False)
            self._activate_workspace_tab(act_idx, save_outgoing=False)
        else:
            cur_folder = self.tracker.root_folder if self.tracker else ""
            cur_rel = self.current_rel_path or ""
            self.workspace_sessions = [{
                "mode": self.app_mode,
                "folder": cur_folder,
                "rel_path": cur_rel,
                "cursor_line": 0,
                "scroll_pos": 0,
            }]
            self.workspace_tabs.addTab("")
            self._active_tab_idx = 0
            self.workspace_tabs.setCurrentIndex(0)
            self._refresh_workspace_tab_ui()
            self.workspace_tabs.blockSignals(False)
            self._persist_workspace_tabs()

    def _short_mode_label(self, mode_id):
        return get_mode_cfg(mode_id)["kind_label"].split("/")[0].strip()

    def _tab_display_info(self, sess, is_active=False):
        mode = sess.get("mode", "book")
        if mode not in MODES:
            mode = "book"
        folder = sess.get("folder", "")
        short_mode = self._short_mode_label(mode)
        if folder:
            base = os.path.basename(os.path.abspath(folder)) or folder
            dups = [
                s for s in self.workspace_sessions
                if s.get("folder") and os.path.basename(os.path.abspath(s["folder"])) == base
                and s.get("mode") != mode
            ]
            label = f"{base} · {short_mode}" if dups else base
        else:
            label = f"New Tab ({short_mode})"
        if is_active and self.is_dirty:
            label = f"● {label}"
        ic_p = _asset_path(f"mode_{mode}.svg")
        icon = QIcon(ic_p) if os.path.exists(ic_p) else QIcon()
        tip_lines = [f"{MODES[mode]['menu_label']}"]
        tip_lines.append(folder if folder else "No folder open")
        if sess.get("rel_path"):
            tip_lines.append(f"Active: {sess['rel_path']}")
        return label, icon, "\n".join(tip_lines)

    def _refresh_workspace_tab_ui(self, idx=None):
        if not hasattr(self, "workspace_tabs"):
            return
        targets = range(len(self.workspace_sessions)) if idx is None else ([idx] if 0 <= idx < len(self.workspace_sessions) else [])
        for i in targets:
            if i >= self.workspace_tabs.count():
                continue
            label, icon, tip = self._tab_display_info(self.workspace_sessions[i], is_active=(i == self._active_tab_idx))
            self.workspace_tabs.setTabText(i, label)
            self.workspace_tabs.setTabIcon(i, icon)
            self.workspace_tabs.setTabToolTip(i, tip)

    def select_workspace_tab(self, index):
        if 0 <= index < len(self.workspace_sessions) and index != self._active_tab_idx:
            self._activate_workspace_tab(index)

    def _capture_active_tab_state(self):
        if not (0 <= self._active_tab_idx < len(self.workspace_sessions)):
            return
        sess = self.workspace_sessions[self._active_tab_idx]
        sess["mode"] = self.app_mode
        sess["folder"] = self.tracker.root_folder if self.tracker else ""
        sess["rel_path"] = self.current_rel_path or ""
        if self.current_rel_path and hasattr(self, "editor"):
            sess["cursor_line"] = self.editor.textCursor().blockNumber() + 1
            sess["scroll_pos"] = self.editor.verticalScrollBar().value()
        else:
            sess["cursor_line"] = 0
            sess["scroll_pos"] = 0

    def _persist_workspace_tabs(self):
        self._save_cfg({
            "workspace_tabs": self.workspace_sessions,
            "active_workspace_tab": self._active_tab_idx,
        })

    def add_workspace_tab(self, mode=None, folder="", rel_path="", activate=True):
        m = mode if (mode and mode in MODES) else self.app_mode
        abs_fp = os.path.abspath(folder) if (folder and os.path.isdir(folder)) else ""
        if abs_fp:
            for idx, existing in enumerate(self.workspace_sessions):
                ex_fp = os.path.abspath(existing["folder"]) if existing.get("folder") else ""
                if existing.get("mode") == m and ex_fp == abs_fp:
                    if activate:
                        self.workspace_tabs.setCurrentIndex(idx)
                        if idx != self._active_tab_idx:
                            self._activate_workspace_tab(idx)
                    return idx
        self._capture_active_tab_state()
        sess = {
            "mode": m,
            "folder": abs_fp,
            "rel_path": rel_path or "",
            "cursor_line": 0,
            "scroll_pos": 0,
        }
        self.workspace_sessions.append(sess)
        new_idx = len(self.workspace_sessions) - 1
        self.workspace_tabs.blockSignals(True)
        self.workspace_tabs.addTab("")
        self.workspace_tabs.blockSignals(False)
        self._refresh_workspace_tab_ui()
        if activate:
            self._activate_workspace_tab(new_idx)
        else:
            self._persist_workspace_tabs()
        return new_idx

    def close_workspace_tab(self, index):
        if not (0 <= index < len(self.workspace_sessions)):
            return
        if index == self._active_tab_idx:
            self.save_current_chapter(leaving=True)
            self.save_notes()
            if self.tracker:
                self.tracker.flush_time()
        if len(self.workspace_sessions) == 1:
            self.workspace_sessions[0]["folder"] = ""
            self.workspace_sessions[0]["rel_path"] = ""
            self.workspace_sessions[0]["cursor_line"] = 0
            self.workspace_sessions[0]["scroll_pos"] = 0
            self._active_tab_idx = 0
            self._activate_workspace_tab(0, save_outgoing=False)
            return
        was_active = (index == self._active_tab_idx)
        self.workspace_sessions.pop(index)
        self.workspace_tabs.blockSignals(True)
        self.workspace_tabs.removeTab(index)
        if was_active:
            next_idx = min(index, len(self.workspace_sessions) - 1)
            self._active_tab_idx = -1
            self.workspace_tabs.setCurrentIndex(next_idx)
            self.workspace_tabs.blockSignals(False)
            self._refresh_workspace_tab_ui()
            self._activate_workspace_tab(next_idx, save_outgoing=False)
        else:
            if index < self._active_tab_idx:
                self._active_tab_idx -= 1
            self.workspace_tabs.blockSignals(False)
            self._refresh_workspace_tab_ui()
            self._persist_workspace_tabs()

    def _close_other_workspace_tabs(self, keep_idx):
        if not (0 <= keep_idx < len(self.workspace_sessions)):
            return
        keep = self.workspace_sessions[keep_idx]
        if keep_idx != self._active_tab_idx:
            self._activate_workspace_tab(keep_idx)
        self.workspace_sessions = [keep]
        self._active_tab_idx = 0
        self.workspace_tabs.blockSignals(True)
        while self.workspace_tabs.count() > 0:
            self.workspace_tabs.removeTab(0)
        self.workspace_tabs.addTab("")
        self.workspace_tabs.setCurrentIndex(0)
        self.workspace_tabs.blockSignals(False)
        self._refresh_workspace_tab_ui()
        self._persist_workspace_tabs()

    def _on_workspace_tab_moved(self, from_idx, to_idx):
        if not (0 <= from_idx < len(self.workspace_sessions) and 0 <= to_idx < len(self.workspace_sessions)):
            return
        item = self.workspace_sessions.pop(from_idx)
        self.workspace_sessions.insert(to_idx, item)
        self._active_tab_idx = self.workspace_tabs.currentIndex()
        self._refresh_workspace_tab_ui()
        self._persist_workspace_tabs()

    def _on_workspace_tab_changed(self, index):
        if self._switching_tab or index < 0 or index >= len(self.workspace_sessions):
            return
        if index == self._active_tab_idx:
            return
        self._activate_workspace_tab(index)

    def _activate_workspace_tab(self, index, save_outgoing=True):
        if self._switching_tab or not (0 <= index < len(self.workspace_sessions)):
            return
        self._switching_tab = True
        try:
            if save_outgoing and 0 <= self._active_tab_idx < len(self.workspace_sessions):
                self._capture_active_tab_state()
                self.save_current_chapter(leaving=True)
                self.save_notes()
                if self.tracker:
                    self.tracker.flush_time()
            self._active_tab_idx = index
            sess = self.workspace_sessions[index]
            target_mode = sess.get("mode", "book")
            if target_mode not in MODES:
                target_mode = "book"
                sess["mode"] = target_mode
            self.app_mode = target_mode
            if hasattr(self, "mode_actions"):
                for m_id, act in self.mode_actions.items():
                    act.setChecked(m_id == target_mode)
            self._apply_mode_labels()
            folder = sess.get("folder", "")
            if folder and os.path.isdir(folder):
                self.open_project(folder)
                rel = sess.get("rel_path", "")
                if rel and os.path.isfile(os.path.join(folder, rel)):
                    self._open_chapter_rel(
                        rel,
                        restore_line=int(sess.get("cursor_line", 0) or 0),
                        restore_scroll=int(sess.get("scroll_pos", 0) or 0),
                    )
            else:
                sess["folder"] = ""
                sess["rel_path"] = ""
                cfg = get_mode_cfg(target_mode)
                self._leave_project_views()
                self.tracker = None
                self.current_rel_path = None
                self.current_full_path = None
                self.tree.clear()
                self.editor.clear()
                self._loading = True
                self.chapter_note_editor.setPlainText("")
                self.chapter_note_editor.setEnabled(False)
                self.chapter_note_lbl.setText(f"Select {cfg['item_singular']} to view its notes")
                self._loading = False
                kind = cfg["kind_label"]
                self.chapter_banner.setText(f"Open your {kind} folder (Ctrl+O) to begin")
                self.stats_label.setText(f"{kind} Mode — No folder loaded")
                self._sync_welcome_state()
                self._update_window_title()
            self.workspace_tabs.blockSignals(True)
            self.workspace_tabs.setCurrentIndex(index)
            self.workspace_tabs.blockSignals(False)
            self._refresh_workspace_tab_ui()
            self._persist_workspace_tabs()
        finally:
            self._switching_tab = False

    def cycle_workspace_tab(self, step):
        n = len(self.workspace_sessions)
        if n <= 1:
            return
        next_idx = (self._active_tab_idx + int(step)) % n
        self._activate_workspace_tab(next_idx)

    def _open_folder_in_new_tab(self):
        folder = QFileDialog.getExistingDirectory(self, "Open Project Folder in New Tab")
        if folder:
            self.add_workspace_tab(mode=self.app_mode, folder=folder)

    def _open_folder_in_tab(self, index):
        folder = QFileDialog.getExistingDirectory(self, "Open Project Folder in Tab")
        if folder and 0 <= index < len(self.workspace_sessions):
            self.workspace_sessions[index]["folder"] = os.path.abspath(folder)
            self.workspace_sessions[index]["rel_path"] = ""
            self._activate_workspace_tab(index, save_outgoing=(index != self._active_tab_idx))

    def _switch_tab_mode(self, index, new_mode):
        if new_mode not in MODES or not (0 <= index < len(self.workspace_sessions)):
            return
        self.workspace_sessions[index]["mode"] = new_mode
        if index == self._active_tab_idx:
            self._activate_workspace_tab(index, save_outgoing=False)
        else:
            self._refresh_workspace_tab_ui()
            self._persist_workspace_tabs()

    def _show_new_tab_menu(self):
        menu = QMenu(self.new_tab_btn)
        menu.addAction("Open Folder in New Tab...", self._open_folder_in_new_tab)
        menu.addAction("New Blank Tab (Welcome)", lambda: self.add_workspace_tab(mode=self.app_mode, folder=""))
        menu.addSeparator()
        mode_hdr = menu.addMenu("Open Mode in New Tab")
        visible_modes = [m_id for m_id in MODE_ORDER if m_id in self.enabled_modes or m_id == self.app_mode]
        core_added = False
        extra_sep_added = False
        for m_id in visible_modes:
            if m_id not in CORE_MODES and core_added and not extra_sep_added:
                mode_hdr.addSeparator()
                extra_sep_added = True
            if m_id in CORE_MODES:
                core_added = True
            ic_p = _asset_path(f"mode_{m_id}.svg")
            act = mode_hdr.addAction(MODES[m_id]["menu_label"])
            if os.path.exists(ic_p):
                act.setIcon(QIcon(ic_p))
            target_dir = self.mode_folders.get(m_id, "")
            if not (target_dir and os.path.isdir(target_dir)):
                target_dir = ""
            act.triggered.connect(lambda checked=False, mid=m_id, td=target_dir: self.add_workspace_tab(mode=mid, folder=td))
        if self.recent_projects:
            menu.addSeparator()
            rec_menu = menu.addMenu("Recent Projects in New Tab")
            for entry in self.recent_projects[:8]:
                p = entry.get("path", "")
                em = entry.get("mode", "book")
                if not p or not os.path.isdir(p):
                    continue
                if em not in MODES:
                    em = "book"
                name = os.path.basename(os.path.abspath(p)) or p
                rec_menu.addAction(
                    f"{name}  [{self._short_mode_label(em)}]",
                    lambda checked=False, fp=p, mid=em: self.add_workspace_tab(mode=mid, folder=fp),
                )
        menu.exec(self.new_tab_btn.mapToGlobal(self.new_tab_btn.rect().bottomLeft()))

    def _on_workspace_tab_context_menu(self, pos):
        idx = self.workspace_tabs.tabAt(pos)
        if idx < 0 or idx >= len(self.workspace_sessions):
            return
        menu = QMenu(self)
        mode_sub = menu.addMenu("Switch Mode for This Tab")
        cur_m = self.workspace_sessions[idx].get("mode", "book")
        for m_id in MODE_ORDER:
            if m_id not in self.enabled_modes and m_id != cur_m:
                continue
            a = QAction(MODES[m_id]["menu_label"], menu, checkable=True, checked=(m_id == cur_m))
            a.triggered.connect(lambda checked=False, i=idx, mid=m_id: self._switch_tab_mode(i, mid))
            mode_sub.addAction(a)
        menu.addAction("Open Folder in This Tab...", lambda i=idx: self._open_folder_in_tab(i))
        menu.addAction(
            "Duplicate Tab",
            lambda i=idx: self._duplicate_workspace_tab(i),
        )
        menu.addSeparator()
        menu.addAction("Close Tab", lambda i=idx: self.close_workspace_tab(i))
        if len(self.workspace_sessions) > 1:
            menu.addAction("Close Other Tabs", lambda i=idx: self._close_other_workspace_tabs(i))
        menu.exec(self.workspace_tabs.mapToGlobal(pos))

    def _duplicate_workspace_tab(self, index):
        if not (0 <= index < len(self.workspace_sessions)):
            return
        src = self.workspace_sessions[index]
        sess = dict(src)
        self.workspace_sessions.insert(index + 1, sess)
        self.workspace_tabs.blockSignals(True)
        self.workspace_tabs.insertTab(index + 1, "")
        self.workspace_tabs.blockSignals(False)
        self._refresh_workspace_tab_ui()
        self._activate_workspace_tab(index + 1)

