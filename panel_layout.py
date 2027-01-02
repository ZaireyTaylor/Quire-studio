import os

from dialogs import CompanionPanelsWindow, PANEL_LAYOUT_PRESETS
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
            fp = self._get_active_focus_preset() if self.focus_mode else None
            show_left = bool(fp.get("show_left_pane", False)) if fp is not None else self._show_left_pane
            self.left_box.setVisible(show_left)

        if nt_pos == "companion":
            self.notes_box.setVisible(True)
        elif nt_pos == "bottom":
            fp = self._get_active_focus_preset() if self.focus_mode else None
            show_notes_bot = bool(fp.get("show_notes_pane", False)) if fp is not None else self._show_notes_pane
            if show_notes_bot:
                self.bottom_tabs.addTab(self.notes_box, "Notes && Worldbuilding")
                self.notes_box.setVisible(True)
            else:
                self.notes_box.setVisible(False)
        else:
            fp = self._get_active_focus_preset() if self.focus_mode else None
            show_notes = bool(fp.get("show_notes_pane", False)) if fp is not None else self._show_notes_pane
            self.notes_box.setVisible(show_notes)

        if self.app_mode in TIMELINE_MODES:
            fp = self._get_active_focus_preset() if self.focus_mode else None
            show_tl = bool(fp.get("show_timeline_dock", False)) if fp is not None else self._show_timeline_dock
            if tl_pos == "bottom" and show_tl:
                if self.tracker is not None:
                    self._mount_bottom_timeline(select_tab=False)
            elif tl_pos == "companion" and show_tl and self.tracker is not None:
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

        show_bottom = self.bottom_tabs.count() > 0
        if self.focus_mode:
            fp = self._get_active_focus_preset()
            show_bottom = self.bottom_tabs.count() > 0 and bool(fp.get("show_notes_pane", False) or fp.get("show_timeline_dock", False))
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
            very_narrow_c = cw < 460
            narrow_c = cw < 500
            fmt_cfg = getattr(self, "format_bar_items", {})
            self.styles_cfg_btn.setVisible(not very_narrow_c and bool(fmt_cfg.get("styles_btn", True)) and not getattr(self, "_read_mode", False))
            for idx, ib in enumerate(self.inline_btns):
                if idx < 3:
                    ib.setVisible((not getattr(self, "_read_mode", False)) and bool(fmt_cfg.get("inline_basic", True)))
                else:
                    ib.setVisible((not narrow_c) and (not getattr(self, "_read_mode", False)) and bool(fmt_cfg.get("inline_blocks", True)))
            show_al = (not narrow_c) and (not getattr(self, "_read_mode", False)) and bool(fmt_cfg.get("alignment", False))
            for ab in self.align_btns.values():
                ab.setVisible(show_al)
            show_hd = (not getattr(self, "_read_mode", False)) and bool(fmt_cfg.get("headings", True))
            show_ib = (not getattr(self, "_read_mode", False)) and bool(fmt_cfg.get("inline_basic", True))
            show_bl = (not narrow_c) and (not getattr(self, "_read_mode", False)) and bool(fmt_cfg.get("inline_blocks", True))
            self.fmt_sep1.setVisible(show_hd and (show_al or show_ib or show_bl))
            self.fmt_sep2.setVisible(show_al and (show_ib or show_bl))
            if hasattr(self, "split_btn"):
                self.split_btn.setVisible(bool(fmt_cfg.get("split_btn", True)))
            if hasattr(self, "outline_btn"):
                self.outline_btn.setVisible(
                    cw >= 460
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
            self.sprint_btn.setVisible(ww >= 480)
            if hasattr(self, "save_dot_lbl"):
                self.save_dot_lbl.setVisible(ww >= 520)
            if hasattr(self, "daily_goal_bar") and ww < 900:
                self.daily_goal_bar.setVisible(False)

        if self._timeline_widget is not None:
            self._timeline_widget.update_responsive_layout()

    def apply_panel_layout_preset(self, preset_key):
        match = next(((lbl, lay) for k, lbl, lay in PANEL_LAYOUT_PRESETS if k == preset_key), None)
        if not match:
            return
        label, layout_dict = match
        self.panel_layout = dict(layout_dict)
        if preset_key == "companion":
            self._show_left_pane = True
            self._show_notes_pane = True
            self._show_timeline_dock = True
        elif preset_key == "wide":
            self._show_left_pane = True
            self._show_notes_pane = True
        else:
            self._show_left_pane = True
            self._show_notes_pane = True
        self._apply_panel_layout(save=True)
        self._apply_initial_splitter_sizes(use_saved=False)
        self.show_toast(f"Layout: {label}")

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

    def _get_active_focus_preset(self):
        presets = getattr(self, "focus_presets", None) or []
        active = getattr(self, "active_focus_preset", "")
        for p in presets:
            if p.get("name") == active:
                return p
        return presets[0] if presets else {
            "name": "Classic Focus",
            "theme": "",
            "show_left_pane": False,
            "show_notes_pane": False,
            "show_timeline_dock": False,
            "show_workspace_bar": False,
            "minimize_format_bar": False,
            "typewriter_mode": False,
            "dim_paragraphs": False,
            "calm_focus_bar": False,
            "delayed_spellcheck": False,
            "reading_width": 0,
            "fullscreen": False,
        }

    def _capture_pre_focus_state(self):
        return {
            "theme": self.current_theme,
            "typewriter_mode": bool(getattr(self, "typewriter_mode", False)),
            "dim_paragraphs": bool(getattr(self, "dim_paragraphs", False)),
            "calm_focus_bar": bool(getattr(self, "calm_focus_bar", False)),
            "delayed_spellcheck": bool(getattr(self, "delayed_spellcheck", False)),
            "format_bar_minimized": bool(getattr(self, "format_bar_minimized", False)),
            "editor_max_width": int(getattr(self, "editor_max_width", 760)),
            "was_fullscreen": bool(self.isFullScreen()),
        }

    def _apply_display_state_live(self, state):
        # Theme (never persist during Focus Mode)
        target_theme = state.get("theme", "")
        if target_theme and target_theme in THEMES and target_theme != self.current_theme:
            self.apply_theme(target_theme, save_pref=False)

        # Reading width (never persist during Focus Mode)
        rw = int(state.get("editor_max_width", 0) or 0)
        if rw > 0:
            w = max(520, min(1400, rw))
            self.editor_max_width = w
            if hasattr(self, "editor"):
                self.editor.setMaximumWidth(w)
                self.editor.setMinimumWidth(min(220, w))
            if hasattr(self, "preview_browser"):
                eff_w = max(w, 960) if (getattr(self, "_read_mode", False) and self.app_mode == "wiki") else w
                self.preview_browser.setMaximumWidth(eff_w)
                self.preview_browser.setMinimumWidth(min(220, eff_w))
            if hasattr(self, "editor_stack"):
                eff_w = max(w, 960) if (getattr(self, "_read_mode", False) and self.app_mode == "wiki") else w
                self.editor_stack.setMaximumWidth(eff_w)
                self.editor_stack.setMinimumWidth(min(220, eff_w))

        # Format bar minimized (save=False)
        if hasattr(self, "set_format_bar_minimized"):
            self.set_format_bar_minimized(bool(state.get("format_bar_minimized", False)), save=False)

        # Typewriter scrolling (live, no save_cfg)
        self.typewriter_mode = bool(state.get("typewriter_mode", False))
        if hasattr(self, "typewriter_act"):
            self.typewriter_act.blockSignals(True)
            self.typewriter_act.setChecked(self.typewriter_mode)
            self.typewriter_act.blockSignals(False)
        if hasattr(self, "_update_typewriter_margins"):
            self._update_typewriter_margins()
        if self.typewriter_mode and hasattr(self, "_apply_typewriter_scroll"):
            self._apply_typewriter_scroll()

        # Dim paragraphs (live, no save_cfg)
        self.dim_paragraphs = bool(state.get("dim_paragraphs", False))
        if hasattr(self, "dim_para_act"):
            self.dim_para_act.blockSignals(True)
            self.dim_para_act.setChecked(self.dim_paragraphs)
            self.dim_para_act.blockSignals(False)
        if hasattr(self, "_apply_paragraph_dimming"):
            self._apply_paragraph_dimming()

        # Calm focus bar (live, no save_cfg)
        self.calm_focus_bar = bool(state.get("calm_focus_bar", False))
        if hasattr(self, "calm_focus_bar_act"):
            self.calm_focus_bar_act.blockSignals(True)
            self.calm_focus_bar_act.setChecked(self.calm_focus_bar)
            self.calm_focus_bar_act.blockSignals(False)

        # Delayed spellcheck (live, no save_cfg)
        self.delayed_spellcheck = bool(state.get("delayed_spellcheck", False))
        if hasattr(self, "delayed_spell_act"):
            self.delayed_spell_act.blockSignals(True)
            self.delayed_spell_act.setChecked(self.delayed_spellcheck)
            self.delayed_spell_act.blockSignals(False)
        if hasattr(self, "highlighter"):
            self.highlighter.delayed_mode = self.delayed_spellcheck
            self.highlighter.active_block_num = (
                self.editor.textCursor().blockNumber() if self.delayed_spellcheck else -1
            )
            if hasattr(self, "editor"):
                prev_loading = self._loading
                self._loading = True
                try:
                    self.highlighter.rehighlightBlock(self.editor.textCursor().block())
                finally:
                    self._loading = prev_loading

        # Fullscreen toggle
        want_fs = bool(state.get("fullscreen", state.get("was_fullscreen", False)))
        if hasattr(self, "fullscreen_act"):
            self.fullscreen_act.blockSignals(True)
            self.fullscreen_act.setChecked(want_fs)
            self.fullscreen_act.blockSignals(False)
        if want_fs and not self.isFullScreen():
            self.showFullScreen()
        elif not want_fs and self.isFullScreen():
            self.showNormal()

    def _apply_focus_preset_live(self, preset):
        base = self._pre_focus_state or self._capture_pre_focus_state()
        eff = {
            "theme": preset.get("theme") or base["theme"],
            "editor_max_width": int(preset.get("reading_width", 0) or 0) or base["editor_max_width"],
            "format_bar_minimized": bool(preset.get("minimize_format_bar", False)),
            "typewriter_mode": bool(preset.get("typewriter_mode", False)),
            "dim_paragraphs": bool(preset.get("dim_paragraphs", False)),
            "calm_focus_bar": bool(preset.get("calm_focus_bar", False)),
            "delayed_spellcheck": bool(preset.get("delayed_spellcheck", False)),
            "fullscreen": bool(preset.get("fullscreen", False)) or base["was_fullscreen"],
        }
        self._apply_display_state_live(eff)
        if hasattr(self, "workspace_bar"):
            self.workspace_bar.setVisible(bool(preset.get("show_workspace_bar", False)))
        self._apply_panel_layout(save=False)

    def select_focus_preset(self, name, apply_if_active=True):
        if not any(p.get("name") == name for p in getattr(self, "focus_presets", [])):
            return
        self.active_focus_preset = name
        self._save_cfg({"active_focus_preset": name})
        if hasattr(self, "_rebuild_focus_presets_menu"):
            self._rebuild_focus_presets_menu()
        if apply_if_active and self.focus_mode:
            if self._pre_focus_state is None:
                self._pre_focus_state = self._capture_pre_focus_state()
            self._apply_focus_preset_live(self._get_active_focus_preset())
            if getattr(self, "spotify_bar", None) is not None:
                self.spotify_bar.set_compact_mode(True)
            if hasattr(self, "refresh_bottom_bar"):
                self.refresh_bottom_bar()
            self._sync_pane_expand_bars()
        if hasattr(self, "show_toast"):
            self.show_toast(f"Focus preset: {name}")

    def toggle_focus_mode(self, checked):
        self.focus_mode = bool(checked)
        if hasattr(self, "focus_act"):
            self.focus_act.blockSignals(True)
            self.focus_act.setChecked(self.focus_mode)
            self.focus_act.blockSignals(False)
        if self.focus_mode:
            if self._pre_focus_state is None:
                self._pre_focus_state = self._capture_pre_focus_state()
            self._apply_focus_preset_live(self._get_active_focus_preset())
        else:
            if self._pre_focus_state is not None:
                prev = self._pre_focus_state
                self._pre_focus_state = None
                self._apply_display_state_live(prev)
            if hasattr(self, "workspace_bar"):
                self.workspace_bar.setVisible(True)
            self._apply_panel_layout(save=False)
        self.left_pane_btn.blockSignals(True)
        self.left_pane_btn.setChecked(not self.left_box.isHidden())
        self.left_pane_btn.blockSignals(False)
        self.notes_pane_btn.blockSignals(True)
        self.notes_pane_btn.setChecked(not self.notes_box.isHidden())
        self.notes_pane_btn.blockSignals(False)
        if getattr(self, "spotify_bar", None) is not None:
            self.spotify_bar.set_compact_mode(bool(self.focus_mode))
        if hasattr(self, "refresh_bottom_bar"):
            self.refresh_bottom_bar()
        self._sync_pane_expand_bars()

