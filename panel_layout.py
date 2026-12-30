import os

from dialogs import CompanionPanelsWindow
from edition import IS_PUBLIC
from editor_helpers import TIMELINE_MODES
from modes import get_mode_cfg
from themes import THEMES, build_stylesheet
from timeline_view import TimelineWidget


class PanelLayoutMixin:
    """Dock layout, splitter sizing, companion 2nd-screen window, and timeline dock."""

    def _sync_pane_expand_bars(self):
        if not hasattr(self, "left_expand_btn"):
            return
        left_hidden = any(
            (name == "chapters" and not self._show_left_pane) or (name == "notes" and not self._show_notes_pane)
            for name, pos in self.panel_layout.items()
            if name in ("chapters", "notes") and pos == "left"
        )
        right_hidden = any(
            (name == "chapters" and not self._show_left_pane) or (name == "notes" and not self._show_notes_pane)
            for name, pos in self.panel_layout.items()
            if name in ("chapters", "notes") and pos == "right"
        )
        self.left_expand_btn.setVisible(self.focus_mode or left_hidden)
        self.right_expand_btn.setVisible(self.focus_mode or right_hidden)
        if hasattr(self, "bottom_expand_btn"):
            has_hidden_bottom = (
                self.panel_layout["notes"] == "bottom" and not self._show_notes_pane
            )
            self.bottom_expand_btn.setVisible(has_hidden_bottom and self.bottom_dock.isHidden())

    def _expand_side(self, side):
        if self.focus_mode:
            self.focus_act.trigger()
            return
        if self.panel_layout["chapters"] == side and not self._show_left_pane:
            self.toggle_left_pane(True)
        if self.panel_layout["notes"] == side and not self._show_notes_pane:
            self.toggle_notes_pane(True)

    def _hide_bottom_dock(self):
        if self.panel_layout["notes"] == "bottom" and self._show_notes_pane:
            self._show_notes_pane = False
            self.toggle_notes_act.setChecked(False)
            self.notes_pane_btn.blockSignals(True)
            self.notes_pane_btn.setChecked(False)
            self.notes_pane_btn.blockSignals(False)
        if self.panel_layout["timeline"] == "bottom" and self._show_timeline_dock:
            self._show_timeline_dock = False
            if hasattr(self, "timeline_pane_btn"):
                self.timeline_pane_btn.blockSignals(True)
                self.timeline_pane_btn.setChecked(False)
                self.timeline_pane_btn.blockSignals(False)
        self._apply_panel_layout(save=True)

    def _expand_bottom_dock(self):
        if self.panel_layout["timeline"] == "bottom":
            self._show_timeline_dock = True
        if self.panel_layout["notes"] == "bottom":
            self._show_notes_pane = True
            self.toggle_notes_act.setChecked(True)
            self.notes_pane_btn.blockSignals(True)
            self.notes_pane_btn.setChecked(True)
            self.notes_pane_btn.blockSignals(False)
        self._apply_panel_layout(save=True)

    def _sync_layout_menu_checks(self):
        for (panel, pos), act in getattr(self, "_layout_acts", {}).items():
            act.setChecked(self.panel_layout.get(panel) == pos)

    def _ensure_companion_window(self):
        if self._companion_win is None:
            self._companion_win = CompanionPanelsWindow(
                self,
                arrangement=self.companion_arrangement,
                on_dock_all=self.dock_all_companion_panels,
                on_arrangement_changed=self._on_companion_arrangement_changed,
                on_save_geometry=self._save_companion_geometry,
            )
            self._companion_win.setStyleSheet(build_stylesheet(THEMES[self.current_theme]))
            if isinstance(self._companion_size, list) and len(self._companion_size) == 2:
                self._companion_win.resize(
                    max(360, min(3840, int(self._companion_size[0]))),
                    max(320, min(2160, int(self._companion_size[1]))),
                )
            if isinstance(self._companion_pos, list) and len(self._companion_pos) == 2:
                self._companion_win.move(int(self._companion_pos[0]), int(self._companion_pos[1]))
        return self._companion_win

    def _on_companion_arrangement_changed(self, arr):
        self.companion_arrangement = arr
        self._save_cfg({"companion_arrangement": arr})

    def _save_companion_geometry(self):
        if self._companion_win is None:
            return
        self._companion_size = [self._companion_win.width(), self._companion_win.height()]
        self._companion_pos = [self._companion_win.x(), self._companion_win.y()]
        self._save_cfg({
            "companion_window_size": self._companion_size,
            "companion_window_pos": self._companion_pos,
        })

    def _toggle_panel_companion(self, panel):
        if self.panel_layout.get(panel) == "companion":
            default_pos = {"chapters": "left", "notes": "right", "timeline": "bottom"}.get(panel, "right")
            self.set_panel_location(panel, default_pos)
        else:
            self.set_panel_location(panel, "companion")

    def _toggle_companion_arrangement(self):
        new_arr = "tabs" if self.companion_arrangement == "split" else "split"
        self.companion_arrangement = new_arr
        if self._companion_win is not None:
            self._companion_win.set_arrangement(new_arr, notify=False)
        self._save_cfg({"companion_arrangement": new_arr})
        self.show_toast(f"Companion Window: {'Tabbed' if new_arr == 'tabs' else 'Side-by-Side'}")

    def send_all_panels_to_companion(self):
        if self._timeline_dlg is not None:
            self._timeline_dlg.close()
            self._timeline_dlg = None
        self.panel_layout["chapters"] = "companion"
        self.panel_layout["notes"] = "companion"
        self.panel_layout["timeline"] = "companion"
        self._show_left_pane = True
        self._show_notes_pane = True
        self._show_timeline_dock = True
        self._apply_panel_layout(save=True)
        self.show_toast("Sent all panels to Companion Window (drag to 2nd screen)")

    def dock_all_companion_panels(self):
        defaults = {"chapters": "left", "notes": "right", "timeline": "bottom"}
        changed = False
        for k, dpos in defaults.items():
            if self.panel_layout.get(k) == "companion":
                self.panel_layout[k] = dpos
                changed = True
        if changed:
            self._show_left_pane = True
            self._show_notes_pane = True
        if self._map_in_companion:
            self._map_in_companion = False
            if hasattr(self, "act_map_companion"):
                self.act_map_companion.setChecked(False)
        self._apply_panel_layout(save=True)
        self._apply_initial_splitter_sizes(use_saved=False)
        self.show_toast("Docked companion panels back to main window")

    def _apply_panel_layout(self, save=True):
        if not hasattr(self, "splitter") or not hasattr(self, "bottom_tabs"):
            return
        # Detach docked/companion widgets cleanly before reparenting
        if self._companion_win is not None:
            self._companion_win.detach_all()
        nb_idx = self.bottom_tabs.indexOf(self.notes_box)
        if nb_idx != -1:
            self.bottom_tabs.removeTab(nb_idx)
        if self._timeline_widget is not None:
            tl_idx = self.bottom_tabs.indexOf(self._timeline_widget)
            if tl_idx != -1:
                self.bottom_tabs.removeTab(tl_idx)

        left_widgets = []
        right_widgets = []
        companion_panels = []
        ch_pos = self.panel_layout["chapters"]
        nt_pos = self.panel_layout["notes"]
        tl_pos = self.panel_layout["timeline"]

        if ch_pos == "left":
            left_widgets.append(self.left_box)
        elif ch_pos == "right":
            right_widgets.append(self.left_box)
        elif ch_pos == "companion":
            companion_panels.append(("chapters", "Chapters", self.left_box))

        if nt_pos == "left":
            left_widgets.append(self.notes_box)
        elif nt_pos == "right":
            right_widgets.append(self.notes_box)
        elif nt_pos == "companion":
            companion_panels.append(("notes", "Notes & Worldbuilding", self.notes_box))

        ordered = left_widgets + [self.center_box] + right_widgets
        for i, w in enumerate(ordered):
            if self.splitter.indexOf(w) != i:
                self.splitter.insertWidget(i, w)
        for i, w in enumerate(ordered):
            self.splitter.setStretchFactor(i, 5 if w is self.center_box else 1)

        if ch_pos == "companion":
            self.left_box.setVisible(True)
        else:
            self.left_box.setVisible(False if self.focus_mode else self._show_left_pane)

        if nt_pos == "companion":
            self.notes_box.setVisible(True)
        elif nt_pos == "bottom":
            if self._show_notes_pane and not self.focus_mode:
                self.bottom_tabs.addTab(self.notes_box, "Notes && Worldbuilding")
                self.notes_box.setVisible(True)
            else:
                self.notes_box.setVisible(False)
        else:
            self.notes_box.setVisible(False if self.focus_mode else self._show_notes_pane)

        if self.app_mode in TIMELINE_MODES:
            if tl_pos == "bottom" and self._show_timeline_dock and not self.focus_mode:
                if self.tracker is not None:
                    self._mount_bottom_timeline(select_tab=False)
            elif tl_pos == "companion" and self._show_timeline_dock and self.tracker is not None:
                self._ensure_timeline_widget()
                if self._timeline_widget is not None:
                    self._timeline_widget.setVisible(True)
                    companion_panels.append(("timeline", "Story Timeline", self._timeline_widget))

        if not IS_PUBLIC and self._map_in_companion and self.tracker is not None:
            from sardinia_map import SardiniaMapWidget
            root = self.tracker.root_folder
            if self._sardinia_map_widget is None or self._sardinia_map_widget.root_folder != root:
                if self._sardinia_map_widget is not None:
                    self._sardinia_map_widget.deleteLater()
                self._sardinia_map_widget = SardiniaMapWidget(
                    None,
                    root,
                    on_open_chapter=self._open_chapter_rel,
                    on_open_wiki_link=self._open_wiki_link,
                    on_open_abs_note=self._open_abs_in_split_view,
                    on_timeline_updated=self._reload_timeline_views,
                    on_toggle_companion=lambda: self.toggle_sardinia_map_companion(False),
                    dock_mode="companion",
                )
            self._sardinia_map_widget.set_dock_mode("companion")
            self._sardinia_map_widget.setVisible(True)
            companion_panels.append(("sardinia_map", "Sardinia 1347 Map", self._sardinia_map_widget))

        if companion_panels:
            cwin = self._ensure_companion_window()
            cwin.set_panels(companion_panels)
            cwin.show()
            cwin.raise_()
        elif self._companion_win is not None:
            self._companion_win.hide()

        show_bottom = self.bottom_tabs.count() > 0 and not self.focus_mode
        self.bottom_dock.setVisible(show_bottom)
        if show_bottom:
            sizes = self.v_splitter.sizes()
            if len(sizes) == 2 and sizes[1] < 120:
                total = max(500, sum(sizes))
                self.v_splitter.setSizes([int(total * 0.72), int(total * 0.28)])

        if hasattr(self, "timeline_pane_btn"):
            self.timeline_pane_btn.blockSignals(True)
            self.timeline_pane_btn.setChecked(self._show_timeline_dock)
            self.timeline_pane_btn.blockSignals(False)

        if hasattr(self, "left_hide_btn"):
            self.left_hide_btn.setVisible(ch_pos != "companion")
            self.left_hide_btn.setText("«" if ch_pos == "left" else "»")
        if hasattr(self, "left_popout_btn"):
            self.left_popout_btn.setText("↙" if ch_pos == "companion" else "↗")
            self.left_popout_btn.setToolTip(
                "Dock Chapters back to main window" if ch_pos == "companion" else "Move Chapters to Companion Window (2nd Screen)"
            )
        if hasattr(self, "notes_hide_btn"):
            self.notes_hide_btn.setVisible(nt_pos != "companion")
            self.notes_hide_btn.setText("»" if nt_pos == "right" else ("«" if nt_pos == "left" else "▾"))
        if hasattr(self, "notes_popout_btn"):
            self.notes_popout_btn.setText("↙" if nt_pos == "companion" else "↗")
            self.notes_popout_btn.setToolTip(
                "Dock Notes & Worldbuilding back to main window" if nt_pos == "companion" else "Move Notes & Worldbuilding to Companion Window (2nd Screen)"
            )
        self._sync_layout_menu_checks()
        self._sync_pane_expand_bars()
        self._update_responsive_panels()
        if save:
            self._save_cfg({"panel_layout": self.panel_layout, "show_timeline_dock": self._show_timeline_dock})

    def _capture_splitter_ratios(self):
        if self._restoring_splitters:
            return
        if hasattr(self, "splitter"):
            sizes = self.splitter.sizes()
            tot = sum(sizes)
            if tot > 200 and all(s >= 0 for s in sizes) and not any(self.splitter.widget(i).isHidden() for i in range(self.splitter.count())):
                self._saved_splitter_ratios = [round(s / tot, 4) for s in sizes]
        if hasattr(self, "v_splitter") and self.bottom_dock.isVisible():
            vs = self.v_splitter.sizes()
            vtot = sum(vs)
            if len(vs) == 2 and vtot > 200:
                if vs[1] <= 12:
                    self._hide_bottom_dock()
                else:
                    self._saved_v_ratio = round(max(0.45, min(0.85, vs[0] / vtot)), 4)

    def _apply_initial_splitter_sizes(self, use_saved=True):
        if not hasattr(self, "splitter"):
            return
        self._restoring_splitters = True
        try:
            total_w = self.splitter.width() if self.splitter.width() > 300 else max(900, self.width())
            sizes = None
            n = self.splitter.count()
            c_idx = self.splitter.indexOf(self.center_box)
            if (
                use_saved
                and isinstance(self._saved_splitter_ratios, list)
                and len(self._saved_splitter_ratios) == n
                and 0 <= c_idx < n
                and self._saved_splitter_ratios[c_idx] >= 0.30
                and not any(self.splitter.widget(i).isHidden() for i in range(n))
            ):
                rsum = sum(self._saved_splitter_ratios) or 1.0
                sizes = [int(total_w * (r / rsum)) for r in self._saved_splitter_ratios]
            if sizes is None:
                sizes = []
                side_sum = 0
                center_idx = -1
                for i in range(n):
                    w = self.splitter.widget(i)
                    if w is self.center_box:
                        center_idx = i
                        sizes.append(0)
                    elif w.isHidden():
                        sizes.append(0)
                    elif w is self.left_box:
                        lw = min(220, max(160, int(total_w * 0.16)))
                        sizes.append(lw)
                        side_sum += lw
                    elif w is self.notes_box:
                        nw = min(260, max(180, int(total_w * 0.19)))
                        sizes.append(nw)
                        side_sum += nw
                    else:
                        ow = min(220, max(140, int(total_w * 0.16)))
                        sizes.append(ow)
                        side_sum += ow
                if center_idx != -1:
                    sizes[center_idx] = max(360, total_w - side_sum)
            self.splitter.setSizes(sizes)
            if hasattr(self, "v_splitter") and self.bottom_dock.isVisible():
                total_h = self.v_splitter.height() if self.v_splitter.height() > 200 else max(600, self.height())
                vr = self._saved_v_ratio if (use_saved and self._saved_v_ratio is not None) else 0.74
                vr = max(0.45, min(0.85, vr))
                self.v_splitter.setSizes([int(total_h * vr), int(total_h * (1.0 - vr))])
        finally:
            self._restoring_splitters = False
        self._update_responsive_panels()

    def _update_responsive_panels(self, left_w=None, center_w=None, notes_w=None, win_w=None):
        if not hasattr(self, "tree") or not hasattr(self, "stats_label"):
            return
        lw = self.left_box.width() if left_w is None else left_w
        cw = self.center_box.width() if center_w is None else center_w
        nw = self.notes_box.width() if notes_w is None else notes_w
        ww = self.width() if win_w is None else win_w

        # Chapters Sidebar
        if lw > 0:
            if getattr(self, "_read_mode", False):
                self.left_hdr.setVisible(lw >= 120)
                self.tree.setHeaderHidden(True)
                self.tree.setColumnHidden(1, True)
                self.tree.setColumnHidden(2, True)
                if hasattr(self, "left_btn_bar"):
                    self.left_btn_bar.setVisible(False)
            else:
                is_uni = (self.app_mode == "uni")
                self.left_hdr.setVisible(lw >= 155)
                self.tree.setHeaderHidden(False)
                self.tree.setColumnHidden(2, lw < 245)
                self.tree.setColumnHidden(1, lw < 185)
                if hasattr(self, "left_btn_bar"):
                    self.left_btn_bar.setVisible(True)
                self.up_btn.setVisible(lw >= (310 if is_uni else 245))
                self.down_btn.setVisible(lw >= (310 if is_uni else 245))
                self.status_btn.setVisible(lw >= (250 if is_uni else 185))
                if is_uni:
                    self.new_ch_btn.setText("+ New" if lw < 215 else get_mode_cfg("uni")["new_btn"])
                    self.new_lec_btn.setText("+ Lec" if lw < 215 else "+ Lecture")

        # Editor Format Bar
        if cw > 0:
            med_c = cw < 720
            narrow_c = cw < 520
            self.split_btn.setVisible(not med_c)
            self.styles_cfg_btn.setVisible(not med_c)
            for ib in self.inline_btns[2:]:
                ib.setVisible(not med_c)
            for ab in self.align_btns.values():
                ab.setVisible(not narrow_c)
            self.fmt_sep1.setVisible(not narrow_c)
            if hasattr(self, "outline_btn"):
                self.outline_btn.setVisible(
                    cw >= 480
                    and self.tracker is not None
                    and not (getattr(self, "_read_mode", False) and self.app_mode == "wiki")
                )

        # Notes & Worldbuilding Pane
        if nw > 0:
            med_n = nw < 260
            narrow_n = nw < 215
            self.notes_hdr.setVisible(not med_n)
            self.chapter_note_lbl.setVisible(not med_n)
            self.reopen_tabs_btn.setText("+" if med_n else "+ Tabs")
            self.apa_src_btn.setVisible(not narrow_n)
            self.apa_sort_btn.setVisible(not narrow_n)

        # Bottom Status Bar
        if ww > 0:
            self.pause_btn.setVisible(ww >= 780)
            self.backup_btn.setVisible(ww >= 660)
            self.sprint_btn.setVisible(ww >= 540)
            if hasattr(self, "save_dot_lbl"):
                self.save_dot_lbl.setVisible(ww >= 700)
            if hasattr(self, "daily_goal_bar") and ww < 900:
                self.daily_goal_bar.setVisible(False)

        if self._timeline_widget is not None:
            self._timeline_widget.update_responsive_layout()

    def set_panel_location(self, panel, location):
        valid = {
            "chapters": ("left", "right", "companion"),
            "notes": ("left", "right", "bottom", "companion"),
            "timeline": ("bottom", "popout", "companion"),
        }
        if panel not in valid or location not in valid[panel]:
            return
        prev = self.panel_layout.get(panel)
        self.panel_layout[panel] = location
        if panel == "timeline":
            if location in ("bottom", "companion"):
                if self._timeline_dlg is not None:
                    self._timeline_dlg.close()
                    self._timeline_dlg = None
                self._show_timeline_dock = True
                self._apply_panel_layout(save=True)
                if location == "bottom" and self.tracker is not None and self._timeline_widget is not None:
                    self.bottom_tabs.setCurrentWidget(self._timeline_widget)
                self.show_toast("Story Timeline → Companion Window" if location == "companion" else "Story Timeline docked at bottom")
            else:
                self._show_timeline_dock = False
                self._apply_panel_layout(save=True)
                if prev != "popout" and self.tracker is not None:
                    self.open_story_timeline()
                self.show_toast("Story Timeline popped out")
            return
        if panel == "notes" and location == "bottom":
            self._show_notes_pane = True
        if location == "companion":
            if panel == "chapters":
                self._show_left_pane = True
            elif panel == "notes":
                self._show_notes_pane = True
        self._apply_panel_layout(save=True)
        label = "Companion Window (2nd Screen)" if location == "companion" else location.title()
        self.show_toast(f"Moved {panel.title()} panel → {label}")

    def swap_side_panels(self):
        ch_pos = self.panel_layout["chapters"]
        nt_pos = self.panel_layout["notes"]
        self.panel_layout["chapters"] = "right" if ch_pos == "left" else "left"
        if nt_pos in ("left", "right"):
            self.panel_layout["notes"] = "right" if nt_pos == "left" else "left"
        self._apply_panel_layout(save=True)
        self.show_toast("Swapped left & right panels")

    def reset_panel_layout(self):
        self.panel_layout = {"chapters": "left", "notes": "right", "timeline": "bottom"}
        self._show_left_pane = True
        self._show_notes_pane = True
        self._saved_splitter_ratios = None
        self._saved_v_ratio = None
        self._save_cfg({"splitter_ratios": None, "v_splitter_ratio": None})
        self._apply_panel_layout(save=True)
        self._apply_initial_splitter_sizes(use_saved=False)
        self.show_toast("Reset default panel layout")

    def _on_timeline_btn_toggled(self, checked):
        if self.panel_layout["timeline"] in ("bottom", "companion"):
            self.toggle_timeline_dock(checked)
        elif checked:
            self.open_story_timeline()
        elif self._timeline_dlg is not None:
            self._timeline_dlg.close()

    def toggle_timeline_dock(self, checked):
        self._show_timeline_dock = bool(checked)
        self._apply_panel_layout(save=True)
        if self._show_timeline_dock and self._timeline_widget is not None:
            self.bottom_tabs.setCurrentWidget(self._timeline_widget)

    def _collect_timeline_chapters(self):
        if not self.tracker:
            return []
        chapters = []
        root = self.tracker.root_folder
        for dp, dns, fns in os.walk(root):
            dns[:] = sorted([d for d in dns if not d.startswith(".")])
            for fn in sorted(fns):
                if fn.lower().endswith(".md") and not fn.startswith(".") and fn != "worldbuilding_notes.md":
                    rel = os.path.relpath(os.path.join(dp, fn), root)
                    if not self.tracker.is_ignored(rel):
                        chapters.append(rel)
        order_map = {p: i for i, p in enumerate(self.tracker.data.get("chapter_order", []))}
        chapters.sort(key=lambda r: (order_map.get(r, 999999), r))
        return chapters

    def _sync_timeline_chapters(self, chapters=None):
        ch_list = list(chapters) if chapters is not None else self._collect_timeline_chapters()
        if self._timeline_widget is not None:
            self._timeline_widget.set_chapters(ch_list)
        if self._timeline_dlg is not None:
            self._timeline_dlg.widget.set_chapters(ch_list)

    def _reload_timeline_note_tab(self):
        if self.tracker and "timeline" in self.note_editors:
            fp = os.path.join(self.tracker.root_folder, ".notes", "timeline.md")
            if os.path.isfile(fp):
                self._loading = True
                with open(fp, "r", encoding="utf-8", errors="replace") as f:
                    self.note_editors["timeline"].setPlainText(f.read())
                self._loading = False
        self.show_toast("Exported timeline to .notes/timeline.md")

    def _ensure_timeline_widget(self):
        if not self.tracker:
            return None
        root = self.tracker.root_folder
        if self._timeline_widget is None or self._timeline_widget.root_folder != root:
            if self._timeline_widget is not None:
                old_idx = self.bottom_tabs.indexOf(self._timeline_widget)
                if old_idx != -1:
                    self.bottom_tabs.removeTab(old_idx)
                self._timeline_widget.deleteLater()
            self._timeline_widget = TimelineWidget(
                self.bottom_tabs,
                root,
                chapters=self._collect_timeline_chapters(),
                on_jump_chapter=self._open_chapter_rel,
                theme=THEMES[self.current_theme],
                on_timeline_md_exported=self._reload_timeline_note_tab,
                on_toggle_dock=lambda: self.set_panel_location("timeline", "popout"),
                dock_mode="bottom",
                on_close=lambda: self.set_panel_location("timeline", "bottom") if self.panel_layout.get("timeline") == "companion" else self.toggle_timeline_dock(False),
            )
        return self._timeline_widget

    def _mount_bottom_timeline(self, select_tab=True):
        if not self.tracker:
            return
        tw = self._ensure_timeline_widget()
        if tw is None:
            return
        if self.bottom_tabs.indexOf(tw) == -1:
            self.bottom_tabs.insertTab(0, tw, "Story Timeline")
        if select_tab:
            self.bottom_tabs.setCurrentWidget(tw)

    def toggle_focus_mode(self, checked):
        self.focus_mode = checked
        if hasattr(self, "workspace_bar"):
            self.workspace_bar.setVisible(not self.focus_mode)
        self._apply_panel_layout(save=False)
        self.left_pane_btn.blockSignals(True)
        self.left_pane_btn.setChecked(not self.left_box.isHidden())
        self.left_pane_btn.blockSignals(False)
        self.notes_pane_btn.blockSignals(True)
        self.notes_pane_btn.setChecked(not self.notes_box.isHidden())
        self.notes_pane_btn.blockSignals(False)
        self._sync_pane_expand_bars()

