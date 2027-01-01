from tests._base import *
from tests._base import _APP


class TestUIModes(QuireWindowTestCase):
    def test_campaign_and_journal_modes(self):
        win = quire_main.QuireWindow()
        with tempfile.TemporaryDirectory() as camp_dir, tempfile.TemporaryDirectory() as jour_dir:
            # TTRPG Campaign mode
            win.switch_mode("campaign")
            os.makedirs(os.path.join(camp_dir, "Arc 1"))
            with open(os.path.join(camp_dir, "Arc 1", "Session 1.md"), "w", encoding="utf-8") as f:
                f.write("# Session 1\n\nThe tavern burns.\n")
            win.open_project(camp_dir)
            self.assertEqual(win.notes_tabs.tabText(win.notes_tabs.indexOf(win.chapter_note_tab)), "Session Notes")
            self.assertEqual(win.notes_tabs.tabText(win.notes_tabs.indexOf(win.world_tab)), "Campaign Lore")
            self.assertEqual(win.world_tabs.tabText(0), "NPCs")
            win._open_chapter_rel("Arc 1/Session 1.md")
            self.assertEqual(win.tracker.get_status("Arc 1/Session 1.md"), "Prepping")
            self.assertIn("Session:", win.stats_label.text())
            self.assertIn("Campaign:", win.stats_label.text())
            self.assertNotIn("/100,000", win.stats_label.text())
            # Campaign toolkit, strip, GM secret export stripping, wiki-links, image viewer & random tables
            self.assertFalse(win.campaign_strip.isHidden())
            self.assertTrue(win.campaign_menu.menuAction().isVisible())
            win._step_campaign_day(1)
            self.assertIn("Day 2", win.cal_date_edit.text())

            d_res = ttrpg_tools.roll_dice("1d20+5")
            self.assertTrue(6 <= d_res["total"] <= 25)
            d_adv = ttrpg_tools.roll_dice("2d20kh1")
            self.assertEqual(len(d_adv["rolls"]), 2)
            self.assertEqual(d_adv["total"], max(d_adv["rolls"]))
            d_dis = ttrpg_tools.roll_dice("2d20kl1")
            self.assertEqual(d_dis["total"], min(d_dis["rolls"]))
            d_pct = ttrpg_tools.roll_dice("1d100")
            self.assertTrue(1 <= d_pct["total"] <= 100)
            d_pool = ttrpg_tools.roll_dice("4d6kh3")
            self.assertEqual(len(d_pool["rolls"]), 4)
            import random as _rand
            d_exp = ttrpg_tools.roll_dice("1d10!", rng=_rand.Random(7))
            self.assertGreaterEqual(d_exp["total"], 1)

            tbls = ttrpg_tools.extract_rollable_tables("## Rumours\n- King is ill\n- Dragon seen\n")
            self.assertEqual(len(tbls), 1)
            self.assertEqual(len(tbls[0][1]), 2)

            gm_dlg = ttrpg_tools.CampaignToolsDialog(win, camp_dir, get_active_text=lambda: "## Rumours\n- A\n- B\n")
            gm_dlg.add_combatant("Goblin", init=12, hp=7, ac=13)
            gm_dlg.add_combatant("Knight", init=18, hp=30, ac=17)
            gm_dlg.sort_initiative()
            self.assertEqual(gm_dlg.data["combatants"][0]["name"], "Knight")
            gm_dlg.next_turn()
            gm_dlg.next_turn()
            self.assertEqual(gm_dlg.data["round"], 2)
            gm_dlg.add_party_member("Lyra")
            gm_dlg.add_clock("Alarm", segments=4)
            gm_dlg.close()

            gm_txt = "Meet [[Lyra]] at dawn.\n[[GM: Secret DC 15 trap!]]\n[[SECRET: Hidden traitor]]\n"
            self.assertNotIn("Secret DC 15", formatting.strip_gm_blocks(gm_txt))
            self.assertIn("Meet Lyra at dawn.", formatting.strip_inline_markers(formatting.strip_gm_blocks(gm_txt)))
            with open(os.path.join(camp_dir, "Arc 1", "Lyra.md"), "w", encoding="utf-8") as f:
                f.write("# Lyra\nScout.")
            with open(os.path.join(camp_dir, "Arc 1", "Session 1.md"), "w", encoding="utf-8") as f:
                f.write(gm_txt)
            handout_md = exporter.compile_export_markdown(camp_dir, scope="chapter", chapter_rel="Arc 1/Session 1.md", strip_gm=True)
            self.assertNotIn("Secret DC 15", handout_md)
            self.assertIn("Meet Lyra at dawn.", handout_md)

            self.assertTrue(win._open_wiki_link("Lyra"))
            self.assertIn("Scout.", win.ref_viewer.toPlainText())
            # Map / handout image viewer inside Split Reference pane
            map_p = os.path.join(camp_dir, "Arc 1", "map.svg")
            with open(map_p, "w", encoding="utf-8") as f:
                f.write('<svg xmlns="http://www.w3.org/2000/svg" width="80" height="80"><rect width="80" height="80" fill="#446688"/></svg>')
            win._refresh_ref_combo()
            win.ref_combo.setCurrentIndex(win.ref_combo.findData("Arc 1/map.svg"))
            self.assertIs(win.ref_stack.currentWidget(), win.ref_img_wrap)
            self.assertIsNotNone(win._ref_image_pixmap)

            # First-run modes dialog & filtering
            fr_dlg = quire_main.FirstRunModesDialog(win, ["book", "campaign"])
            self.assertEqual(fr_dlg.get_selected_modes(), ["book", "campaign"])
            fr_dlg.close()
            win._apply_enabled_modes(["book", "campaign"], save=False)
            self.assertFalse(win.mode_actions["uni"].isVisible())
            self.assertTrue(win.mode_actions["campaign"].isVisible())
            self.assertFalse(win._welcome_mode_btns["journal"].isVisible())
            win._apply_enabled_modes(list(quire_main.MODE_ORDER), save=False)

            # Daily Journal mode + one-click Today's Entry
            win.switch_mode("journal")
            win.open_project(jour_dir)
            self.assertEqual(win.new_ch_btn.text(), "+ Today")
            self.assertEqual(win.notes_tabs.tabText(win.notes_tabs.indexOf(win.chapter_note_tab)), "Entry Notes")
            self.assertEqual(win.notes_tabs.tabText(win.notes_tabs.indexOf(win.world_tab)), "Commonplace")
            win.create_new_chapter()
            today = datetime.date.today()
            expected_rel = os.path.join(today.strftime("%Y-%m"), f"{today.isoformat()}.md")
            self.assertEqual(win.current_rel_path, expected_rel)
            self.assertTrue(os.path.isfile(os.path.join(jour_dir, expected_rel)))
            self.assertEqual(win.tracker.get_status(expected_rel), "Reflection")
            self.assertIn("Streak:", win.stats_label.text())

            # Verify all 11 modes have guides, SVG icons, metrics helpers & clean switching
            import modes as _modes
            self.assertEqual(len(_modes.MODE_ORDER), 11)
            for m_id in _modes.MODE_ORDER:
                self.assertIn(m_id, _modes.MODE_GUIDES)
                self.assertGreater(len(_modes.MODE_GUIDES[m_id]), 80)
                ic_fp = quire_main._asset_path(f"mode_{m_id}.svg")
                self.assertTrue(os.path.isfile(ic_fp), f"Missing icon for {m_id}")
                self.assertFalse(quire_main.QIcon(ic_fp).pixmap(32, 32).isNull())
                win.switch_mode(m_id)
                self.assertEqual(win.app_mode, m_id)
                self.assertLessEqual(win.minimumSizeHint().width(), 680)
            win.switch_mode("journal")
            self.assertGreater(_modes.estimate_syllables("hello beautiful world"), 5)
            self.assertGreater(_modes.flesch_kincaid_grade("Simple words make clear sentences. Short writing reads easily."), 0.0)
            ns = _modes.count_narrative_stats("HERO: Go!\n[[CHOICE: Run]]\n[[CHOICE: Stay]]\n")
            self.assertEqual(ns, {"choices": 2, "dialogue_lines": 1})
            with open(os.path.join(jour_dir, "target.md"), "w", encoding="utf-8") as f:
                f.write("# Target\n")
            with open(os.path.join(jour_dir, "linker.md"), "w", encoding="utf-8") as f:
                f.write("See [[target]].\nNotes about #worldbuilding and #draft-1.\n")
            self.assertEqual(_modes.count_backlinks(jour_dir, "target.md"), 1)

            # Option 2 shared tools: BibTeX parser, Backlinks & #Tags browser, Submissions, Syllables, Clean HTML, Dialogue CSV
            bib = (
                "@article{smith2024,\n"
                "  author = {Smith, Jane and Doe, John},\n"
                "  title = {Harbour Light},\n"
                "  journal = {NZ Review},\n"
                "  year = {2024},\n"
                "  volume = {12},\n"
                "  number = {3},\n"
                "  pages = {10--25},\n"
                "  doi = {10.1000/xyz}\n"
                "}\n"
            )
            bib_entries = studio_tools.parse_bibtex_entries(bib)
            self.assertEqual(len(bib_entries), 1)
            self.assertEqual(bib_entries[0]["author"], "Smith, Jane; Doe, John")
            self.assertEqual(bib_entries[0]["pages"], "10-25")

            bl_hits = studio_tools.find_backlinks(jour_dir, "target.md")
            self.assertEqual(len(bl_hits), 1)
            self.assertEqual(bl_hits[0][0], "linker.md")
            tag_map = studio_tools.collect_project_tags(jour_dir)
            self.assertIn("#worldbuilding", tag_map)
            self.assertIn("#draft-1", tag_map)
            bt_dlg = studio_tools.BacklinksTagsDialog(win, jour_dir, "target.md")
            self.assertEqual(bt_dlg.bl_tbl.rowCount(), 1)
            bt_dlg.close()

            sub_dlg = studio_tools.SubmissionsDialog(win, jour_dir, default_story="Story A")
            sub_dlg.add_entry(market="Apex")
            sub_dlg.close()
            self.assertEqual(studio_tools.load_submissions(jour_dir)[0]["market"], "Apex")

            syl_dlg = studio_tools.SyllableBreakdownDialog(win, "Hello world\nGentle rain")
            syl_dlg.close()

            win.editor.setPlainText("# Post\nHello **world** [[TODO: trim]].\n")
            html_out = win.copy_as_clean_html()
            self.assertIn("Post", html_out)
            self.assertNotIn("[[TODO", html_out)

            with open(os.path.join(jour_dir, "scene.md"), "w", encoding="utf-8") as f:
                f.write("HERO: Ready?\nVILLAIN: Never!\n")
            csv_p = os.path.join(jour_dir, "dialogue.csv")
            win.open_project(jour_dir)
            win.export_narrative_dialogue_csv(output_path=csv_p)
            with open(csv_p, "r", encoding="utf-8") as f:
                csv_txt = f.read()
            self.assertIn("HERO,Ready?", csv_txt)
            self.assertIn("VILLAIN,Never!", csv_txt)
            self.assertLessEqual(win.minimumSizeHint().width(), 680)

            # Decluttered 5-menu bar, mode-aware visibility & unified PreferencesDialog
            self.assertEqual(len(win.menuBar().actions()), 5)
            self.assertFalse(win.academic_menu.menuAction().isVisible())
            self.assertFalse(win.act_assign_meta.isVisible())
            self.assertFalse(win.act_timeline.isVisible())
            win.switch_mode("uni")
            self.assertTrue(win.academic_menu.menuAction().isVisible())
            self.assertTrue(win.act_assign_meta.isVisible())
            self.assertFalse(win.act_timeline.isVisible())
            win.switch_mode("book")
            self.assertFalse(win.academic_menu.menuAction().isVisible())
            self.assertTrue(win.act_timeline.isVisible())
            prefs = quire_main.PreferencesDialog(win)
            pvals = prefs.get_values()
            self.assertIn("theme", pvals)
            self.assertIn("shortcuts", pvals)
            self.assertIn("panel_layout", pvals)
            prefs.close()
            win.close()

    def test_public_edition_isolation_and_generic_cover(self):
        pub = edition.get_edition_profile("public")
        per = edition.get_edition_profile("personal")
        self.assertEqual(pub["app_name"], "Quire Studio")
        self.assertEqual(per["app_name"], "Quire Personal")
        self.assertEqual(per["binary_name"], "QuirePersonal")
        self.assertEqual(per["widget_binary_name"], "QuirePersonalWidget")
        self.assertEqual(per["widget_header"], "QUIRE PERSONAL")
        self.assertEqual(per["cfg_filename"], "quire.json")
        self.assertEqual(per["dict_filename"], "quire_dict.json")
        self.assertTrue(modes.MODES["book"]["window_title"].startswith(edition.PROFILE["app_name"]))
        self.assertEqual(pub["cfg_filename"], "quire-studio.json")
        self.assertEqual(pub["dict_filename"], "quire-studio_dict.json")
        self.assertNotEqual(pub["cfg_filename"], per["cfg_filename"])
        self.assertNotEqual(pub["dict_filename"], per["dict_filename"])
        for k, v in pub.items():
            if isinstance(v, str):
                low = v.lower()
                for forbidden in ("massey", "cachyos", "bazzite", "gdrive:"):
                    self.assertNotIn(forbidden, low, f"Personal term {forbidden!r} leaked in public[{k}]")
        # Generic institution cover generation & stripping
        cov = exporter._build_massey_cover("Essay 1", 1200, {"institution": "Example University", "name": "Alex"}, "\n")
        self.assertTrue(cov.startswith("# EXAMPLE UNIVERSITY"))
        full_doc = cov + "\n\n\\pagebreak\n\nOne two three four."
        self.assertEqual(tracker.count_words(full_doc, exclude_cover=True), 4)
        # Blank institution omits the university heading cleanly
        cov_blank = exporter._build_massey_cover("Essay 1", 1200, {"institution": "", "name": "Alex"}, "\n")
        self.assertNotIn("MASSEY", cov_blank.upper())
        # Subprocess check confirms QUIRE_EDITION=public isolates config, dict, and window titles
        env = dict(os.environ, QUIRE_EDITION="public", QT_QPA_PLATFORM="offscreen")
        out = subprocess.check_output(
            [
                sys.executable, "-B", "-c",
                "import json, main, modes, checker, themes, antigrav_bridge; print(json.dumps({"
                "'cfg': main.CFG_PATH, "
                "'dict': checker._CUSTOM_DICT_PATH, "
                "'uni': modes.MODES['uni']['window_title'], "
                "'themes': list(themes.THEMES.keys()), "
                "'presets': list(antigrav_bridge.REVIEW_PRESETS.keys())"
                "}))",
            ],
            env=env, text=True,
        )
        import json as _json
        info = _json.loads(out)
        self.assertTrue(info["cfg"].endswith("quire-studio.json"))
        self.assertTrue(info["dict"].endswith("quire-studio_dict.json"))
        # Verify legacy config migration copies scriptorium.json -> quire.json once without clobbering
        with tempfile.TemporaryDirectory() as td_home:
            cfg_dir = os.path.join(td_home, ".config")
            os.makedirs(cfg_dir, exist_ok=True)
            leg = os.path.join(cfg_dir, "scriptorium.json")
            dst = os.path.join(cfg_dir, "quire.json")
            with open(leg, "w", encoding="utf-8") as f:
                f.write('{"theme": "Warm Sepia"}')
            with patch.dict(os.environ, {"HOME": td_home, "XDG_CONFIG_HOME": ""}):
                self.assertTrue(edition.migrate_legacy_config_file(dst, "scriptorium.json"))
                self.assertTrue(os.path.isfile(dst))
                self.assertFalse(edition.migrate_legacy_config_file(dst, "scriptorium.json"))
        # Verify all bundled SVG assets exist and render as non-null pixmaps
        for fname in (
            "quire.svg", "quire-studio.svg",
            "mode_book.svg", "mode_uni.svg", "mode_campaign.svg", "mode_journal.svg",
        ):
            fp = quire_main._asset_path(fname)
            self.assertTrue(os.path.isfile(fp), f"Missing asset: {fp}")
            pm = quire_main.QIcon(fp).pixmap(64, 64)
            self.assertFalse(pm.isNull(), f"SVG failed to render: {fname}")

        self.assertTrue(info["uni"].startswith("Quire Studio"))
        self.assertNotIn("Massey", info["uni"])
        self.assertNotIn("Sardinia Parchment (Light)", info["themes"])
        self.assertNotIn("Arborea Night (Dark)", info["themes"])
        self.assertNotIn("Sardinia 1347 Craft & Continuity Audit", info["presets"])

        # Diagnostic regression checks: atomic writes, uppercase .MD, rclone --filter rules
        with tempfile.TemporaryDirectory() as td:
            jpath = os.path.join(td, "state.json")
            tpath = os.path.join(td, "note.txt")
            edition.atomic_write_json(jpath, {"ok": True, "text": "Kia ora — māori"})
            edition.atomic_write_text(tpath, "Line one\nLine two\n")
            with open(jpath, "r", encoding="utf-8") as f:
                self.assertEqual(_json.load(f), {"ok": True, "text": "Kia ora — māori"})
            with open(tpath, "r", encoding="utf-8") as f:
                self.assertEqual(f.read(), "Line one\nLine two\n")
            self.assertFalse(any(fn.endswith(".tmp") for fn in os.listdir(td)))

            arc = os.path.join(td, "Arc 1")
            os.makedirs(arc, exist_ok=True)
            with open(os.path.join(arc, "UPPER.MD"), "w", encoding="utf-8") as f:
                f.write("Uppercase markdown body.\n")
            _t, docs = antigrav_bridge.collect_scope_documents(td, scope="book")
            self.assertTrue(any(rel.endswith("UPPER.MD") for rel, _ in docs))
            compiled = exporter.compile_export_markdown(td, scope="book")
            self.assertIn("Uppercase markdown body.", compiled)

        self.assertIn("--filter", backup.RCLONE_FILTER_ARGS)
        self.assertNotIn("--include", backup.RCLONE_FILTER_ARGS)
        self.assertNotIn("--exclude", backup.RCLONE_FILTER_ARGS)

    @unittest.skipIf(edition.IS_PUBLIC, "personal edition only")
    def test_sardinia_personal_touches(self):
        # Personal overlay loads optional private themes, presets, and dictionary terms locally
        overlay = edition.load_personal_overlay()
        self.assertIsInstance(overlay, dict)
        for tname in (overlay.get("themes") or {}):
            self.assertIn(tname, themes.THEMES)
        for pname in (overlay.get("review_presets") or {}):
            self.assertIn(pname, antigrav_bridge.REVIEW_PRESETS)

        if checker._SPELL is not None:
            for w in list(overlay.get("personal_words") or ())[:5]:
                self.assertIn(w.lower(), checker._SPELL)

        # Craft Guide mechanical checks catch common dialogue & punctuation issues
        sample = (
            '"Mara, come here", her mother called.\n'
            '"Two days should be enough..." He said idly.\n'
            'Still avoiding that gaze she replied. "Yes, Mother."\n'
            'Sailors swarmed across the rigging , worried.\n'
            'The log book in his hand. his eyeglasses pinched.\n'
        )
        g_issues = checker.check_grammar(sample, academic_mode=False)
        joined = "\n".join(g_issues)
        self.assertIn("Comma outside quote", joined)
        self.assertIn("Capitalized dialogue tag", joined)
        self.assertIn("Period before quote after speech verb", joined)
        self.assertIn("Stray space before punctuation", joined)
        self.assertIn("Lowercase start after period", joined)

        # Sibling vault discovery, Character Card hex swatches & Split View wiki-link opening
        with tempfile.TemporaryDirectory() as parent_td:
            ch_dir = os.path.join(parent_td, "Chapters")
            chars_dir = os.path.join(parent_td, "Characters")
            notes_dir = os.path.join(parent_td, "Assorted notes")
            img_dir = os.path.join(parent_td, "Images")
            for d in (ch_dir, chars_dir, notes_dir, img_dir):
                os.makedirs(d, exist_ok=True)
            char_md = (
                "---\n"
                "title: Mara Vance\n"
                "Skin colour: 'Olive, 7D7F2E'\n"
                "Eye colour: 'Amber, e68600'\n"
                "race: 'Forest Kin'\n"
                "Proficiency: 'Herbalism'\n"
                "Birthplace: 'Oakhaven'\n"
                "---\n"
                "## Abilities\n+ Healing herbs\n"
            )
            char_fp = os.path.join(chars_dir, "Mara Vance.md")
            with open(char_fp, "w", encoding="utf-8") as f:
                f.write(char_md)
            with open(os.path.join(notes_dir, "Zorvath.md"), "w", encoding="utf-8") as f:
                f.write("# Zorvath\nAncient lore.\n")
            vdirs = studio_tools.discover_sibling_vault_dirs(ch_dir)
            self.assertEqual(set(vdirs.keys()), {"Characters", "Assorted notes", "Images"})
            theme_sample = next(iter(themes.THEMES.values()))
            card_html = studio_tools.render_character_card_html(char_md, char_fp, [img_dir], theme_sample)
            self.assertIsNotNone(card_html)
            self.assertIn("#7D7F2E", card_html)
            self.assertIn("#e68600", card_html)
            self.assertIn("Mara Vance", card_html)
            learned = checker.load_project_lore_words(ch_dir)
            self.assertGreater(learned, 0)
            if checker._SPELL is not None:
                self.assertIn("zorvath", checker._SPELL)

            # Ctrl+Click wiki-link resolves sibling ../Characters/Mara Vance.md into Split View
            win = quire_main.QuireWindow(ch_dir)
            self.assertTrue(win._open_wiki_link("Mara Vance"))
            self.assertIn("Mara Vance", win.ref_viewer.toPlainText())
            self.assertIn("#7d7f2e", win.ref_viewer.toHtml().lower())

            # Optional local map module (untracked personal extension)
            import importlib.util
            if importlib.util.find_spec("sardinia_map") is not None:
                import sardinia_map
                self.assertEqual(sardinia_map.match_location_name("Porto torres, home"), "Porto Torres")
                self.assertEqual(sardinia_map.match_location_name("Olbia"), "Terranova")
                tl_data = {
                    "characters": [
                        {"id": "c1", "name": "Mara", "color": "#89b4fa"},
                        {"id": "c2", "name": "Elena", "color": "#a6e3a1"},
                    ],
                    "points": [
                        {"id": "p1", "time_label": "Nov 1347", "title": "", "chapters": [], "locations": {}, "notes": "Event in Cagliari and Oristano."},
                        {"id": "p2", "time_label": "Dec 1347", "title": "", "chapters": ["Arc 1/Prologue.md"], "locations": {"c1": "Porto torres, home", "c2": "Oristano"}, "notes": ""},
                        {"id": "p3", "time_label": "Feb 1348", "title": "", "chapters": [], "locations": {"c1": "Fordongianus"}, "notes": "Travel from Fordongianus to Oristano."},
                    ],
                }
                st0 = sardinia_map.compute_map_state_at_timepoint(tl_data, 0)
                self.assertEqual(st0["event_cities"], {"Cagliari", "Oristano"})
                st2 = sardinia_map.compute_map_state_at_timepoint(tl_data, 2)
                self.assertEqual(st2["char_positions"]["c1"]["city"], "Fordongianus")
                self.assertEqual(st2["routes"]["c1"], ["Porto Torres", "Fordongianus"])
                self.assertEqual(st2["char_positions"]["c2"]["city"], "Oristano")
                self.assertTrue(st2["char_positions"]["c2"]["carried_forward"])

                timeline_view.save_story_timeline(ch_dir, tl_data)
                mdlg = sardinia_map.SardiniaMapDialog(None, ch_dir)
                mdlg.set_timepoint_index(2)
                mdlg._on_city_selected("Cagliari")
                mdlg.assign_char_cb.setCurrentIndex(0)
                mdlg.assign_selected_character_here()
                updated_tl = timeline_view.load_story_timeline(ch_dir)
                self.assertEqual(updated_tl["points"][2]["locations"]["c1"], "Cagliari")

                parsed_r1 = sardinia_map.parse_location_entry("On road: Porto Torres -> Oristano (60%)")
                self.assertEqual(parsed_r1, {"kind": "road", "from_city": "Porto Torres", "to_city": "Oristano", "progress": 0.6})
                parsed_r2 = sardinia_map.parse_location_entry("Between Porto Torres and Fordongianus")
                self.assertEqual(parsed_r2, {"kind": "road", "from_city": "Porto Torres", "to_city": "Fordongianus", "progress": 0.5})
                wps = sardinia_map.find_road_waypoints("Porto Torres", "Oristano")
                pt_xy = sardinia_map.interpolate_road_point(wps, 0.5)
                self.assertIsNotNone(pt_xy)
                self.assertTrue(0.0 < pt_xy[0] < 1.0 and 0.0 < pt_xy[1] < 1.0)
                mdlg.road_from_cb.setCurrentText("Porto Torres")
                mdlg.road_to_cb.setCurrentText("Oristano")
                mdlg.road_progress_slider.setValue(65)
                mdlg.assign_selected_character_on_road()
                road_tl = timeline_view.load_story_timeline(ch_dir)
                self.assertEqual(road_tl["points"][2]["locations"]["c1"], "On road: Porto Torres -> Oristano (65%)")
                self.assertEqual(mdlg._cur_state["char_positions"]["c1"]["kind"], "road")

                est = sardinia_map.estimate_road_travel(wps)
                self.assertGreater(est["km"], 60)
                self.assertIn("foot", est["summary"])
                self.assertIn("horse", est["summary"])
                mdlg.toggle_play(True)
                self.assertTrue(mdlg.play_btn.isChecked())
                mdlg.toggle_play(False)
                self.assertFalse(mdlg.play_btn.isChecked())
                mdlg.close()
                st_saved = sardinia_map.load_map_state(ch_dir)
                self.assertEqual(st_saved.get("last_timepoint"), 2)

                win.toggle_sardinia_map_companion(True)
                self.assertTrue(win._map_in_companion)
                self.assertIsNotNone(win._companion_win)
                self.assertFalse(win._companion_win.isHidden())
                win.dock_all_companion_panels()
                self.assertFalse(win._map_in_companion)

            # Active workspace tab dirty dot & quick select_workspace_tab
            with open(os.path.join(ch_dir, "ch_qol.md"), "w", encoding="utf-8") as f:
                f.write("Hello world\n")
            win.reload_tree()
            win._open_chapter_rel("ch_qol.md")
            win.is_dirty = True
            win._update_window_title()
            self.assertTrue(win.workspace_tabs.tabText(win._active_tab_idx).startswith("● "))
            win.is_dirty = False
            win._update_window_title()
            self.assertFalse(win.workspace_tabs.tabText(win._active_tab_idx).startswith("● "))

            # Editor selection wrapping: pressing '[' twice wraps [[world]]
            from PySide6.QtCore import Qt
            from PySide6.QtGui import QKeyEvent
            win.editor.setPlainText("Hello world")
            cur = win.editor.textCursor()
            cur.setPosition(6)
            cur.setPosition(11, QTextCursor.KeepAnchor)
            win.editor.setTextCursor(cur)
            ev = QKeyEvent(QKeyEvent.KeyPress, Qt.Key_BracketLeft, Qt.NoModifier, "[")
            win.eventFilter(win.editor, ev)
            win.eventFilter(win.editor, ev)
            self.assertEqual(win.editor.toPlainText(), "Hello [[world]]")

            # Jump to last edit & Ctrl+K wiki-link candidates
            win._last_edit_pos = ("ch_qol.md", 1, 5)
            win.jump_to_last_edit()
            self.assertEqual(win.editor.textCursor().positionInBlock(), 5)
            wl_names = [n for n, _k in win._collect_wikilink_candidates()]
            self.assertIn("Mara Vance", wl_names)
            self.assertIn("ch_qol", wl_names)

            # University mode due-date countdown pill in column 0
            win.switch_mode("uni")
            win.open_project(ch_dir)
            win.tracker.set_due_date("ch_qol.md", datetime.date.today().isoformat())
            win.reload_tree()
            found_due_pill = False
            for i in range(win.tree.topLevelItemCount()):
                if "[DUE]" in win.tree.topLevelItem(i).text(0):
                    found_due_pill = True
                    break
            self.assertTrue(found_due_pill)
            win.switch_mode("book")
            win.close()

    def test_corkboard_outline_preview_search_and_updater(self):
        import io
        import tarfile
        import formatting
        import studio_tools
        import updater

        # Updater version parsing, API URL & safe tar extraction
        self.assertEqual(updater.parse_semver("v1.2.10"), (1, 2, 10))
        self.assertTrue(updater.is_newer_version("v1.3.0", "1.2.9"))
        self.assertFalse(updater.is_newer_version("1.2.0", "1.2.0"))
        self.assertEqual(
            updater.github_latest_release_api_url("https://github.com/ZaireyTaylor/Scriptorium.git"),
            "https://api.github.com/repos/ZaireyTaylor/Scriptorium/releases/latest",
        )
        with tempfile.TemporaryDirectory() as td:
            good_tgz = os.path.join(td, "good.tar.gz")
            with tarfile.open(good_tgz, "w:gz") as tf:
                data = b"#!/bin/sh\necho ok\n"
                ti = tarfile.TarInfo("QuireStudio/QuireStudio")
                ti.size = len(data)
                tf.addfile(ti, io.BytesIO(data))
            extracted = updater.safe_extract_tar_gz(good_tgz, os.path.join(td, "out"), expected_binary="QuireStudio")
            self.assertTrue(os.path.isfile(os.path.join(extracted, "QuireStudio")))

            bad_tgz = os.path.join(td, "bad.tar.gz")
            with tarfile.open(bad_tgz, "w:gz") as tf:
                data = b"evil"
                ti = tarfile.TarInfo("../escape.txt")
                ti.size = len(data)
                tf.addfile(ti, io.BytesIO(data))
            with self.assertRaises(ValueError):
                updater.safe_extract_tar_gz(bad_tgz, os.path.join(td, "bad_out"))

        # Markdown-to-HTML preview rendering
        md_sample = (
            "# Title\n\n"
            "Some **bold**, *italic*, ~~old~~ text, [[Lore Page]], and a note[^1].\n\n"
            "| A | B |\n| --- | --- |\n| 1 | 2 |\n\n"
            "[^1]: Footnote detail.\n"
        )
        html_out = formatting.render_markdown_preview_html(md_sample)
        self.assertIn("<h1", html_out)
        self.assertIn("<b>bold</b>", html_out)
        self.assertIn("<i>italic</i>", html_out)
        self.assertIn("<s>old</s>", html_out)
        self.assertIn("href='wikilink:Lore%20Page'", html_out)
        self.assertIn("<table", html_out)
        self.assertIn("Footnote detail.", html_out)

        # Tracker synopsis persistence & rename migration + project search across world vault
        with tempfile.TemporaryDirectory() as td:
            ch_path = os.path.join(td, "Arc 1", "Scene One.md")
            os.makedirs(os.path.dirname(ch_path), exist_ok=True)
            with open(ch_path, "w", encoding="utf-8") as f:
                f.write("# Act One\n\n## Harbour\n\n### Lantern\n\nThe lantern burned bright.\n")
            wv_path = os.path.join(td, ".notes", "world", "Lore Page.md")
            os.makedirs(os.path.dirname(wv_path), exist_ok=True)
            with open(wv_path, "w", encoding="utf-8") as f:
                f.write("Ancient lantern guild.\n")

            hits = studio_tools.search_project_text(td, "lantern")
            self.assertEqual(len(hits), 3)
            self.assertIn("world", {h["source"] for h in hits})
            self.assertIn("project", {h["source"] for h in hits})

            win = quire_main.QuireWindow(td)
            self.assertLessEqual(win.minimumSizeHint().width(), 680)
            rel_ch = os.path.join("Arc 1", "Scene One.md")
            win.tracker.set_synopsis(rel_ch, "Hero arrives at the harbour.")
            self.assertEqual(win.tracker.get_synopsis(rel_ch), "Hero arrives at the harbour.")
            win.tracker.rename_file_metadata(rel_ch, os.path.join("Arc 1", "Scene Two.md"))
            self.assertEqual(win.tracker.get_synopsis(os.path.join("Arc 1", "Scene Two.md")), "Hero arrives at the harbour.")
            win.tracker.rename_file_metadata(os.path.join("Arc 1", "Scene Two.md"), rel_ch)

            # Open doc, check Outline headings, Read mode preview, Corkboard, and sequential footnotes
            win._open_chapter_rel(rel_ch)
            outline_texts = [win.outline_list.item(i).text().strip() for i in range(win.outline_list.count())]
            self.assertEqual(outline_texts, ["Act One", "Harbour", "Lantern"])

            win.toggle_read_mode(True)
            self.assertIs(win.editor_stack.currentWidget(), win.preview_page)
            self.assertIn("lantern burned bright", win.preview_browser.toPlainText().lower())
            win.toggle_read_mode(False)
            self.assertIs(win.editor_stack.currentWidget(), win.editor)

            win.toggle_corkboard_mode(True)
            self.assertIs(win.center_stack.currentWidget(), win.corkboard_widget)
            self.assertEqual(len(win.corkboard_widget._cards), 1)
            self.assertEqual(win.corkboard_widget._cards[0]["synopsis"], "Hero arrives at the harbour.")
            win.toggle_corkboard_mode(False)
            self.assertIs(win.center_stack.currentWidget(), win.editor_splitter)

            win.insert_footnote()
            self.assertIn("[^1]", win.editor.toPlainText())
            self.assertIn("[^1]: ", win.editor.toPlainText())
            win.insert_footnote()
            self.assertIn("[^2]", win.editor.toPlainText())
            win.close()

        # UpdateDialog renders Markdown release notes cleanly in QTextBrowser
        import updater
        upd = updater.UpdateDialog(
            None,
            "1.0.0",
            {"version": "1.1.0", "body": "## Major Changes\n- **Bold item** with `code`\n\n```\nsha256sum\n```"},
        )
        try:
            self.assertLessEqual(upd.width(), 1280)
            self.assertLessEqual(upd.height(), 720)
            upd_html = upd.notes_view.toHtml()
            self.assertIn("Major Changes", upd.notes_view.toPlainText())
            self.assertNotIn("## Major Changes", upd.notes_view.toPlainText())
            self.assertIn("sha256sum", upd_html)
        finally:
            upd.close()

    def test_modular_split_core_extra_and_multiarch(self):
        import dialogs
        import editor_helpers
        import modes
        import project_tree
        import updater

        # Core vs. Extra mode split
        self.assertEqual(modes.CORE_MODES, ("book", "uni"))
        self.assertEqual(len(modes.EXTRA_MODES), 9)
        self.assertEqual(set(modes.CORE_MODES) | set(modes.EXTRA_MODES), set(modes.MODE_ORDER))

        # Re-exports on main.py remain intact
        self.assertIs(quire_main.FirstRunModesDialog, dialogs.FirstRunModesDialog)
        self.assertIs(quire_main.PreferencesDialog, dialogs.PreferencesDialog)
        self.assertIs(quire_main.TextStylesDialog, dialogs.TextStylesDialog)
        self.assertIs(quire_main.ExportDialog, dialogs.ExportDialog)
        self.assertIs(quire_main.ProjectTreeWidget, project_tree.ProjectTreeWidget)
        self.assertIs(quire_main.FOLDER_ROLE, project_tree.FOLDER_ROLE)
        self.assertIs(quire_main.apply_smart_punctuation, editor_helpers.apply_smart_punctuation)
        self.assertIs(quire_main.format_reading_time, editor_helpers.format_reading_time)

        # FirstRunModesDialog defaults to Core 2 when no initial_modes passed
        dlg = quire_main.FirstRunModesDialog(None)
        self.assertEqual(dlg.get_selected_modes(), ["book", "uni"])
        dlg.close()

        # Multi-arch Linux asset detection
        self.assertEqual(updater.detect_linux_arch("amd64"), "x86_64")
        self.assertEqual(updater.detect_linux_arch("x86_64"), "x86_64")
        self.assertEqual(updater.detect_linux_arch("arm64"), "aarch64")
        self.assertEqual(updater.detect_linux_arch("aarch64"), "aarch64")
        self.assertTrue(updater.expected_asset_name(arch="aarch64").endswith("-Linux-aarch64.tar.gz"))
        self.assertTrue(updater.expected_asset_name(arch="x86_64").endswith("-Linux-x86_64.tar.gz"))

    def test_app_wide_streaks_and_threshold(self):
        import tracker

        today = datetime.date.today()
        d0 = today.isoformat()
        d1 = (today - datetime.timedelta(days=1)).isoformat()
        d2 = (today - datetime.timedelta(days=2)).isoformat()
        d3 = (today - datetime.timedelta(days=3)).isoformat()

        with tempfile.TemporaryDirectory() as td:
            novel = os.path.join(td, "novel")
            uni = os.path.join(td, "uni")
            os.makedirs(novel)
            os.makedirs(uni)

            tr_novel = tracker.ProjectTracker(novel, mode="book")
            tr_novel.data["daily"] = {
                d0: {"words": 30, "seconds": 120.0},
                d1: {"words": 80, "seconds": 300.0},
                d3: {"words": 20, "seconds": 60.0},
            }
            tr_novel.save()

            tr_uni = tracker.ProjectTracker(uni, mode="uni")
            tr_uni.data["daily"] = {
                d0: {"words": 30, "seconds": 120.0},
                d2: {"words": 90, "seconds": 300.0},
            }
            tr_uni.save()

            # Single-project today (30w) is below 50w threshold
            single = tr_novel.get_streak_stats(min_words=50)
            self.assertEqual(single["current_streak"], 1)  # only yesterday (80w)

            # App-wide combines novel (30w) + uni (30w) = 60w today, 80w d1, 90w d2; d3 (20w) ignored
            wide = tracker.get_app_wide_streak_stats([novel, uni], min_words=50)
            self.assertEqual(wide["current_streak"], 3)
            self.assertEqual(wide["longest_streak"], 3)
            self.assertEqual(wide["active_days"], 3)
            self.assertEqual(wide["project_count"], 2)
            self.assertEqual(wide["daily_map"][d0], 60)

            # Higher threshold (100w) excludes all four days
            strict = tracker.get_app_wide_streak_stats([novel, uni], min_words=100)
            self.assertEqual(strict["current_streak"], 0)
            self.assertEqual(strict["active_days"], 0)

    def test_wiki_browse_reader_ux_and_timeline_gating(self):
        import re
        from PySide6.QtCore import QUrl

        # 1. Build script no longer copies widget desktop entries into ~/.config/autostart/
        with open(os.path.join(ROOT, "build_release.sh"), "r", encoding="utf-8") as f:
            sh_text = f.read()
        self.assertNotIn('"$HOME/.config/autostart/"', sh_text)
        self.assertIn('rm -f "$HOME/.config/autostart/quire-widget.desktop"', sh_text)
        self.assertIn('rm -f "$HOME/.config/autostart/quire-widget.desktop" "$HOME/.config/autostart/quire-studio-widget.desktop" "$HOME/.config/autostart/quire-public-widget.desktop" "$HOME/.config/autostart/scriptorium-widget.desktop" "$HOME/.config/autostart/scriptorium-public-widget.desktop"', sh_text)

        with tempfile.TemporaryDirectory() as td:
            topic_dir = os.path.join(td, "Lore")
            os.makedirs(topic_dir, exist_ok=True)
            filler = "\n".join(f"Line {i} of calm reference notes." for i in range(70))
            home_md = (
                "# Home\n"
                "> [!TIP] Quick Start\n"
                "> See [[Alchemy]] and use [[Checklist]] to verify steps. #index\n\n"
                f"## Overview\n{filler}\n"
                "### Footer Section\nEnd of home.\n"
            )
            chk_p = os.path.join(td, "Checklist.md")
            with open(os.path.join(td, "Home.md"), "w", encoding="utf-8") as f:
                f.write(home_md)
            with open(os.path.join(topic_dir, "Alchemy.md"), "w", encoding="utf-8") as f:
                f.write("# Alchemy\nLinked from [[Home]]. #magic\n")
            with open(chk_p, "w", encoding="utf-8") as f:
                f.write("# Checklist\n- [ ] Read chapter\n- [x] Take notes\n\nBack to [[Home]].\n")

            win = quire_main.QuireWindow(td)
            # 2. Story Timeline only visible in story/narrative modes
            for non_tl_mode in ("wiki", "uni", "research", "journal", "poetry", "blog"):
                win.switch_mode(non_tl_mode)
                self.assertTrue(win.timeline_pane_btn.isHidden(), f"timeline_pane_btn should hide in {non_tl_mode}")
                self.assertFalse(win.act_timeline.isVisible(), f"act_timeline should hide in {non_tl_mode}")
                self.assertFalse(win.tl_pos_menu.menuAction().isVisible(), f"tl_pos_menu should hide in {non_tl_mode}")
            for tl_mode in ("book", "campaign", "narrative"):
                win.switch_mode(tl_mode)
                self.assertFalse(win.timeline_pane_btn.isHidden(), f"timeline_pane_btn should show in {tl_mode}")
                self.assertTrue(win.act_timeline.isVisible(), f"act_timeline should show in {tl_mode}")
                self.assertTrue(win.tl_pos_menu.menuAction().isVisible(), f"tl_pos_menu should show in {tl_mode}")

            # 3. Wiki Edit Mode baseline before entering Reading / Browse Mode
            win.switch_mode("wiki")
            win.open_project(td)
            win.resize(1200, 720)
            win.show()
            win.toggle_notes_pane(True)
            win.toggle_left_pane(True)
            _APP.processEvents()
            self.assertEqual(win.read_mode_btn.text(), "Browse Wiki")
            self.assertFalse(win.notes_box.isHidden())
            self.assertFalse(win.left_btn_bar.isHidden())
            self.assertFalse(win.tree.isHeaderHidden())
            self.assertEqual(win.tree_filter_edit.placeholderText(), "Filter pages...")

            # 4. Entering Wiki Browse / Reading Mode hides format bar + notes, compacts sidebar, shows TOC & backlinks
            win._open_chapter_rel("Home.md")
            win.toggle_read_mode(True)
            _APP.processEvents()
            self.assertEqual(win.read_mode_btn.text(), "Edit Page")
            self.assertFalse(win.wiki_nav_bar.isHidden())
            self.assertIs(win.editor_stack.currentWidget(), win.preview_page)
            self.assertTrue(win.format_bar.isHidden())
            self.assertFalse(win.wiki_outline_btn.isHidden())
            self.assertTrue(win.notes_box.isHidden())
            self.assertTrue(win.left_btn_bar.isHidden())
            self.assertTrue(win.tree.isHeaderHidden())
            self.assertTrue(win.tree.isColumnHidden(1))
            self.assertTrue(win.tree.isColumnHidden(2))
            self.assertEqual(win.left_hdr.text(), "EXPLORE")
            self.assertTrue(win.outline_btn.isHidden())
            left_idx = win.splitter.indexOf(win.left_box)
            self.assertGreaterEqual(left_idx, 0)
            self.assertLessEqual(win.splitter.sizes()[left_idx], 195)

            home_html = win.preview_browser.toHtml()
            self.assertIn("On This Page", home_html)
            self.assertIn("#index", home_html)
            self.assertIn("Backlinks (2)", home_html)
            self.assertIn("Alchemy", home_html)
            self.assertIn("Checklist", home_html)
            self.assertGreaterEqual(len(win._wiki_file_cache), 3)

            # 5. Scroll memory + in-place [[Alchemy]] navigation + breadcrumbs + Back/Forward
            sb = win.preview_browser.verticalScrollBar()
            self.assertGreater(sb.maximum(), 0)
            sb.setValue(min(180, sb.maximum()))
            saved_scroll = sb.value()
            self.assertGreater(saved_scroll, 0)

            win._on_preview_anchor_clicked(QUrl("wikilink:Alchemy"))
            _APP.processEvents()
            self.assertEqual(win.current_rel_path.replace("\\", "/"), "Lore/Alchemy.md")
            self.assertTrue(win.wiki_back_btn.isEnabled())
            self.assertFalse(win.wiki_fwd_btn.isEnabled())
            self.assertEqual(win._wiki_nav_back, ["Home.md"])
            self.assertEqual(win._wiki_scroll_memory.get("Home.md"), saved_scroll)
            crumb_raw = win.wiki_breadcrumb_lbl.text()
            crumb_plain = re.sub(r"<[^>]+>", "", crumb_raw)
            self.assertIn("Lore › Alchemy", crumb_plain)
            self.assertIn("wikifolder:Lore", crumb_raw)
            alch_html = win.preview_browser.toHtml()
            self.assertIn("#magic", alch_html)
            self.assertIn("Home", alch_html)

            win._wiki_go_back()
            _APP.processEvents()
            self.assertEqual(win.current_rel_path.replace("\\", "/"), "Home.md")
            self.assertTrue(win.wiki_fwd_btn.isEnabled())
            self.assertGreater(win.preview_browser.verticalScrollBar().value(), 0)
            win._wiki_go_forward()
            self.assertEqual(win.current_rel_path.replace("\\", "/"), "Lore/Alchemy.md")

            # 6. Navigate to Checklist via Home, toggle checkbox in Reading Mode & verify disk save
            win._wiki_go_back()
            _APP.processEvents()
            win._on_preview_anchor_clicked(QUrl("wikilink:Checklist"))
            _APP.processEvents()
            self.assertEqual(win.current_rel_path, "Checklist.md")
            self.assertEqual(win._wiki_scroll_memory.get("Home.md"), saved_scroll)

            win._on_preview_anchor_clicked(QUrl("togglechk:1"))
            _APP.processEvents()
            self.assertIn("- [x] Read chapter", win.editor.toPlainText())
            with open(chk_p, "r", encoding="utf-8") as f:
                self.assertIn("- [x] Read chapter", f.read())

            # Back returns to Home and restores scroll position; sidebar filter Enter jumps to Checklist
            win._wiki_go_back()
            _APP.processEvents()
            self.assertEqual(win.current_rel_path, "Home.md")
            self.assertGreater(win.preview_browser.verticalScrollBar().value(), 0)
            win.tree_filter_edit.setText("Check")
            _APP.processEvents()
            self.assertTrue(win._open_first_visible_tree_item())
            self.assertEqual(win.current_rel_path, "Checklist.md")

            # 7. Exiting Reading Mode restores editor, format bar, notes, and full sidebar
            win.toggle_read_mode(False)
            _APP.processEvents()
            self.assertIs(win.editor_stack.currentWidget(), win.editor)
            self.assertTrue(win.wiki_nav_bar.isHidden())
            self.assertFalse(win.format_bar.isHidden())
            self.assertFalse(win.notes_box.isHidden())
            self.assertFalse(win.left_btn_bar.isHidden())
            self.assertFalse(win.tree.isHeaderHidden())
            self.assertNotEqual(win.left_hdr.text(), "EXPLORE")
            self.assertFalse(win.outline_btn.isHidden())
            self.assertEqual(win.read_mode_btn.text(), "Browse Wiki")
            self.assertIn("# Checklist", win.editor.toPlainText())
            win.close()

    def test_research_thesis_academic_parity(self):
        import datetime
        import dialogs

        with tempfile.TemporaryDirectory() as td:
            sec_p = os.path.join(td, "Intro.md")
            with open(sec_p, "w", encoding="utf-8") as f:
                f.write("# Introduction\nOne two three four five.\n\n## References\nSmith (2024). Ignored words here.\n")

            win = quire_main.QuireWindow(td)
            win.switch_mode("research")
            win.open_project(td)
            win._open_chapter_rel("Intro.md")

            # Lecture-note controls remain uni-only
            self.assertTrue(win.new_lec_btn.isHidden())
            self.assertFalse(win.act_new_lecture.isVisible())

            # References section body excluded from word count in research mode (7 vs 14)
            self.assertEqual(win.tracker.data["file_totals"]["Intro.md"], 7)

            # APA / BibTeX helper auto-appends references to project-wide References tab
            win._insert_from_source_library(" (Smith, 2024)", "Smith, J. (2024). Thesis craft. Press.")
            self.assertIn("Smith, J. (2024). Thesis craft. Press.", win.note_editors["general"].toPlainText())

            # Section word cap + due date display in tree and bottom ±10% safe-zone meter
            due_iso = (datetime.date.today() + datetime.timedelta(days=5)).isoformat()
            win.tracker.set_word_cap("Intro.md", 10)
            win.tracker.set_due_date("Intro.md", due_iso)
            win.reload_tree()
            win.refresh_bottom_bar()
            self.assertIn("/10", win.tree.topLevelItem(0).text(1))
            self.assertIn("Safe:", win.stats_label.text())
            self.assertIn("Due in 5d", win.stats_label.text())

            # ExportDialog treats research as academic and includes References tab text
            dlg = dialogs.ExportDialog(win, td, [], "Intro.md", cfg_loader=lambda: {}, cfg_saver=lambda _d: None)
            try:
                self.assertTrue(dlg.is_uni)
                self.assertTrue(dlg.academic_chk.isChecked())
                compiled = dlg._compile_current_md()
                self.assertIn("Smith, J. (2024). Thesis craft. Press.", compiled)
            finally:
                dlg.close()
            win.close()

    def test_ttrpg_play_mode_dice_links_combat_and_handout(self):
        import random
        from PySide6.QtCore import QUrl
        from PySide6.QtWidgets import QApplication
        import ttrpg_tools

        # 1. Fate/Fudge dice (4dF+1)
        f_res = ttrpg_tools.roll_dice("4dF+1", rng=random.Random(42))
        self.assertEqual(len(f_res["rolls"]), 4)
        self.assertTrue(all(v in (-1, 0, 1) for v in f_res["rolls"]))
        self.assertEqual(f_res["total"], sum(f_res["rolls"]) + 1)

        # 2. Statblock parser & HP damage/heal helper (Temp HP first + Downed auto-add/clear)
        stat_md = "## Goblin Boss\n- **AC / Def:** 15  |  **HP:** 21  |  **Speed:** 30 ft.\n- Attack: 1d20+4, 1d6+2 dmg.\n"
        parsed = ttrpg_tools.parse_statblock_to_combatant(stat_md)
        self.assertEqual((parsed["name"], parsed["ac"], parsed["hp"]), ("Goblin Boss", 15, 21))
        parsed["temp_hp"] = 5
        ttrpg_tools.apply_hp_delta(parsed, -8)
        self.assertEqual((parsed["temp_hp"], parsed["hp"]), (0, 18))
        ttrpg_tools.apply_hp_delta(parsed, -25)
        self.assertEqual(parsed["hp"], 0)
        self.assertIn("Downed", parsed["conditions"])
        ttrpg_tools.apply_hp_delta(parsed, 6)
        self.assertEqual(parsed["hp"], 6)
        self.assertNotIn("Downed", parsed["conditions"])

        with tempfile.TemporaryDirectory() as td:
            sess_p = os.path.join(td, "Session1.md")
            npc_p = os.path.join(td, "Goblin.md")
            tbl_p = os.path.join(td, "Tables.md")
            with open(sess_p, "w", encoding="utf-8") as f:
                f.write("# Session 1\nSee [[Goblin]]. Roll 1d20+5 to spot.\n[[GM: Secret ambush DC 15]]\n")
            with open(npc_p, "w", encoding="utf-8") as f:
                f.write(stat_md)
            with open(tbl_p, "w", encoding="utf-8") as f:
                f.write("## Tavern Rumors\n- Ghost ship\n- Missing baker\n")

            # 3. Campaign-wide random tables scan
            camp_tbls = ttrpg_tools.extract_campaign_random_tables(td)
            self.assertTrue(any("Tables — Tavern Rumors" in n for n, _e in camp_tbls))

            # 4. CampaignToolsDialog: Load Party, Duplicate, Roll Init, Damage/Heal, Conditions, Pin, Insert, State
            inserted = []
            dlg = ttrpg_tools.CampaignToolsDialog(
                None,
                td,
                get_active_text=lambda: stat_md,
                on_insert_text=inserted.append,
            )
            dlg.add_party_member("Lyra")
            dlg.data["party"][0]["ac"] = "16"
            self.assertEqual(dlg.load_party_into_combat(), 1)
            dlg.add_combatant_from_statblock(stat_md)
            self.assertEqual(len(dlg.data["combatants"]), 2)
            dup = dlg.duplicate_selected_combatant(row=1)
            self.assertEqual(dup["name"], "Goblin Boss 2")
            self.assertEqual(dlg.roll_initiative(rng=random.Random(7)), 1)
            dlg.apply_damage_to_selected(amount=25, row=2)
            self.assertIn("Downed", dlg.data["combatants"][2]["conditions"])
            dlg.apply_heal_to_selected(amount=5, row=2)
            self.assertNotIn("Downed", dlg.data["combatants"][2]["conditions"])
            dlg.toggle_selected_condition("Poisoned", row=2)
            self.assertIn("Poisoned", dlg.data["combatants"][2]["conditions"])
            self.assertTrue(dlg.pin_quick_die("3d6+2"))
            self.assertIn("3d6+2", dlg.data["quick_dice"])
            dlg.perform_roll("4dF")
            self.assertTrue(dlg.insert_last_result())
            self.assertEqual(len(inserted), 1)
            dlg.tbl_scope_combo.setCurrentIndex(1)
            self.assertTrue(any("Tavern Rumors" in n for n, _e in dlg._cached_tables))
            dlg.tabs.setCurrentIndex(1)
            dlg.resize(840, 610)
            dlg.close()

            reopened = ttrpg_tools.CampaignToolsDialog(None, td)
            self.assertEqual(reopened.tabs.currentIndex(), 1)
            reopened.close()

            # 5. Campaign Play Mode: clickable dice:, Player View, Copy Handout, [[Wiki-Link]] nav
            win = quire_main.QuireWindow(td)
            win.switch_mode("campaign")
            win.open_project(td)
            win._open_chapter_rel("Session1.md")
            win.toggle_read_mode(True)
            _APP.processEvents()
            self.assertFalse(win.wiki_nav_bar.isHidden())
            self.assertTrue(win.wiki_home_btn.isHidden())
            self.assertFalse(win.gm_player_view_btn.isHidden())
            self.assertFalse(win.gm_copy_handout_btn.isHidden())

            html_gm = win.preview_browser.toHtml()
            self.assertIn("dice:1d20%2B5", html_gm)
            self.assertIn("Secret ambush DC 15", html_gm)

            # Click inline dice link -> logs roll into campaign_tools.json
            win._on_preview_anchor_clicked(QUrl("dice:1d20%2B5"))
            after_roll = ttrpg_tools.load_campaign_tools(td)
            self.assertTrue(any("1d20+5" in ln for ln in after_roll["roll_log"]))

            # Player View hides [[GM: ...]] secrets on screen
            win.toggle_player_view(True)
            _APP.processEvents()
            self.assertNotIn("Secret ambush DC 15", win.preview_browser.toHtml())

            # Copy as Player Handout strips secrets to clipboard
            cleaned = win.copy_as_player_handout()
            self.assertNotIn("Secret ambush DC 15", cleaned)
            self.assertEqual(QApplication.clipboard().text(), cleaned)

            # In-place [[Wiki-Link]] navigation + Back/Forward works in Campaign mode
            win._on_preview_anchor_clicked(QUrl("wikilink:Goblin"))
            self.assertEqual(win.current_rel_path, "Goblin.md")
            self.assertTrue(win.wiki_back_btn.isEnabled())
            win._wiki_go_back()
            self.assertEqual(win.current_rel_path, "Session1.md")
            win._wiki_go_forward()
            self.assertEqual(win.current_rel_path, "Goblin.md")
            win.close()
