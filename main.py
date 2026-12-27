import csv
import datetime
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from PySide6.QtCore import QEvent, QFile, QSize, QUrl, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QDesktopServices, QFont, QIcon, QKeySequence, QPainter, QPen, QPixmap, QShortcut, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFontComboBox,
    QFormLayout, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QInputDialog,
    QKeySequenceEdit, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu,
    QMessageBox, QProgressBar, QPushButton, QScrollArea, QSizePolicy, QSpinBox, QSplitter, QStackedWidget, QTableWidget, QTableWidgetItem,
    QTabBar, QTabWidget, QTextBrowser, QTextEdit, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget
)
from edition import IS_PUBLIC, PROFILE, atomic_write_json, atomic_write_text, migrate_legacy_config_file
_HAS_SARDINIA_MAP = (not IS_PUBLIC) and (importlib.util.find_spec("sardinia_map") is not None)
from tracker import (
    DEFAULT_STREAK_MIN_WORDS, ProjectTracker, count_words, format_duration,
    get_app_wide_streak_stats,
)
from modes import (
    CORE_MODES, MODE_DESCRIPTIONS, MODE_GUIDES, MODE_ORDER, MODES,
    count_backlinks, count_narrative_stats, estimate_syllables,
    flesch_kincaid_grade, get_mode_cfg,
)
from exporter import (
    DEFAULT_EXPORT_PRESETS, IMPORTABLE_EXTS, PAGE_SIZES, compile_export_markdown, export_custom,
    export_project_zip, extract_pdf_text_to_md, import_document_to_md, import_odt_to_md,
    preview_print, print_document, scan_and_import_folder, split_markdown_by_headings,
)
from backup import CloudBackupWorker, RCLONE_FILTER_ARGS
from checker import SpellHighlighter, add_custom_word, check_word_capitalization, get_minor_autocorrect, get_suggestions, is_unknown_word, load_custom_words, load_project_lore_words, select_word_span_at
from formatting import DEFAULT_TEXT_STYLES, INLINE_MARKER_RE, STYLE_PRESETS, format_apa7_intext, format_apa7_reference, format_block, normalize_text_styles, parse_block, render_markdown_preview_html, strip_inline_markers
from antigrav_bridge import AntigravityReviewDialog
from bug_reporter import BugReportDialog, install_crash_logger
from corkboard_view import CorkboardWidget
from updater import UpdateCheckWorker, UpdateDialog, fetch_latest_release, is_newer_version
from studio_tools import (
    BacklinksTagsDialog, ContinuityLookupDialog, FindReplaceDialog, MarkerNavigatorDialog,
    ProjectSearchDialog, ProseCheckDialog, SnapshotDialog, SourceLibraryDialog, SpellCheckDialog,
    SubmissionsDialog, SyllableBreakdownDialog, discover_sibling_vault_dirs,
    render_character_card_html,
)
from timeline_view import TimelineDialog, TimelineWidget, migrate_timeline_chapter_path
from ttrpg_tools import (
    CampaignToolsDialog, TTRPG_TEMPLATES, extract_rollable_tables,
    load_campaign_tools, roll_table_entry, save_campaign_tools,
)
from themes import THEMES, build_stylesheet


from dialogs import (
    APAHelperDialog, CommandPaletteDialog, CompanionPanelsWindow,
    DEFAULT_FORMAT_BAR_ITEMS, DEFAULT_SHORTCUTS, ExportDialog,
    FORMAT_BAR_ITEMS, FirstRunModesDialog, GoalsDialog, MINIMAL_FORMAT_BAR_ITEMS,
    PreferencesDialog, SHORTCUT_LABELS, ShortcutsDialog, TextStylesDialog,
    _QT_ALIGNS, _asset_path, _load_app_icon, _load_build_info,
    _make_align_icon, _qt_amp,
)
from editor_helpers import (
    EditorActionsMixin, TIMELINE_MODES, apply_list_continuation, apply_minor_autocorrect,
    apply_smart_punctuation, format_reading_time,
)
from project_tree import FOLDER_ROLE, ProjectTreeMixin, ProjectTreeWidget, safe_subpath
from feature_pack import (
    ChapterBalanceDialog, GitCheckpointsDialog, LocalLinkMapDialog,
    ReadAloudController, TableBuilderDialog, TrashDialog, VaultHealthDialog,
    WikiLinkCompleterPopup, decrypt_text, encrypt_text,
    extract_open_wikilink_query, insert_next_footnote, is_encrypted_text,
    move_to_project_trash,
)

CFG_PATH = os.path.expanduser(f"~/.config/{PROFILE['cfg_filename']}")

def load_cfg():
    migrate_legacy_config_file(CFG_PATH, PROFILE["legacy_cfg_filename"])
    if os.path.exists(CFG_PATH):
        try:
            with open(CFG_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}

def save_cfg(updates):
    cfg = load_cfg()
    cfg.update(updates)
    atomic_write_json(CFG_PATH, cfg, indent=2)


class _ExpandingActiveTabBar(QTabBar):
    """Keeps the active tab at its full readable width while shrinking inactive tabs if space is tight."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._in_size_hint = False
        self.currentChanged.connect(self._on_active_tab_changed)

    def _on_active_tab_changed(self, _idx):
        self.updateGeometry()
        self.update()

    def tabSizeHint(self, index):
        sz = super().tabSizeHint(index)
        if self._in_size_hint or index < 0:
            return sz
        cnt = self.count()
        bar_w = self.width()
        cur_idx = self.currentIndex()
        if cnt <= 1 or bar_w <= 0 or cur_idx < 0 or index == cur_idx:
            return sz
        self._in_size_hint = True
        try:
            nat_widths = [super().tabSizeHint(i).width() for i in range(cnt)]
        finally:
            self._in_size_hint = False
        if sum(nat_widths) <= bar_w:
            return sz
        cur_w = nat_widths[cur_idx]
        avail = max(42, (bar_w - cur_w - 8) // max(1, cnt - 1))
        return QSize(min(sz.width(), avail), sz.height())


class QuireWindow(QMainWindow, ProjectTreeMixin, EditorActionsMixin):
    def _save_cfg(self, updates):
        save_cfg(updates)

    def __init__(self, initial_folder=None):
        super().__init__()
        cfg = load_cfg()
        win_sz = cfg.get("window_size", [1400, 860])
        if isinstance(win_sz, list) and len(win_sz) == 2:
            self.resize(max(480, min(3840, int(win_sz[0]))), max(400, min(2160, int(win_sz[1]))))
        else:
            self.resize(1400, 860)
        self.setMinimumSize(480, 400)
        self._initial_window_state = str(cfg.get("window_state", "normal"))
        self._last_normal_size = [self.width(), self.height()]
        self.app_mode = cfg.get("app_mode", "book")
        if self.app_mode not in MODES:
            self.app_mode = "book"
        self.mode_folders = {
            m: cfg.get(MODES[m]["folder_key"], cfg.get("last_folder", "") if m == "book" else "")
            for m in MODE_ORDER
        }
        self.book_folder = self.mode_folders["book"]
        self.uni_folder = self.mode_folders["uni"]
        self.current_theme = cfg.get("theme", "Catppuccin Mocha (Dark)")
        if self.current_theme not in THEMES:
            self.current_theme = "Catppuccin Mocha (Dark)"
        self.editor_font_family = cfg.get("editor_font_family", "Georgia")
        self.editor_font_size = int(cfg.get("editor_font_size", 13))
        self.text_styles = normalize_text_styles(
            cfg.get("text_styles"),
            fallback_family=self.editor_font_family,
            fallback_size=self.editor_font_size,
        )
        self.editor_font_family = self.text_styles["body"]["family"]
        self.editor_font_size = self.text_styles["body"]["size"]
        self.editor_max_width = int(cfg.get("editor_max_width", 760))
        self.book_paragraph_style = cfg.get("book_paragraph_style", "gap")
        if self.book_paragraph_style not in ("gap", "indent"):
            self.book_paragraph_style = "gap"
        try:
            self.editor_line_spacing = max(1.0, min(2.5, float(cfg.get("editor_line_spacing", 1.5))))
        except (TypeError, ValueError):
            self.editor_line_spacing = 1.5
        self.autosave_idle_seconds = float(cfg.get("autosave_idle_seconds", 3.0))
        self.autosave_interval_seconds = float(cfg.get("autosave_interval_seconds", 60.0))
        self.idle_timeout_seconds = float(cfg.get("idle_timeout_seconds", 15.0))
        try:
            self.streak_min_words = max(1, int(cfg.get("streak_min_words", DEFAULT_STREAK_MIN_WORDS)))
        except (TypeError, ValueError):
            self.streak_min_words = DEFAULT_STREAK_MIN_WORDS
        self.backup_remote = cfg.get("backup_remote", "")
        self.backup_on_exit = bool(cfg.get("backup_on_exit", False))

        self.tracker = None
        self.current_rel_path = None
        self.current_full_path = None
        self._loading = False
        self.is_dirty = False
        self.last_saved_str = ""
        self.focus_mode = False
        self._show_left_pane = bool(cfg.get("show_left_pane", True))
        self._show_notes_pane = bool(cfg.get("show_notes_pane", True))
        raw_pl = cfg.get("panel_layout", {}) if isinstance(cfg.get("panel_layout"), dict) else {}
        self.panel_layout = {
            "chapters": raw_pl.get("chapters") if raw_pl.get("chapters") in ("left", "right", "companion") else "left",
            "notes": raw_pl.get("notes") if raw_pl.get("notes") in ("left", "right", "bottom", "companion") else "right",
            "timeline": raw_pl.get("timeline") if raw_pl.get("timeline") in ("bottom", "popout", "companion") else "bottom",
        }
        raw_ca = cfg.get("companion_arrangement", "split")
        self.companion_arrangement = raw_ca if raw_ca in ("split", "tabs") else "split"
        self._companion_win = None
        self._companion_size = cfg.get("companion_window_size", [920, 720])
        self._companion_pos = cfg.get("companion_window_pos")
        self._show_timeline_dock = bool(cfg.get("show_timeline_dock", False))
        self._timeline_widget = None
        self._timeline_dlg = None
        self._sardinia_map_dlg = None
        self._sardinia_map_widget = None
        self._map_in_companion = False
        self._wiki_nav_back = []
        self._wiki_nav_fwd = []
        self._wiki_nav_guard = False
        self.show_spotify_bar = bool(cfg.get("show_spotify_bar", True))
        self.spotify_bar = None
        self._last_edit_pos = None
        self.typewriter_mode = bool(cfg.get("typewriter_mode", False))
        self.dim_paragraphs = bool(cfg.get("dim_paragraphs", False))
        self._saved_splitter_ratios = cfg.get("splitter_ratios") if isinstance(cfg.get("splitter_ratios"), list) else None
        self._saved_v_ratio = float(cfg["v_splitter_ratio"]) if isinstance(cfg.get("v_splitter_ratio"), (int, float)) else None
        self._restoring_splitters = False
        self.smart_punctuation = bool(cfg.get("smart_punctuation", False))
        self.auto_minor_correct = bool(cfg.get("auto_minor_correct", True))
        self.auto_check_updates = bool(cfg.get("auto_check_updates", True))
        self.format_bar_minimized = bool(cfg.get("format_bar_minimized", False))
        self._fmt_hover_revealed = False
        raw_fmt_items = cfg.get("format_bar_items")
        self.format_bar_items = dict(DEFAULT_FORMAT_BAR_ITEMS)
        if isinstance(raw_fmt_items, dict):
            for k in DEFAULT_FORMAT_BAR_ITEMS:
                if isinstance(raw_fmt_items.get(k), bool):
                    self.format_bar_items[k] = raw_fmt_items[k]
        self._fmt_hover_hide_timer = QTimer(self)
        self._fmt_hover_hide_timer.setSingleShot(True)
        self._fmt_hover_hide_timer.setInterval(900)
        self._fmt_hover_hide_timer.timeout.connect(self._collapse_hover_format_bar)
        self._fmt_hover_show_timer = QTimer(self)
        self._fmt_hover_show_timer.setSingleShot(True)
        self._fmt_hover_show_timer.setInterval(350)
        self._fmt_hover_show_timer.timeout.connect(self._reveal_hover_format_bar)
        self._update_worker = None
        self._read_mode = False
        self._corkboard_mode = False
        self._editor_zoom_delta = 0
        self.recent_projects = cfg.get("recent_projects", []) if isinstance(cfg.get("recent_projects"), list) else []
        raw_enabled = cfg.get("enabled_modes")
        if isinstance(raw_enabled, list):
            clean_em = [m for m in raw_enabled if m in MODE_ORDER]
            self.enabled_modes = clean_em if clean_em else list(MODE_ORDER)
        else:
            self.enabled_modes = list(MODE_ORDER)
        self._setup_completed = bool(cfg.get("setup_completed", False))
        self._has_prior_history = bool(cfg.get("last_folder") or cfg.get("last_session") or self.recent_projects)
        self._campaign_tools_dlg = None
        self.workspace_sessions = []
        self._active_tab_idx = -1
        self._switching_tab = False
        self._wiki_completer = WikiLinkCompleterPopup(self)
        self._tts = ReadAloudController()
        self._session_passphrases = {}
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(lambda: self.toast_lbl.setVisible(False) if hasattr(self, "toast_lbl") else None)
        self.backup_worker = None
        self.note_editors = {}
        self._world_vault_rel_path = None

        self.idle_save_timer = QTimer(self)
        self.idle_save_timer.setSingleShot(True)
        self.idle_save_timer.setInterval(max(500, int(self.autosave_idle_seconds * 1000)))
        self.idle_save_timer.timeout.connect(self._auto_save_if_dirty)

        self.periodic_save_timer = QTimer(self)
        self.periodic_save_timer.setInterval(max(1000, int(self.autosave_interval_seconds * 1000)))
        self.periodic_save_timer.timeout.connect(self._auto_save_if_dirty)
        if self.autosave_interval_seconds > 0:
            self.periodic_save_timer.start()

        self.ui_timer = QTimer(self)
        self.ui_timer.setInterval(1000)
        self.ui_timer.timeout.connect(self.refresh_bottom_bar)
        self.ui_timer.start()

        self.build_info = _load_build_info()
        raw_hidden = cfg.get("hidden_tabs", {})
        self.hidden_tabs = {
            "top": list(raw_hidden.get("top", [])) if isinstance(raw_hidden, dict) and isinstance(raw_hidden.get("top"), list) else [],
            "sub": list(raw_hidden.get("sub", [])) if isinstance(raw_hidden, dict) and isinstance(raw_hidden.get("sub"), list) else [],
        }
        self.shortcuts = dict(DEFAULT_SHORTCUTS)
        saved_sc = cfg.get("shortcuts", {})
        if isinstance(saved_sc, dict):
            for k, v in saved_sc.items():
                if k in self.shortcuts and isinstance(v, str):
                    self.shortcuts[k] = v

        self._build_ui()
        self._apply_hidden_tabs()
        self._apply_mode_labels()
        self._sync_welcome_state()
        self.apply_theme(self.current_theme, save_pref=False)
        self.stats_label.setToolTip(f"{PROFILE['app_name']} v{self.build_info['version']} (built {self.build_info['build_date']})")

        last_sess = cfg.get("last_session", {}) if isinstance(cfg.get("last_session"), dict) else {}
        if initial_folder and os.path.isdir(initial_folder):
            self.open_project(initial_folder)
        elif last_sess.get("folder") and os.path.isdir(last_sess["folder"]):
            sess_mode = last_sess.get("mode", self.app_mode)
            if sess_mode in MODES and sess_mode != self.app_mode:
                self.app_mode = sess_mode
                for m_id, act in self.mode_actions.items():
                    act.setChecked(m_id == sess_mode)
            self.open_project(last_sess["folder"])
            rel = last_sess.get("rel_path")
            if rel and os.path.isfile(os.path.join(last_sess["folder"], rel)):
                self._open_chapter_rel(rel, restore_line=int(last_sess.get("cursor_line", 0)), restore_scroll=int(last_sess.get("scroll_pos", 0)))
        else:
            start_dir = self.mode_folders.get(self.app_mode, "")
            if start_dir and os.path.isdir(start_dir):
                self.open_project(start_dir)
        self._init_workspace_tabs(cfg, initial_folder)

    def _build_ui(self):
        sc = self.shortcuts
        menubar = self.menuBar()

        # 1. Project (dynamic mode title)
        self.file_menu = menubar.addMenu("&Project")
        self.act_open_folder = self.file_menu.addAction("Open Book Folder...", self.choose_project_folder, QKeySequence(sc["open_folder"]))
        self.recent_menu = self.file_menu.addMenu("Recent Projects")
        self._rebuild_recent_projects_menu()
        mode_sub = self.file_menu.addMenu("Switch Mode")
        self.mode_actions = {}
        for m_id in MODE_ORDER:
            m_cfg = MODES[m_id]
            act = QAction(m_cfg["menu_label"], self, checkable=True, checked=(self.app_mode == m_id))
            act.triggered.connect(lambda checked=False, mid=m_id: self.switch_mode(mid))
            mode_sub.addAction(act)
            self.mode_actions[m_id] = act
        self.book_mode_act = self.mode_actions["book"]
        self.uni_mode_act = self.mode_actions["uni"]
        self.campaign_mode_act = self.mode_actions["campaign"]
        self.journal_mode_act = self.mode_actions["journal"]
        self.file_menu.addSeparator()

        manage_sub = self.file_menu.addMenu("New / Manage")
        self.act_new_item = manage_sub.addAction("New Chapter...", self.create_new_chapter, QKeySequence(sc["new_item"]))
        self.act_new_lecture = manage_sub.addAction("New Lecture Note...", self.create_new_lecture_note)
        self.act_new_lecture.setVisible(self.app_mode == "uni")
        self.act_new_group = manage_sub.addAction("New Arc Folder...", self.create_new_arc)
        manage_sub.addSeparator()
        self.act_rename_item = manage_sub.addAction("Rename Current Chapter...", self.rename_current_item)
        manage_sub.addAction("Duplicate Current Document", lambda: self.duplicate_item_by_rel(self.current_rel_path) if self.current_rel_path else None)
        self.act_delete_item = manage_sub.addAction("Delete Current Chapter...", self.delete_current_item)
        manage_sub.addSeparator()
        self.act_import_odt = manage_sub.addAction("Convert Folder Files to .md (.docx, .odt, .rtf...)...", self.import_existing_odts)
        self.act_import_files = manage_sub.addAction("Import External Files to .md...", self.import_external_files)
        self.act_extract_pdf = manage_sub.addAction("Extract Text from PDF...", self.extract_pdf_dialog)

        self.act_save_now = self.file_menu.addAction("Save Current Chapter Now", lambda: self.save_current_chapter(show_toast_msg=True), QKeySequence(sc["save_now"]))
        self.act_snapshots = self.file_menu.addAction("Chapter Snapshots...", self.open_snapshots_dialog)
        self.act_trash = self.file_menu.addAction("Trash / Restore Deleted...", self.open_trash_dialog)
        self.act_git_checkpoints = self.file_menu.addAction("Git Checkpoints...", self.open_git_checkpoints_dialog)
        self.file_menu.addSeparator()

        export_sub = self.file_menu.addMenu("Export && Print")
        self.act_export = export_sub.addAction("Export...", lambda: self.open_export_dialog(), QKeySequence(sc["export"]))
        self.act_print_preview = export_sub.addAction("Print Preview...", self.open_print_preview)
        self.act_print = export_sub.addAction("Print...", self.open_print_dialog)
        export_sub.addSeparator()
        export_sub.addAction("Export Project Backup (.zip)...", self.export_project_backup_zip)
        self.file_menu.addAction("Open Project Folder in File Manager", self.open_project_in_file_manager)
        self.act_bkp = self.file_menu.addAction(f"Backup to Cloud Now\t{sc['backup_now']}", lambda: self.run_cloud_backup(False))
        QApplication.instance().installEventFilter(self)
        self.file_menu.addSeparator()
        self.act_prefs = self.file_menu.addAction("Preferences...", self.open_preferences, QKeySequence(sc["preferences"]))

        # 2. Write (replaces bloated Tools menu)
        write_menu = menubar.addMenu("&Write")
        self.act_palette = write_menu.addAction("Command Palette...", self.open_command_palette, QKeySequence(sc["command_palette"]))
        find_sub = write_menu.addMenu("Find && Replace")
        self.act_find_doc = find_sub.addAction("In Current Document...", self.open_find_bar, QKeySequence(sc["find_in_doc"]))
        self.act_find = find_sub.addAction("Across Project (Replace)...", self.open_find_replace, QKeySequence(sc["find_replace"]))
        self.act_project_search = find_sub.addAction("Search Across Project (Snippets)...", self.open_project_search, QKeySequence("Ctrl+Shift+H"))
        write_menu.addSeparator()
        self.act_timeline = write_menu.addAction("Story Timeline...", self.open_story_timeline, QKeySequence(sc["story_timeline"]))
        self.act_insert_wikilink = write_menu.addAction("Insert [[Wiki-Link]]...", self.open_wiki_link_inserter, QKeySequence("Ctrl+K"))
        insert_sub = write_menu.addMenu("Insert")
        self.act_insert_table = insert_sub.addAction("Markdown Table...", self.open_table_builder)
        self.act_insert_image = insert_sub.addAction("Image File...", self.insert_local_image)
        self.act_insert_footnote = insert_sub.addAction("Footnote ([^1])", self.insert_footnote)
        insert_sub.addAction("Scene Break (---)", self.insert_scene_break)
        if _HAS_SARDINIA_MAP:
            self.act_sardinia_map = write_menu.addAction("Sardinia 1347 Story Map...", self.open_sardinia_map, QKeySequence("Ctrl+Shift+Y"))
        self.act_lookup = write_menu.addAction("Continuity && Research Lookup...", self.open_continuity_lookup, QKeySequence(sc["lookup"]))
        self.act_backlinks = write_menu.addAction("Backlinks && #Tags...", self.open_backlinks_tags_dialog)
        self.act_vault_health = write_menu.addAction("Vault Health (Broken Links && Orphans)...", self.open_vault_health_dialog)
        self.act_link_map = write_menu.addAction("Local Link Map...", self.open_local_link_map_dialog)
        tts_sub = write_menu.addMenu("Read Aloud (TTS)")
        self.act_tts_speak = tts_sub.addAction("Read Selection / From Cursor", self.read_aloud_current)
        self.act_tts_stop = tts_sub.addAction("Stop Reading", self.stop_read_aloud)
        lock_sub = write_menu.addMenu("Privacy && File Lock")
        self.act_encrypt_file = lock_sub.addAction("Encrypt / Lock Current File...", self.encrypt_current_file)
        self.act_decrypt_file = lock_sub.addAction("Remove Encryption from Current File...", self.remove_current_file_encryption)
        self.act_lock_session = lock_sub.addAction("Lock All Unlocked Files Now", self.lock_all_unlocked_files)
        self.act_copy_html = write_menu.addAction("Copy as Clean HTML", self.copy_as_clean_html)
        self.act_markers = write_menu.addAction("Draft Markers && Comments...", self.open_marker_navigator, QKeySequence(sc["markers"]))

        self.academic_menu = write_menu.addMenu(PROFILE["academic_menu"])
        self.act_sources = self.academic_menu.addAction("Lecture Notes && Source Library...", self.open_source_library, QKeySequence(sc["source_library"]))
        self.academic_menu.addAction("Citation && Reference Helper (APA / MLA / Chicago / IEEE)...", self.open_apa_helper)

        self.campaign_menu = write_menu.addMenu("Campaign (GM)")
        self.campaign_menu.addAction("GM Toolkit (Dice, Combat, Party, Clocks)...", self.open_campaign_tools, QKeySequence("Ctrl+Shift+G"))
        tpl_sub = self.campaign_menu.addMenu("Insert Template")
        for tpl_name in TTRPG_TEMPLATES:
            tpl_sub.addAction(tpl_name, lambda checked=False, tn=tpl_name: self.insert_ttrpg_template(tn))
        self.campaign_menu.addAction("Roll Random Table (Current Doc)...", self.roll_doc_random_table)
        self.campaign_menu.addAction("Insert [[GM: ...]] Secret Block", self.insert_gm_secret_block)
        self.mode_tools_menu = write_menu.addMenu("Mode Tools")
        write_menu.addSeparator()

        proof_sub = write_menu.addMenu("Proofread && Review")
        self.act_spell_walk = proof_sub.addAction("Spellcheck Walkthrough...", self.open_spellcheck_walkthrough, QKeySequence(sc["spellcheck_walkthrough"]))
        self.act_grammar = proof_sub.addAction("Check Prose, Tense && Craft...", self.run_grammar_check, QKeySequence(sc["grammar_check"]))
        self.act_antigravity = proof_sub.addAction("AI Deep Review...", self.open_antigravity_review, QKeySequence(sc["antigravity_review"]))
        proof_sub.addSeparator()
        self.toggle_spell_act = QAction("Live Spellcheck Underlines", self, checkable=True, checked=True)
        self.toggle_spell_act.triggered.connect(self.toggle_spellcheck)
        proof_sub.addAction(self.toggle_spell_act)
        self.smart_punct_act = QAction("Smart Punctuation (—, …, “ ”)", self, checkable=True, checked=self.smart_punctuation)
        self.smart_punct_act.triggered.connect(self.toggle_smart_punctuation)
        proof_sub.addAction(self.smart_punct_act)
        self.auto_minor_correct_act = QAction("Auto-Fix Apostrophes && Capitalisation", self, checkable=True, checked=self.auto_minor_correct)
        self.auto_minor_correct_act.triggered.connect(self.toggle_auto_minor_correct)
        proof_sub.addAction(self.auto_minor_correct_act)

        # 3. Goals
        goals_menu = menubar.addMenu("&Goals")
        self.act_sprint = goals_menu.addAction("Start / Stop Writing Sprint...", self.toggle_sprint, QKeySequence(sc["toggle_sprint"]))
        self.act_stats = goals_menu.addAction("Detailed Progress Report...", self.show_detailed_stats, QKeySequence(sc["detailed_stats"]))
        self.act_history = goals_menu.addAction("Writing History && Streak Heatmap...", self.show_history_window, QKeySequence(sc["history"]))
        self.act_balance = goals_menu.addAction("Chapter Length Balance...", self.open_chapter_balance_dialog)
        goals_menu.addSeparator()
        cfg_goals_sub = goals_menu.addMenu("Configure Goals")
        self.act_goals = cfg_goals_sub.addAction("Edit Daily / Weekly / Book Goals...", self.edit_goals, QKeySequence(sc["edit_goals"]))
        self.act_assign_meta = cfg_goals_sub.addAction("Set Assignment Word Cap && Due Date...", self.edit_assignment_meta)
        cfg_goals_sub.addAction("Set Daily Active Time Goal...", self.edit_time_goal)
        cfg_goals_sub.addAction("Add Backlogged Words...", self.add_backlog)

        # 4. View
        view_menu = menubar.addMenu("&View")
        layout_menu = view_menu.addMenu("Panels && Layout")
        self.toggle_left_act = QAction("Toggle Left Sidebar (Chapters)", self, checkable=True, checked=self._show_left_pane)
        self.toggle_left_act.setShortcut(QKeySequence(sc["toggle_left"]))
        self.toggle_left_act.triggered.connect(self.toggle_left_pane)
        layout_menu.addAction(self.toggle_left_act)
        self.toggle_notes_act = QAction("Toggle Right Notes Pane", self, checkable=True, checked=self._show_notes_pane)
        self.toggle_notes_act.setShortcut(QKeySequence(sc["toggle_notes"]))
        self.toggle_notes_act.triggered.connect(self.toggle_notes_pane)
        layout_menu.addAction(self.toggle_notes_act)
        layout_menu.addAction("Restore All Notes Tabs", self._restore_all_tabs)
        self.min_fmt_bar_act = QAction("Minimize Format Bar (Hover to Reveal)", self, checkable=True, checked=self.format_bar_minimized)
        self.min_fmt_bar_act.triggered.connect(lambda checked=False: self.set_format_bar_minimized(checked))
        layout_menu.addAction(self.min_fmt_bar_act)
        self.split_view_act = QAction("Side-by-Side Reference View", self, checkable=True, checked=False)
        self.split_view_act.setShortcut(QKeySequence(sc["split_view"]))
        self.split_view_act.triggered.connect(self.toggle_split_view)
        layout_menu.addAction(self.split_view_act)
        layout_menu.addSeparator()
        layout_menu.addAction("Swap Left && Right Panels", self.swap_side_panels)
        ch_pos_menu = layout_menu.addMenu("Chapters Sidebar")
        self._layout_acts = {}
        for pos, lbl in (("left", "Left"), ("right", "Right"), ("companion", "Companion Window (2nd Screen)")):
            a = QAction(lbl, self, checkable=True, checked=(self.panel_layout["chapters"] == pos))
            a.triggered.connect(lambda checked=False, p=pos: self.set_panel_location("chapters", p))
            ch_pos_menu.addAction(a)
            self._layout_acts[("chapters", pos)] = a
        nt_pos_menu = layout_menu.addMenu("Notes && Worldbuilding")
        for pos, lbl in (("left", "Left"), ("right", "Right"), ("bottom", "Bottom"), ("companion", "Companion Window (2nd Screen)")):
            a = QAction(lbl, self, checkable=True, checked=(self.panel_layout["notes"] == pos))
            a.triggered.connect(lambda checked=False, p=pos: self.set_panel_location("notes", p))
            nt_pos_menu.addAction(a)
            self._layout_acts[("notes", pos)] = a
        self.tl_pos_menu = layout_menu.addMenu("Story Timeline")
        for pos, lbl in (("bottom", "Dock at Bottom"), ("popout", "Pop-out Window"), ("companion", "Companion Window (2nd Screen)")):
            a = QAction(lbl, self, checkable=True, checked=(self.panel_layout["timeline"] == pos))
            a.triggered.connect(lambda checked=False, p=pos: self.set_panel_location("timeline", p))
            self.tl_pos_menu.addAction(a)
            self._layout_acts[("timeline", pos)] = a
        if _HAS_SARDINIA_MAP:
            self.act_map_companion = QAction("Sardinia Map in Companion Window (2nd Screen)", self, checkable=True, checked=self._map_in_companion)
            self.act_map_companion.triggered.connect(self.toggle_sardinia_map_companion)
            layout_menu.addAction(self.act_map_companion)
        if not IS_PUBLIC:
            self.act_spotify_bar = QAction("Spotify Mini-Player (Bottom Bar)", self, checkable=True, checked=self.show_spotify_bar)
            self.act_spotify_bar.triggered.connect(self.toggle_spotify_bar)
            layout_menu.addAction(self.act_spotify_bar)
        layout_menu.addSeparator()
        layout_menu.addAction("Send All Panels to Companion Window (2nd Screen)", self.send_all_panels_to_companion)
        layout_menu.addAction("Dock All Companion Panels Back", self.dock_all_companion_panels)
        layout_menu.addSeparator()
        layout_menu.addAction("Reset Default Layout", self.reset_panel_layout)

        zoom_sub = view_menu.addMenu("Zoom")
        zoom_sub.addAction("Zoom In", lambda: self.zoom_editor(1), QKeySequence("Ctrl+="))
        zoom_sub.addAction("Zoom Out", lambda: self.zoom_editor(-1), QKeySequence("Ctrl+-"))
        zoom_sub.addAction("Reset Zoom", self.reset_editor_zoom, QKeySequence("Ctrl+0"))
        view_menu.addSeparator()

        self.focus_act = QAction("Focus Mode (Hide Sidebars)", self, checkable=True, checked=False)
        self.focus_act.setShortcut(QKeySequence(sc["focus_mode"]))
        self.focus_act.triggered.connect(self.toggle_focus_mode)
        view_menu.addAction(self.focus_act)
        self.read_mode_act = QAction("Reading / Preview Mode", self, checkable=True, checked=False)
        self.read_mode_act.setShortcut(QKeySequence("Ctrl+Shift+V"))
        self.read_mode_act.triggered.connect(self.toggle_read_mode)
        view_menu.addAction(self.read_mode_act)
        self.corkboard_act = QAction("Corkboard / Synopsis Cards", self, checkable=True, checked=False)
        self.corkboard_act.triggered.connect(self.toggle_corkboard_mode)
        view_menu.addAction(self.corkboard_act)
        self.fullscreen_act = QAction("Fullscreen Window", self, checkable=True, checked=False)
        self.fullscreen_act.setShortcut(QKeySequence(sc["fullscreen"]))
        self.fullscreen_act.triggered.connect(self.toggle_fullscreen)
        view_menu.addAction(self.fullscreen_act)
        self.typewriter_act = QAction("Typewriter Scrolling", self, checkable=True, checked=self.typewriter_mode)
        self.typewriter_act.triggered.connect(self.toggle_typewriter_mode)
        view_menu.addAction(self.typewriter_act)
        self.dim_para_act = QAction("Dim Inactive Paragraphs", self, checkable=True, checked=self.dim_paragraphs)
        self.dim_para_act.triggered.connect(self.toggle_dim_paragraphs)
        view_menu.addAction(self.dim_para_act)
        self.act_refresh = view_menu.addAction("Full App Refresh", self.refresh_app, QKeySequence(sc["refresh_app"]))
        self.act_refresh.setShortcutContext(Qt.ApplicationShortcut)
        view_menu.addSeparator()

        theme_menu = view_menu.addMenu("Theme")
        for t_name in THEMES.keys():
            act = QAction(t_name, self)
            act.triggered.connect(lambda checked=False, n=t_name: self.apply_theme(n))
            theme_menu.addAction(act)
        view_menu.addAction(self.act_prefs)

        # 5. Help
        help_menu = menubar.addMenu("&Help")
        self.act_help = help_menu.addAction("User Guide && Keyboard Shortcuts...", self.show_help_window, QKeySequence(sc["help"]))
        self.act_report_bug = help_menu.addAction("Report a Bug / Log Issue...", self.open_bug_report_dialog)
        help_menu.addSeparator()
        self.act_check_updates = help_menu.addAction("Check for Updates...", self.check_for_updates_manual)
        self.act_auto_updates = QAction("Auto-Check for Updates on Launch", self, checkable=True, checked=self.auto_check_updates)
        self.act_auto_updates.triggered.connect(self.toggle_auto_check_updates)
        help_menu.addAction(self.act_auto_updates)
        help_menu.addSeparator()
        help_menu.addAction(f"About {PROFILE['app_name']}...", self.show_about_dialog)

        self._shortcut_actions = {
            "open_folder": self.act_open_folder,
            "save_now": self.act_save_now,
            "new_item": self.act_new_item,
            "export": self.act_export,
            "edit_goals": self.act_goals,
            "toggle_sprint": self.act_sprint,
            "detailed_stats": self.act_stats,
            "history": self.act_history,
            "find_in_doc": self.act_find_doc,
            "find_replace": self.act_find,
            "lookup": self.act_lookup,
            "story_timeline": self.act_timeline,
            "markers": self.act_markers,
            "source_library": self.act_sources,
            "antigravity_review": self.act_antigravity,
            "spellcheck_walkthrough": self.act_spell_walk,
            "grammar_check": self.act_grammar,
            "toggle_left": self.toggle_left_act,
            "toggle_notes": self.toggle_notes_act,
            "split_view": self.split_view_act,
            "focus_mode": self.focus_act,
            "fullscreen": self.fullscreen_act,
            "refresh_app": self.act_refresh,
            "preferences": self.act_prefs,
            "command_palette": self.act_palette,
            "help": self.act_help,
        }

        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(6, 6, 6, 4)
        main_layout.setSpacing(4)
        self.splitter = QSplitter(Qt.Horizontal)

        self.left_box = QWidget()
        left_layout = QVBoxLayout(self.left_box)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_hdr_row = QHBoxLayout()
        left_hdr_row.setContentsMargins(0, 0, 0, 0)
        self.left_hdr = QLabel("MANUSCRIPT ARCS & CHAPTERS")
        self.left_hdr.setMinimumWidth(0)
        self.left_hdr.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        left_hdr_row.addWidget(self.left_hdr, 1)
        self.left_popout_btn = QPushButton("↗")
        self.left_popout_btn.setToolTip("Move Chapters to Companion Window (2nd Screen)")
        self.left_popout_btn.setFixedSize(28, 26)
        self.left_popout_btn.setFocusPolicy(Qt.NoFocus)
        self.left_popout_btn.clicked.connect(lambda: self._toggle_panel_companion("chapters"))
        left_hdr_row.addWidget(self.left_popout_btn)
        self.left_hide_btn = QPushButton("«")
        self.left_hide_btn.setToolTip("Hide Chapters sidebar (Ctrl+Shift+S)")
        self.left_hide_btn.setFixedSize(30, 26)
        self.left_hide_btn.setFocusPolicy(Qt.NoFocus)
        self.left_hide_btn.clicked.connect(lambda: self.toggle_left_pane(False))
        left_hdr_row.addWidget(self.left_hide_btn)
        left_layout.addLayout(left_hdr_row)

        self.tree_filter_edit = QLineEdit()
        self.tree_filter_edit.setMinimumWidth(0)
        self.tree_filter_edit.setPlaceholderText("Filter chapters...")
        self.tree_filter_edit.setClearButtonEnabled(True)
        self.tree_filter_edit.textChanged.connect(self._filter_tree)
        left_layout.addWidget(self.tree_filter_edit)

        self.tree = ProjectTreeWidget(self)
        self.tree.setMinimumWidth(0)
        self.tree.setHeaderLabels(["Chapter", "Words", "Stage"])
        self.tree.setColumnWidth(0, 155)
        self.tree.setColumnWidth(1, 70)
        self.tree.itemClicked.connect(self.on_tree_clicked)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.on_tree_context_menu)
        left_layout.addWidget(self.tree)

        self.left_btn_bar = QWidget()
        self.left_btn_bar.setMinimumWidth(0)
        self.left_btn_bar.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        btn_row = QHBoxLayout(self.left_btn_bar)
        btn_row.setContentsMargins(0, 0, 0, 0)
        btn_row.setSpacing(4)
        self.new_ch_btn = QPushButton("+ Chapter")
        self.new_ch_btn.clicked.connect(self.create_new_chapter)
        self.new_lec_btn = QPushButton("+ Lecture")
        self.new_lec_btn.clicked.connect(self.create_new_lecture_note)
        self.new_lec_btn.setVisible(self.app_mode == "uni")
        self.status_btn = QPushButton("Set Stage")
        self.status_btn.clicked.connect(self.cycle_chapter_stage)
        self.up_btn = QPushButton("↑")
        self.up_btn.setFixedWidth(34)
        self.up_btn.clicked.connect(lambda: self.move_selected_chapter(-1))
        self.down_btn = QPushButton("↓")
        self.down_btn.setFixedWidth(34)
        self.down_btn.clicked.connect(lambda: self.move_selected_chapter(1))
        btn_row.addWidget(self.new_ch_btn)
        btn_row.addWidget(self.new_lec_btn)
        btn_row.addWidget(self.status_btn)
        btn_row.addWidget(self.up_btn)
        btn_row.addWidget(self.down_btn)
        left_layout.addWidget(self.left_btn_bar)

        self.center_box = QWidget()
        self.center_box.setMinimumWidth(0)
        center_layout = QVBoxLayout(self.center_box)
        center_layout.setContentsMargins(0, 0, 0, 0)
        banner_row = QHBoxLayout()
        banner_row.setContentsMargins(0, 0, 0, 0)
        banner_row.setSpacing(4)
        self.chapter_banner = QLabel("Open your folder (Ctrl+O) to begin writing")
        self.chapter_banner.setMinimumWidth(0)
        self.chapter_banner.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.stage_pill_btn = QPushButton("")
        self.stage_pill_btn.setToolTip("Click to change document stage")
        self.stage_pill_btn.setFocusPolicy(Qt.NoFocus)
        self.stage_pill_btn.setVisible(False)
        self.stage_pill_btn.clicked.connect(self._show_stage_pill_menu)
        self.outline_btn = QPushButton("Outline ▾")
        self.outline_btn.setToolTip("Jump to headings & scene breaks inside this document")
        self.outline_btn.setFocusPolicy(Qt.NoFocus)
        self.outline_btn.clicked.connect(self._show_outline_menu)
        banner_row.addWidget(self.chapter_banner, 1)
        banner_row.addWidget(self.stage_pill_btn)
        banner_row.addWidget(self.outline_btn)
        center_layout.addLayout(banner_row)

        # Compact in-world calendar & session recap strip (Campaign mode only)
        self.campaign_strip = QWidget()
        cs_lay = QHBoxLayout(self.campaign_strip)
        cs_lay.setContentsMargins(2, 0, 2, 0)
        cs_lay.setSpacing(4)
        self.cal_day_minus = QPushButton("-1d")
        self.cal_day_minus.setFixedWidth(34)
        self.cal_day_minus.setFocusPolicy(Qt.NoFocus)
        self.cal_day_minus.clicked.connect(lambda: self._step_campaign_day(-1))
        self.cal_date_edit = QLineEdit()
        self.cal_date_edit.setPlaceholderText("In-world date (e.g. Day 4 — Highsun)")
        self.cal_date_edit.setMaximumWidth(210)
        self.cal_date_edit.editingFinished.connect(self._save_campaign_strip)
        self.cal_day_plus = QPushButton("+1d")
        self.cal_day_plus.setFixedWidth(34)
        self.cal_day_plus.setFocusPolicy(Qt.NoFocus)
        self.cal_day_plus.clicked.connect(lambda: self._step_campaign_day(1))
        self.recap_edit = QLineEdit()
        self.recap_edit.setPlaceholderText("Previously on... (short session recap)")
        self.recap_edit.editingFinished.connect(self._save_campaign_strip)
        gm_btn = QPushButton("GM Tools")
        gm_btn.setFocusPolicy(Qt.NoFocus)
        gm_btn.clicked.connect(self.open_campaign_tools)
        cs_lay.addWidget(QLabel("Date:"))
        cs_lay.addWidget(self.cal_day_minus)
        cs_lay.addWidget(self.cal_date_edit)
        cs_lay.addWidget(self.cal_day_plus)
        cs_lay.addWidget(QLabel("Recap:"))
        cs_lay.addWidget(self.recap_edit, 1)
        cs_lay.addWidget(gm_btn)
        self.campaign_strip.setVisible(False)
        center_layout.addWidget(self.campaign_strip)

        self.sprint_bar = QProgressBar()
        self.sprint_bar.setFixedHeight(20)
        self.sprint_bar.setVisible(False)
        center_layout.addWidget(self.sprint_bar)

        self.format_bar = QScrollArea()
        self.format_bar.setFrameShape(QFrame.NoFrame)
        self.format_bar.setWidgetResizable(True)
        self.format_bar.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.format_bar.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.format_bar.setFixedHeight(34)
        self.format_bar.setMinimumWidth(0)
        self.format_bar.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        fmt_inner = QWidget()
        fmt_lay = QHBoxLayout(fmt_inner)
        fmt_lay.setContentsMargins(6, 3, 6, 3)
        fmt_lay.setSpacing(4)
        self.left_pane_btn = QPushButton("Chapters")
        self.left_pane_btn.setCheckable(True)
        self.left_pane_btn.setChecked(self._show_left_pane)
        self.left_pane_btn.setToolTip("Show / Hide left sidebar (Ctrl+Shift+S)")
        self.left_pane_btn.setFocusPolicy(Qt.NoFocus)
        self.left_pane_btn.toggled.connect(self.toggle_left_pane)
        fmt_lay.addWidget(self.left_pane_btn)
        self.fmt_sep0 = QFrame()
        self.fmt_sep0.setFrameShape(QFrame.VLine)
        self.fmt_sep0.setFrameShadow(QFrame.Plain)
        fmt_lay.addWidget(self.fmt_sep0)
        self.style_btns = {}
        for key, label, tip in [
            ("title", "Title", "Title (# )"),
            ("subtitle", "Subtitle", "Subtitle (## )"),
            ("heading3", "H3", "Heading 3 (### )"),
            ("body", "Main Text", "Normal Body Text"),
        ]:
            btn = QPushButton(label)
            btn.setToolTip(tip)
            btn.setFocusPolicy(Qt.NoFocus)
            btn.clicked.connect(lambda checked=False, k=key: self.apply_block_style(k))
            self.style_btns[key] = btn
            fmt_lay.addWidget(btn)

        self.fmt_sep1 = QFrame()
        self.fmt_sep1.setFrameShape(QFrame.VLine)
        self.fmt_sep1.setFrameShadow(QFrame.Plain)
        fmt_lay.addWidget(self.fmt_sep1)

        self.align_btns = {}
        for key, tip in [("left", "Align Left"), ("center", "Align Center"), ("right", "Align Right"), ("justify", "Justify")]:
            btn = QPushButton()
            btn.setToolTip(tip)
            btn.setFixedSize(30, 26)
            btn.setIconSize(QSize(16, 16))
            btn.setFocusPolicy(Qt.NoFocus)
            btn.clicked.connect(lambda checked=False, k=key: self.apply_block_alignment(k))
            self.align_btns[key] = btn
            fmt_lay.addWidget(btn)

        self.fmt_sep2 = QFrame()
        self.fmt_sep2.setFrameShape(QFrame.VLine)
        self.fmt_sep2.setFrameShadow(QFrame.Plain)
        fmt_lay.addWidget(self.fmt_sep2)

        self.inline_btns = []
        for label, tip, cb, bold_f, italic_f, strike_f in [
            ("B", "Bold (**text**)", lambda: self.toggle_inline_wrap("**"), True, False, False),
            ("I", "Italic (*text*)", lambda: self.toggle_inline_wrap("*"), False, True, False),
            ("S", "Strikethrough (~~text~~)", lambda: self.toggle_inline_wrap("~~"), False, False, True),
            ("”", "Blockquote (> )", lambda: self.toggle_line_prefix("> "), False, False, False),
            ("•", "Bullet List (- )", lambda: self.toggle_line_prefix("- "), False, False, False),
            ("1.", "Numbered List (1. )", lambda: self.toggle_line_prefix("1. "), False, False, False),
            ("―", "Insert Scene Break (---)", self.insert_scene_break, False, False, False),
        ]:
            ib = QPushButton(label)
            ib.setToolTip(tip)
            ib.setFixedSize(28, 26)
            ib.setFocusPolicy(Qt.NoFocus)
            f = QFont("Sans", 10)
            f.setBold(bold_f)
            f.setItalic(italic_f)
            f.setStrikeOut(strike_f)
            ib.setFont(f)
            ib.clicked.connect(lambda checked=False, fn=cb: fn())
            self.inline_btns.append(ib)
            fmt_lay.addWidget(ib)

        fmt_lay.addStretch(1)
        self.read_mode_btn = QPushButton("Read")
        self.read_mode_btn.setCheckable(True)
        self.read_mode_btn.setToolTip("Toggle Reading / Preview Mode (Ctrl+Shift+V)")
        self.read_mode_btn.setFocusPolicy(Qt.NoFocus)
        self.read_mode_btn.toggled.connect(self.toggle_read_mode)
        fmt_lay.addWidget(self.read_mode_btn)
        self.corkboard_btn = QPushButton("Corkboard")
        self.corkboard_btn.setCheckable(True)
        self.corkboard_btn.setToolTip("Toggle Corkboard / Synopsis Cards view")
        self.corkboard_btn.setFocusPolicy(Qt.NoFocus)
        self.corkboard_btn.toggled.connect(self.toggle_corkboard_mode)
        fmt_lay.addWidget(self.corkboard_btn)
        self.split_btn = QPushButton("Split")
        self.split_btn.setCheckable(True)
        self.split_btn.setToolTip("Toggle side-by-side reference view (Ctrl+\\)")
        self.split_btn.setFocusPolicy(Qt.NoFocus)
        self.split_btn.clicked.connect(lambda: self.split_view_act.trigger())
        fmt_lay.addWidget(self.split_btn)
        self.styles_cfg_btn = QPushButton("Aa Styles")
        self.styles_cfg_btn.setToolTip("Customize Title, Subtitle & Main Text fonts and sizes (also in View menu)")
        self.styles_cfg_btn.setFocusPolicy(Qt.NoFocus)
        self.styles_cfg_btn.clicked.connect(self.configure_typography)
        fmt_lay.addWidget(self.styles_cfg_btn)
        self.notes_pane_btn = QPushButton("Notes")
        self.notes_pane_btn.setCheckable(True)
        self.notes_pane_btn.setChecked(self._show_notes_pane)
        self.notes_pane_btn.setToolTip("Show / Hide Worldbuilding & Notes pane (Ctrl+Shift+N)")
        self.notes_pane_btn.setFocusPolicy(Qt.NoFocus)
        self.notes_pane_btn.toggled.connect(self.toggle_notes_pane)
        fmt_lay.addWidget(self.notes_pane_btn)
        self.timeline_pane_btn = QPushButton("Timeline")
        self.timeline_pane_btn.setCheckable(True)
        self.timeline_pane_btn.setChecked(self._show_timeline_dock)
        self.timeline_pane_btn.setToolTip("Show / Hide Story Timeline (Ctrl+Shift+T)")
        self.timeline_pane_btn.setFocusPolicy(Qt.NoFocus)
        self.timeline_pane_btn.toggled.connect(self._on_timeline_btn_toggled)
        fmt_lay.addWidget(self.timeline_pane_btn)
        self.fmt_min_btn = QPushButton("▲")
        self.fmt_min_btn.setFixedSize(24, 24)
        self.fmt_min_btn.setFocusPolicy(Qt.NoFocus)
        self.fmt_min_btn.setToolTip("Minimize format bar (hover to reveal)")
        self.fmt_min_btn.clicked.connect(self._on_fmt_min_btn_clicked)
        fmt_lay.addWidget(self.fmt_min_btn)
        self.format_bar.setWidget(fmt_inner)

        self.format_bar_host = QWidget()
        self.format_bar_host.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.format_bar_host.setMouseTracking(True)
        self.format_bar_host.installEventFilter(self)
        fbh_lay = QVBoxLayout(self.format_bar_host)
        fbh_lay.setContentsMargins(0, 0, 0, 0)
        fbh_lay.setSpacing(0)
        fbh_lay.addWidget(self.format_bar)
        self.format_bar_strip = QPushButton("▾  Format Bar")
        self.format_bar_strip.setFixedHeight(16)
        self.format_bar_strip.setFocusPolicy(Qt.NoFocus)
        self.format_bar_strip.setMouseTracking(True)
        self.format_bar_strip.setToolTip("Hover to reveal format bar, or click to pin open")
        self.format_bar_strip.installEventFilter(self)
        self.format_bar_strip.clicked.connect(lambda: self.set_format_bar_minimized(False))
        fbh_lay.addWidget(self.format_bar_strip)
        center_layout.addWidget(self.format_bar_host)
        self._apply_format_bar_visibility()
        self._sync_format_bar_minimized_ui()

        # Inline in-document Find & Replace bar (Ctrl+F)
        self.find_bar = QWidget()
        self.find_bar.setVisible(False)
        fb_lay = QHBoxLayout(self.find_bar)
        fb_lay.setContentsMargins(6, 3, 6, 3)
        fb_lay.setSpacing(4)
        fb_lay.addWidget(QLabel("Find:"))
        self.doc_find_edit = QLineEdit()
        self.doc_find_edit.setPlaceholderText("Find in current document...")
        self.doc_find_edit.textChanged.connect(self._update_doc_find_count)
        self.doc_find_edit.returnPressed.connect(lambda: self.find_in_doc(forward=True))
        self.doc_find_edit.installEventFilter(self)
        fb_lay.addWidget(self.doc_find_edit, 2)
        self.doc_find_cnt = QLabel("0/0")
        fb_lay.addWidget(self.doc_find_cnt)
        prev_f_btn = QPushButton("↑")
        prev_f_btn.setFixedWidth(28)
        prev_f_btn.setStyleSheet("padding: 0px;")
        prev_f_btn.clicked.connect(lambda: self.find_in_doc(forward=False))
        next_f_btn = QPushButton("↓")
        next_f_btn.setFixedWidth(28)
        next_f_btn.setStyleSheet("padding: 0px;")
        next_f_btn.clicked.connect(lambda: self.find_in_doc(forward=True))
        fb_lay.addWidget(prev_f_btn)
        fb_lay.addWidget(next_f_btn)
        fb_lay.addWidget(QLabel("Replace:"))
        self.doc_repl_edit = QLineEdit()
        self.doc_repl_edit.setPlaceholderText("Replace with...")
        self.doc_repl_edit.installEventFilter(self)
        fb_lay.addWidget(self.doc_repl_edit, 2)
        rep_one_btn = QPushButton("Replace")
        rep_one_btn.clicked.connect(self.replace_in_doc_one)
        rep_all_btn = QPushButton("All")
        rep_all_btn.clicked.connect(self.replace_in_doc_all)
        close_f_btn = QPushButton("×")
        close_f_btn.setFixedWidth(26)
        close_f_btn.setStyleSheet("padding: 0px; font-size: 14px;")
        close_f_btn.clicked.connect(self.close_find_bar)
        fb_lay.addWidget(rep_one_btn)
        fb_lay.addWidget(rep_all_btn)
        fb_lay.addWidget(close_f_btn)
        center_layout.addWidget(self.find_bar)

        self.editor_splitter = QSplitter(Qt.Horizontal)

        self.editor_wrap = QWidget()
        ed_wrap_lay = QHBoxLayout(self.editor_wrap)
        ed_wrap_lay.setContentsMargins(0, 0, 0, 0)
        ed_wrap_lay.addStretch(1)
        self.editor = QTextEdit()
        self.editor.setFont(QFont(self.editor_font_family, self.editor_font_size))
        self.editor.setMaximumWidth(self.editor_max_width)
        self.editor.setMinimumWidth(min(220, self.editor_max_width))
        self.editor.setPlaceholderText("Start writing here...")
        self.editor.textChanged.connect(self.on_editor_changed)
        self.editor.cursorPositionChanged.connect(self._sync_format_bar)
        self.editor.cursorPositionChanged.connect(self._apply_typewriter_scroll)
        self.editor.cursorPositionChanged.connect(self._apply_paragraph_dimming)
        self.editor.selectionChanged.connect(self._update_selection_word_count)
        self.editor.installEventFilter(self)
        self.editor.viewport().installEventFilter(self)
        self.highlighter = SpellHighlighter(
            self.editor.document(),
            text_styles=self.text_styles,
            muted_color=THEMES[self.current_theme]["muted"],
            bg_color=THEMES[self.current_theme]["bg_main"],
        )
        self.editor.setContextMenuPolicy(Qt.CustomContextMenu)
        self.editor.customContextMenuRequested.connect(self.on_editor_context_menu)
        self.preview_page = QWidget()
        pp_lay = QVBoxLayout(self.preview_page)
        pp_lay.setContentsMargins(0, 0, 0, 0)
        pp_lay.setSpacing(4)
        self.wiki_nav_bar = QWidget()
        self.wiki_nav_bar.setVisible(False)
        wnb_lay = QHBoxLayout(self.wiki_nav_bar)
        wnb_lay.setContentsMargins(6, 4, 6, 4)
        wnb_lay.setSpacing(6)
        self.wiki_back_btn = QPushButton("←")
        self.wiki_back_btn.setFixedSize(26, 24)
        self.wiki_back_btn.setStyleSheet("padding: 0px;")
        self.wiki_back_btn.setToolTip("Back")
        self.wiki_back_btn.setEnabled(False)
        self.wiki_back_btn.clicked.connect(self._wiki_go_back)
        self.wiki_fwd_btn = QPushButton("→")
        self.wiki_fwd_btn.setFixedSize(26, 24)
        self.wiki_fwd_btn.setStyleSheet("padding: 0px;")
        self.wiki_fwd_btn.setToolTip("Forward")
        self.wiki_fwd_btn.setEnabled(False)
        self.wiki_fwd_btn.clicked.connect(self._wiki_go_forward)
        self.wiki_home_btn = QPushButton("Home")
        self.wiki_home_btn.setToolTip("Go to Wiki Home / Index page")
        self.wiki_home_btn.clicked.connect(self._wiki_go_home)
        self.wiki_breadcrumb_lbl = QLabel("")
        self.wiki_breadcrumb_lbl.setMinimumWidth(0)
        self.wiki_breadcrumb_lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.wiki_search_btn = QPushButton("Search Vault")
        self.wiki_search_btn.clicked.connect(self.open_project_search)
        self.wiki_edit_btn = QPushButton("Edit Page")
        self.wiki_edit_btn.clicked.connect(lambda: self.toggle_read_mode(False))
        self._wiki_back_sc = QShortcut(QKeySequence("Alt+Left"), self)
        self._wiki_back_sc.activated.connect(lambda: self._wiki_go_back() if (self.app_mode == "wiki" and self._read_mode) else None)
        self._wiki_fwd_sc = QShortcut(QKeySequence("Alt+Right"), self)
        self._wiki_fwd_sc.activated.connect(lambda: self._wiki_go_forward() if (self.app_mode == "wiki" and self._read_mode) else None)
        wnb_lay.addWidget(self.wiki_back_btn)
        wnb_lay.addWidget(self.wiki_fwd_btn)
        wnb_lay.addWidget(self.wiki_home_btn)
        wnb_lay.addWidget(self.wiki_breadcrumb_lbl, 1)
        wnb_lay.addWidget(self.wiki_search_btn)
        wnb_lay.addWidget(self.wiki_edit_btn)
        pp_lay.addWidget(self.wiki_nav_bar)
        self.preview_browser = QTextBrowser()
        self.preview_browser.setOpenLinks(False)
        self.preview_browser.setOpenExternalLinks(False)
        self.preview_browser.setMinimumWidth(min(220, self.editor_max_width))
        self.preview_browser.setMaximumWidth(self.editor_max_width)
        self.preview_browser.anchorClicked.connect(self._on_preview_anchor_clicked)
        pp_lay.addWidget(self.preview_browser, 1)
        self.editor_stack = QStackedWidget()
        self.editor_stack.setMinimumWidth(min(220, self.editor_max_width))
        self.editor_stack.setMaximumWidth(self.editor_max_width)
        self.editor_stack.addWidget(self.editor)
        self.editor_stack.addWidget(self.preview_page)
        ed_wrap_lay.addWidget(self.editor_stack, 10)
        ed_wrap_lay.addStretch(1)
        self.editor_splitter.addWidget(self.editor_wrap)

        # Side-by-side read-only Reference pane
        self.ref_pane = QWidget()
        self.ref_pane.setVisible(False)
        ref_lay = QVBoxLayout(self.ref_pane)
        ref_lay.setContentsMargins(4, 0, 0, 0)
        ref_lay.setSpacing(4)
        ref_top = QHBoxLayout()
        ref_top.addWidget(QLabel("Reference:"))
        self.ref_combo = QComboBox()
        self.ref_combo.currentIndexChanged.connect(self._load_ref_document)
        ref_top.addWidget(self.ref_combo, 1)
        self.ref_close_btn = QPushButton("×")
        self.ref_close_btn.setFixedSize(26, 24)
        self.ref_close_btn.setToolTip("Close Split Reference View")
        self.ref_close_btn.setStyleSheet("padding: 0px; font-size: 14px;")
        self.ref_close_btn.clicked.connect(lambda: self.split_view_act.setChecked(False) or self.toggle_split_view(False))
        ref_top.addWidget(self.ref_close_btn)
        ref_lay.addLayout(ref_top)
        self.ref_viewer = QTextEdit()
        self.ref_viewer.setReadOnly(True)
        self.ref_viewer.setFont(QFont(self.editor_font_family, max(10, self.editor_font_size - 1)))
        self.ref_viewer.setPlaceholderText("Select any lecture note, chapter, map image, or handout above to view side-by-side...")

        self.ref_img_wrap = QWidget()
        ri_lay = QVBoxLayout(self.ref_img_wrap)
        ri_lay.setContentsMargins(0, 0, 0, 0)
        ri_bar = QHBoxLayout()
        for lbl, delta in (("−", -0.2), ("+", 0.2)):
            zb = QPushButton(lbl)
            zb.setFixedWidth(28)
            zb.setStyleSheet("padding: 0px;")
            zb.clicked.connect(lambda checked=False, d=delta: self._zoom_ref_image(d))
            ri_bar.addWidget(zb)
        fit_b = QPushButton("Fit")
        fit_b.clicked.connect(lambda: self._zoom_ref_image(0, reset=True))
        ri_bar.addWidget(fit_b)
        ri_bar.addStretch(1)
        ri_lay.addLayout(ri_bar)
        self.ref_image_scroll = QScrollArea()
        self.ref_image_scroll.setWidgetResizable(True)
        self.ref_image_lbl = QLabel()
        self.ref_image_lbl.setAlignment(Qt.AlignCenter)
        self.ref_image_scroll.setWidget(self.ref_image_lbl)
        ri_lay.addWidget(self.ref_image_scroll, 1)
        self._ref_image_pixmap = None
        self._ref_image_zoom = 1.0

        self.ref_stack = QStackedWidget()
        self.ref_stack.addWidget(self.ref_viewer)
        self.ref_stack.addWidget(self.ref_img_wrap)
        ref_lay.addWidget(self.ref_stack, 1)
        self.editor_splitter.addWidget(self.ref_pane)
        self.editor_splitter.setSizes([520, 360])
        self.corkboard_widget = CorkboardWidget(
            self,
            on_open_file=self._open_from_corkboard,
            on_close=lambda: self.toggle_corkboard_mode(False),
        )
        self.center_stack = QStackedWidget()
        self.center_stack.setMinimumWidth(0)
        self.center_stack.addWidget(self.editor_splitter)
        self.center_stack.addWidget(self.corkboard_widget)
        center_layout.addWidget(self.center_stack, 1)

        # First-run / empty-project Welcome panel
        self.welcome_box = QWidget()
        w_lay = QVBoxLayout(self.welcome_box)
        w_lay.addStretch(2)
        self.welcome_icon = QLabel()
        self.welcome_icon.setAlignment(Qt.AlignCenter)
        app_pm = _load_app_icon().pixmap(84, 84)
        if not app_pm.isNull():
            self.welcome_icon.setPixmap(app_pm)
        w_lay.addWidget(self.welcome_icon)
        w_lay.addSpacing(4)
        self.welcome_title = QLabel(f"Welcome to {PROFILE['app_name']}")
        self.welcome_title.setAlignment(Qt.AlignCenter)
        self.welcome_title.setFont(QFont("Georgia", 22, QFont.Bold))
        w_lay.addWidget(self.welcome_title)
        self.welcome_sub = QLabel(PROFILE["welcome_subtitle"])
        self.welcome_sub.setAlignment(Qt.AlignCenter)
        self.welcome_sub.setWordWrap(True)
        w_lay.addWidget(self.welcome_sub)
        w_lay.addSpacing(14)

        w_open_row = QHBoxLayout()
        w_open_row.addStretch(1)
        w_open = QPushButton("Open Existing Folder...")
        w_open.setMinimumHeight(34)
        w_open.clicked.connect(self.choose_project_folder)
        w_open_row.addWidget(w_open)
        w_open_row.addStretch(1)
        w_lay.addLayout(w_open_row)
        w_lay.addSpacing(8)

        w_btns = QGridLayout()
        w_btns.setSpacing(6)
        self._welcome_mode_btns = {}
        _short_labels = {
            "book": "New Novel...",
            "uni": "New University...",
            "campaign": "New TTRPG...",
            "journal": "New Journal...",
            "screenplay": "New Script...",
            "short_story": "New Story...",
            "research": "New Thesis...",
            "poetry": "New Poetry...",
            "blog": "New Blog...",
            "wiki": "New Wiki...",
            "narrative": "New Narrative...",
        }
        for idx, m_id in enumerate(MODE_ORDER):
            btn = QPushButton(_short_labels.get(m_id, f"New {m_id.title()}..."))
            btn.setMinimumHeight(30)
            ic_p = _asset_path(f"mode_{m_id}.svg")
            if os.path.exists(ic_p):
                btn.setIcon(QIcon(ic_p))
                btn.setIconSize(QSize(16, 16))
            btn.clicked.connect(lambda checked=False, mid=m_id: self.create_starter_project(mid))
            self._welcome_mode_btns[m_id] = btn
            w_btns.addWidget(btn, idx // 4, idx % 4)
        w_btns_wrap = QHBoxLayout()
        w_btns_wrap.addStretch(1)
        w_btns_wrap.addLayout(w_btns)
        w_btns_wrap.addStretch(1)
        w_lay.addLayout(w_btns_wrap)
        self.welcome_recent_box = QWidget()
        self.welcome_recent_lay = QVBoxLayout(self.welcome_recent_box)
        self.welcome_recent_lay.setContentsMargins(0, 10, 0, 0)
        self.welcome_recent_lay.setSpacing(4)
        w_lay.addWidget(self.welcome_recent_box)
        self._rebuild_welcome_recent()
        w_lay.addSpacing(12)
        self.welcome_hints = QLabel("Ctrl+O Open  •  Ctrl+P Command Palette  •  F7 Prose Check  •  F11 Focus Mode  •  F1 Help")
        self.welcome_hints.setAlignment(Qt.AlignCenter)
        w_lay.addWidget(self.welcome_hints)
        w_lay.addStretch(3)
        center_layout.addWidget(self.welcome_box, 1)

        self.notes_box = QWidget()
        notes_layout = QVBoxLayout(self.notes_box)
        notes_layout.setContentsMargins(0, 0, 0, 0)
        notes_hdr_row = QHBoxLayout()
        notes_hdr_row.setContentsMargins(0, 0, 0, 0)
        self.notes_hdr = QLabel("WORLDBUILDING & RESEARCH NOTES")
        self.notes_hdr.setMinimumWidth(0)
        self.notes_hdr.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        notes_hdr_row.addWidget(self.notes_hdr, 1)
        self.reopen_tabs_btn = QPushButton("+ Tabs")
        self.reopen_tabs_btn.setToolTip("Reopen closed tabs or restore all tabs")
        self.reopen_tabs_btn.setFocusPolicy(Qt.NoFocus)
        self.reopen_tabs_btn.clicked.connect(self._show_reopen_tabs_menu)
        notes_hdr_row.addWidget(self.reopen_tabs_btn)
        self.notes_popout_btn = QPushButton("↗")
        self.notes_popout_btn.setToolTip("Move Notes & Worldbuilding to Companion Window (2nd Screen)")
        self.notes_popout_btn.setFixedSize(28, 26)
        self.notes_popout_btn.setFocusPolicy(Qt.NoFocus)
        self.notes_popout_btn.clicked.connect(lambda: self._toggle_panel_companion("notes"))
        notes_hdr_row.addWidget(self.notes_popout_btn)
        self.notes_hide_btn = QPushButton("»")
        self.notes_hide_btn.setToolTip("Hide Notes & Worldbuilding pane (Ctrl+Shift+N)")
        self.notes_hide_btn.setFixedSize(30, 26)
        self.notes_hide_btn.setFocusPolicy(Qt.NoFocus)
        self.notes_hide_btn.clicked.connect(lambda: self.toggle_notes_pane(False))
        notes_hdr_row.addWidget(self.notes_hide_btn)
        notes_layout.addLayout(notes_hdr_row)

        self.notes_tabs = QTabWidget()
        self.notes_tabs.setTabBar(_ExpandingActiveTabBar(self.notes_tabs))
        self.notes_tabs.setTabsClosable(True)
        self.notes_tabs.setUsesScrollButtons(True)
        self.notes_tabs.setElideMode(Qt.ElideRight)
        self.notes_tabs.tabCloseRequested.connect(self._close_top_tab)

        self.chapter_note_tab = QWidget()
        ch_note_lay = QVBoxLayout(self.chapter_note_tab)
        ch_note_lay.setContentsMargins(0, 4, 0, 0)
        self.chapter_note_lbl = QLabel("Select a chapter to view its notes")
        self.chapter_note_lbl.setWordWrap(True)
        ch_note_lay.addWidget(self.chapter_note_lbl)
        self.chapter_note_editor = QTextEdit()
        self.chapter_note_editor.setFont(QFont("Sans", 11))
        self.chapter_note_editor.setPlaceholderText("Notes for this chapter...")
        self.chapter_note_editor.setEnabled(False)
        self.chapter_note_editor.textChanged.connect(self.save_chapter_note)
        ch_note_lay.addWidget(self.chapter_note_editor)
        self.notes_tabs.addTab(self.chapter_note_tab, "Chapter Notes")
        self.notes_tabs.setTabToolTip(self.notes_tabs.indexOf(self.chapter_note_tab), "Chapter Notes")

        self.world_tab = QWidget()
        world_lay = QVBoxLayout(self.world_tab)
        world_lay.setContentsMargins(0, 4, 0, 0)
        self.world_tabs = QTabWidget()
        self.world_tabs.setTabBar(_ExpandingActiveTabBar(self.world_tabs))
        self.world_tabs.setTabsClosable(True)
        self.world_tabs.setUsesScrollButtons(True)
        self.world_tabs.setElideMode(Qt.ElideRight)
        self.world_tabs.tabCloseRequested.connect(self._close_sub_tab)
        self._sub_tab_defs = []
        for key, label in [("characters", "Characters"), ("timeline", "Timeline"), ("lore", "Locations & Lore"), ("general", "General")]:
            te = QTextEdit()
            te.setFont(QFont("Sans", 11))
            te.setPlaceholderText(f"{label} notes...")
            te.textChanged.connect(lambda k=key: self.save_note_tab(k))
            self.note_editors[key] = te
            t_idx = self.world_tabs.addTab(te, _qt_amp(label))
            self.world_tabs.setTabToolTip(t_idx, label)
            self._sub_tab_defs.append((key, te))

        self.world_vault_tab = QWidget()
        wv_lay = QVBoxLayout(self.world_vault_tab)
        wv_lay.setContentsMargins(0, 4, 0, 0)
        wv_lay.setSpacing(4)
        wv_btn_row = QHBoxLayout()
        wv_btn_row.setContentsMargins(0, 0, 0, 0)
        wv_btn_row.setSpacing(4)
        wv_new_file_btn = QPushButton("+ File")
        wv_new_file_btn.setMinimumWidth(0)
        wv_new_file_btn.clicked.connect(lambda: self._create_world_vault_file())
        wv_new_dir_btn = QPushButton("+ Folder")
        wv_new_dir_btn.setMinimumWidth(0)
        wv_new_dir_btn.clicked.connect(lambda: self._create_world_vault_folder())
        wv_btn_row.addWidget(wv_new_file_btn)
        wv_btn_row.addWidget(wv_new_dir_btn)
        wv_btn_row.addStretch(1)
        wv_lay.addLayout(wv_btn_row)
        wv_split = QSplitter(Qt.Vertical)
        wv_split.setChildrenCollapsible(False)
        self.world_vault_tree = QTreeWidget()
        self.world_vault_tree.setHeaderLabels(["Worldbuilding Files"])
        self.world_vault_tree.setMinimumWidth(0)
        self.world_vault_tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.world_vault_tree.customContextMenuRequested.connect(self._on_world_vault_context_menu)
        self.world_vault_tree.itemClicked.connect(self._on_world_vault_item_clicked)
        wv_split.addWidget(self.world_vault_tree)
        self.world_vault_editor = QTextEdit()
        self.world_vault_editor.setFont(QFont("Sans", 11))
        self.world_vault_editor.setMinimumWidth(0)
        self.world_vault_editor.setPlaceholderText("Select or create a file above (supports nested folders)...")
        self.world_vault_editor.setEnabled(False)
        self.world_vault_editor.textChanged.connect(self._save_world_vault_file)
        wv_split.addWidget(self.world_vault_editor)
        wv_split.setSizes([150, 260])
        wv_lay.addWidget(wv_split, 1)
        self.world_tabs.addTab(self.world_vault_tab, "Folders")
        self.world_tabs.setTabToolTip(self.world_tabs.indexOf(self.world_vault_tab), "Folders")
        self._sub_tab_defs.append(("vault", self.world_vault_tab))
        world_lay.addWidget(self.world_tabs)

        self.apa_bar = QWidget()
        apa_lay = QGridLayout(self.apa_bar)
        apa_lay.setContentsMargins(0, 4, 0, 0)
        apa_lay.setSpacing(4)
        cite_btn = QPushButton("+ APA Cite")
        cite_btn.clicked.connect(self.insert_apa_citation)
        ref_btn = QPushButton("+ APA Ref")
        ref_btn.clicked.connect(self.open_apa_helper)
        self.apa_src_btn = QPushButton("Source Library")
        self.apa_src_btn.clicked.connect(self.open_source_library)
        self.apa_sort_btn = QPushButton("Sort Refs A–Z")
        self.apa_sort_btn.clicked.connect(self.sort_references_az)
        self.apa_fn_btn = QPushButton("+ Footnote")
        self.apa_fn_btn.clicked.connect(self.insert_footnote)
        apa_lay.addWidget(cite_btn, 0, 0)
        apa_lay.addWidget(ref_btn, 0, 1)
        apa_lay.addWidget(self.apa_src_btn, 1, 0)
        apa_lay.addWidget(self.apa_sort_btn, 1, 1)
        apa_lay.addWidget(self.apa_fn_btn, 2, 0, 1, 2)
        self.apa_bar.setVisible(False)
        world_lay.addWidget(self.apa_bar)

        self.notes_tabs.addTab(self.world_tab, "Worldbuilding")
        self.notes_tabs.setTabToolTip(self.notes_tabs.indexOf(self.world_tab), "Worldbuilding")

        self.outline_tab = QWidget()
        out_lay = QVBoxLayout(self.outline_tab)
        out_lay.setContentsMargins(0, 4, 0, 0)
        out_lay.setSpacing(4)
        self.outline_hint_lbl = QLabel("Headings & footnotes in current document:")
        self.outline_hint_lbl.setWordWrap(True)
        out_lay.addWidget(self.outline_hint_lbl)
        self.outline_list = QListWidget()
        self.outline_list.setMinimumWidth(0)
        self.outline_list.itemClicked.connect(self._on_outline_item_clicked)
        out_lay.addWidget(self.outline_list, 1)
        self.notes_tabs.addTab(self.outline_tab, "Outline")
        self.notes_tabs.setTabToolTip(self.notes_tabs.indexOf(self.outline_tab), "Outline")

        self._top_tab_defs = [
            ("chapter_notes", self.chapter_note_tab),
            ("worldbuilding", self.world_tab),
            ("outline", self.outline_tab),
        ]
        notes_layout.addWidget(self.notes_tabs)

        self.left_box.setMinimumWidth(0)
        self.notes_box.setMinimumWidth(0)
        self.splitter.setMinimumWidth(0)
        self.splitter.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)

        top_wrap = QWidget()
        top_wrap.setMinimumWidth(0)
        top_wrap.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        body_row = QHBoxLayout(top_wrap)
        body_row.setContentsMargins(0, 0, 0, 0)
        body_row.setSpacing(2)

        self.left_expand_btn = QPushButton("▸")
        self.left_expand_btn.setToolTip("Expand Left Panel")
        self.left_expand_btn.setFixedWidth(24)
        self.left_expand_btn.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self.left_expand_btn.setFocusPolicy(Qt.NoFocus)
        self.left_expand_btn.clicked.connect(lambda: self._expand_side("left"))

        self.right_expand_btn = QPushButton("◂")
        self.right_expand_btn.setToolTip("Expand Right Panel")
        self.right_expand_btn.setFixedWidth(24)
        self.right_expand_btn.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self.right_expand_btn.setFocusPolicy(Qt.NoFocus)
        self.right_expand_btn.clicked.connect(lambda: self._expand_side("right"))

        body_row.addWidget(self.left_expand_btn)
        body_row.addWidget(self.splitter, 1)
        body_row.addWidget(self.right_expand_btn)

        # Bottom dock panel (holds Story Timeline and/or Notes & Worldbuilding when docked at bottom)
        self.bottom_dock = QWidget()
        self.bottom_dock.setMinimumWidth(0)
        self.bottom_dock.setMinimumHeight(0)
        self.bottom_dock.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        bd_lay = QVBoxLayout(self.bottom_dock)
        bd_lay.setContentsMargins(0, 2, 0, 0)
        bd_lay.setSpacing(2)
        bd_hdr = QHBoxLayout()
        bd_hdr.setContentsMargins(2, 0, 2, 0)
        self.bottom_hdr = QLabel("BOTTOM PANEL")
        bd_hdr.addWidget(self.bottom_hdr, 1)
        self.bd_hide_btn = QPushButton("▾")
        self.bd_hide_btn.setToolTip("Hide Bottom Panel")
        self.bd_hide_btn.setFixedSize(32, 24)
        self.bd_hide_btn.setFocusPolicy(Qt.NoFocus)
        self.bd_hide_btn.clicked.connect(self._hide_bottom_dock)
        bd_hdr.addWidget(self.bd_hide_btn)
        bd_lay.addLayout(bd_hdr)
        self.bottom_tabs = QTabWidget()
        self.bottom_tabs.setMinimumWidth(0)
        self.bottom_tabs.setUsesScrollButtons(True)
        self.bottom_tabs.setElideMode(Qt.ElideRight)
        bd_lay.addWidget(self.bottom_tabs, 1)

        self.v_splitter = QSplitter(Qt.Vertical)
        self.v_splitter.setMinimumWidth(0)
        self.v_splitter.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.v_splitter.addWidget(top_wrap)
        self.v_splitter.addWidget(self.bottom_dock)
        self.v_splitter.setStretchFactor(0, 4)
        self.v_splitter.setStretchFactor(1, 1)
        self.v_splitter.setSizes([620, 220])

        self.bottom_expand_btn = QPushButton("▴")
        self.bottom_expand_btn.setToolTip("Expand Bottom Panel (Timeline / Notes)")
        self.bottom_expand_btn.setFixedHeight(24)
        self.bottom_expand_btn.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.bottom_expand_btn.setFocusPolicy(Qt.NoFocus)
        self.bottom_expand_btn.clicked.connect(self._expand_bottom_dock)

        self.workspace_bar = QWidget()
        self.workspace_bar.setFixedHeight(32)
        self.workspace_bar.setMinimumWidth(0)
        self.workspace_bar.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        ws_lay = QHBoxLayout(self.workspace_bar)
        ws_lay.setContentsMargins(2, 0, 2, 0)
        ws_lay.setSpacing(4)
        self.workspace_tabs = QTabBar()
        self.workspace_tabs.setDocumentMode(True)
        self.workspace_tabs.setDrawBase(False)
        self.workspace_tabs.setExpanding(False)
        self.workspace_tabs.setMovable(True)
        self.workspace_tabs.setTabsClosable(True)
        self.workspace_tabs.setUsesScrollButtons(True)
        self.workspace_tabs.setElideMode(Qt.ElideRight)
        self.workspace_tabs.setMinimumWidth(0)
        self.workspace_tabs.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.workspace_tabs.setContextMenuPolicy(Qt.CustomContextMenu)
        self.workspace_tabs.customContextMenuRequested.connect(self._on_workspace_tab_context_menu)
        self.workspace_tabs.currentChanged.connect(self._on_workspace_tab_changed)
        self.workspace_tabs.tabCloseRequested.connect(self.close_workspace_tab)
        self.workspace_tabs.tabMoved.connect(self._on_workspace_tab_moved)
        self.workspace_tabs.installEventFilter(self)
        self.new_tab_btn = QPushButton("+")
        self.new_tab_btn.setFixedSize(28, 24)
        self.new_tab_btn.setFocusPolicy(Qt.NoFocus)
        self.new_tab_btn.setToolTip("New Workspace Tab — Open a project or mode")
        self.new_tab_btn.clicked.connect(self._show_new_tab_menu)
        ws_lay.addWidget(self.workspace_tabs, 1)
        ws_lay.addWidget(self.new_tab_btn)

        self._ws_next_sc = QShortcut(QKeySequence("Ctrl+Tab"), self)
        self._ws_next_sc.setContext(Qt.ApplicationShortcut)
        self._ws_next_sc.activated.connect(lambda: self.cycle_workspace_tab(1))
        self._ws_prev_sc = QShortcut(QKeySequence("Ctrl+Shift+Tab"), self)
        self._ws_prev_sc.setContext(Qt.ApplicationShortcut)
        self._ws_prev_sc.activated.connect(lambda: self.cycle_workspace_tab(-1))
        self._ws_close_sc = QShortcut(QKeySequence("Ctrl+W"), self)
        self._ws_close_sc.setContext(Qt.ApplicationShortcut)
        self._ws_close_sc.activated.connect(lambda: self.close_workspace_tab(self._active_tab_idx))
        self._ws_num_scs = []
        for _tn in range(1, 10):
            _sc = QShortcut(QKeySequence(f"Ctrl+{_tn}"), self)
            _sc.setContext(Qt.ApplicationShortcut)
            _sc.activated.connect(lambda idx=_tn - 1: self.select_workspace_tab(idx))
            self._ws_num_scs.append(_sc)
        self._jump_edit_sc = QShortcut(QKeySequence("Ctrl+Shift+Backspace"), self)
        self._jump_edit_sc.setContext(Qt.ApplicationShortcut)
        self._jump_edit_sc.activated.connect(self.jump_to_last_edit)

        main_layout.addWidget(self.workspace_bar)
        main_layout.addWidget(self.v_splitter, 1)
        main_layout.addWidget(self.bottom_expand_btn)
        self.splitter.splitterMoved.connect(lambda *_: (self._capture_splitter_ratios(), self._update_responsive_panels()))
        self.v_splitter.splitterMoved.connect(lambda *_: (self._capture_splitter_ratios(), self._update_responsive_panels()))
        self._apply_panel_layout(save=False)
        self._apply_initial_splitter_sizes()

        self.bottom_bar_scroll = QScrollArea()
        self.bottom_bar_scroll.setFrameShape(QFrame.NoFrame)
        self.bottom_bar_scroll.setWidgetResizable(True)
        self.bottom_bar_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.bottom_bar_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.bottom_bar_scroll.setFixedHeight(34)
        self.bottom_bar_scroll.setMinimumWidth(0)
        self.bottom_bar_scroll.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        bar_inner = QWidget()
        bar = QHBoxLayout(bar_inner)
        bar.setContentsMargins(0, 0, 0, 0)
        self.stats_label = QLabel("No folder loaded")
        self.stats_label.setMinimumWidth(0)
        self.stats_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.sel_words_lbl = QLabel("")
        self.sel_words_lbl.setVisible(False)
        self.daily_goal_bar = QProgressBar()
        self.daily_goal_bar.setFixedSize(76, 12)
        self.daily_goal_bar.setTextVisible(False)
        self.daily_goal_bar.setVisible(False)
        self.save_dot_lbl = QLabel("● Saved")
        self.toast_lbl = QLabel("")
        self.toast_lbl.setVisible(False)
        self.sprint_btn = QPushButton("Start Sprint")
        self.sprint_btn.setFixedWidth(110)
        self.sprint_btn.clicked.connect(self.toggle_sprint)
        self.backup_btn = QPushButton("Backup Now")
        self.backup_btn.setFixedWidth(110)
        self.backup_btn.clicked.connect(self.run_cloud_backup)
        self.pause_btn = QPushButton("Pause Timer")
        self.pause_btn.setFixedWidth(115)
        self.pause_btn.clicked.connect(self.toggle_pause)
        bar.addWidget(self.stats_label, 1)
        bar.addWidget(self.sel_words_lbl)
        bar.addWidget(self.daily_goal_bar)
        bar.addWidget(self.save_dot_lbl)
        bar.addWidget(self.toast_lbl)
        if not IS_PUBLIC:
            from spotify_bar import SpotifyMiniBar
            self.spotify_bar = SpotifyMiniBar(enabled=self.show_spotify_bar, parent=bar_inner)
            bar.addWidget(self.spotify_bar)
        bar.addWidget(self.sprint_btn)
        bar.addWidget(self.backup_btn)
        bar.addWidget(self.pause_btn)
        self.bottom_bar_scroll.setWidget(bar_inner)
        main_layout.addWidget(self.bottom_bar_scroll)

    def apply_theme(self, theme_name, save_pref=True):
        if theme_name not in THEMES:
            return
        self.current_theme = theme_name
        t = THEMES[theme_name]
        self.setStyleSheet(build_stylesheet(t))
        self.left_hdr.setStyleSheet(f"font-weight: bold; color: {t['muted']}; padding: 4px;")
        self.notes_hdr.setStyleSheet(f"font-weight: bold; color: {t['accent']}; padding: 4px;")
        self.chapter_note_lbl.setStyleSheet(f"color: {t['muted']}; font-size: 11px; padding: 2px 4px;")
        if hasattr(self, "welcome_title"):
            self.welcome_title.setStyleSheet(f"color: {t['accent']}; padding: 6px;")
            self.welcome_sub.setStyleSheet(f"color: {t['text']}; font-size: 13px; padding: 4px;")
            self.welcome_hints.setStyleSheet(f"color: {t['muted']}; font-size: 11px; padding: 6px;")
        self.chapter_banner.setStyleSheet(f"font-size: 13px; font-weight: bold; color: {t['text']}; padding: 6px; background: {t['bg_panel']}; border: 1px solid {t['border']}; border-radius: 4px;")
        self.sprint_bar.setStyleSheet(f"QProgressBar {{ background-color: {t['bg_bar']}; border: 1px solid {t['border']}; border-radius: 5px; text-align: center; color: {t['text']}; font-size: 11px; font-weight: bold; }} QProgressBar::chunk {{ background-color: {t['accent']}; border-radius: 4px; }}")
        self.format_bar.setStyleSheet(f"background-color: {t['bg_panel']}; border: 1px solid {t['border']}; border-radius: 4px;")
        if hasattr(self, "format_bar_strip"):
            self.format_bar_strip.setStyleSheet(
                f"QPushButton {{ background-color: {t['bg_bar']}; color: {t['muted']}; "
                f"border: 1px solid {t['border']}; border-radius: 3px; font-size: 9px; padding: 0px 6px; }} "
                f"QPushButton:hover {{ color: {t['accent']}; border-color: {t['accent']}; }}"
            )
        if hasattr(self, "fmt_min_btn"):
            self.fmt_min_btn.setStyleSheet(
                f"QPushButton {{ background: transparent; color: {t['muted']}; border-radius: 3px; font-size: 10px; padding: 0px; }} "
                f"QPushButton:hover {{ background: {t['btn_hover']}; color: {t['accent']}; }}"
            )
        self.find_bar.setStyleSheet(f"background-color: {t['bg_panel']}; border: 1px solid {t['border']}; border-radius: 4px;")
        if hasattr(self, "wiki_nav_bar"):
            self.wiki_nav_bar.setStyleSheet(f"background-color: {t['bg_panel']}; border: 1px solid {t['border']}; border-radius: 4px;")
            self.wiki_breadcrumb_lbl.setStyleSheet(f"color: {t['muted']}; font-weight: bold; border: none; padding: 0px 4px;")
        self.styles_cfg_btn.setStyleSheet(f"QPushButton {{ background: transparent; color: {t['muted']}; padding: 3px 8px; border-radius: 4px; font-weight: normal; }} QPushButton:hover {{ background: {t['btn_hover']}; color: {t['text']}; }}")
        self.split_btn.setStyleSheet(f"QPushButton {{ background: transparent; color: {t['muted']}; padding: 3px 8px; border-radius: 4px; font-weight: normal; }} QPushButton:hover {{ background: {t['btn_hover']}; color: {t['text']}; }}")
        for ib in getattr(self, "inline_btns", []):
            ib.setStyleSheet(f"QPushButton {{ background: transparent; color: {t['text']}; border-radius: 4px; padding: 2px; }} QPushButton:hover {{ background: {t['btn_hover']}; }}")
        hide_qss = (
            f"QPushButton {{ background: {t['btn']}; color: {t['text']}; border: 1px solid {t['border']}; "
            f"border-radius: 4px; font-size: 16px; font-weight: bold; padding: 0px; }}"
            f"QPushButton:hover {{ background: {t['btn_hover']}; color: {t['accent']}; border-color: {t['accent']}; }}"
        )
        for hb in ("left_hide_btn", "notes_hide_btn", "bd_hide_btn", "left_popout_btn", "notes_popout_btn"):
            if hasattr(self, hb):
                getattr(self, hb).setStyleSheet(hide_qss)
        if self._companion_win is not None:
            self._companion_win.setStyleSheet(build_stylesheet(t))
        if self._sardinia_map_dlg is not None:
            self._sardinia_map_dlg.setStyleSheet(build_stylesheet(t))
        if self.spotify_bar is not None:
            self.spotify_bar.apply_theme(t)
        edge_qss = (
            f"QPushButton {{ background: {t['bg_panel']}; color: {t['text']}; border: 1px solid {t['border']}; "
            f"border-radius: 4px; font-size: 20px; font-weight: bold; padding: 0px; }}"
            f"QPushButton:hover {{ background: {t['btn_hover']}; color: {t['accent']}; border-color: {t['accent']}; }}"
        )
        if hasattr(self, "left_expand_btn"):
            self.left_expand_btn.setStyleSheet(edge_qss)
            self.right_expand_btn.setStyleSheet(edge_qss)
        if hasattr(self, "bottom_expand_btn"):
            self.bottom_expand_btn.setStyleSheet(
                f"QPushButton {{ background: {t['bg_panel']}; color: {t['text']}; border: 1px solid {t['border']}; "
                f"border-radius: 4px; font-size: 18px; font-weight: bold; padding: 0px; }}"
                f"QPushButton:hover {{ background: {t['btn_hover']}; color: {t['accent']}; border-color: {t['accent']}; }}"
            )
            self.bottom_hdr.setStyleSheet(f"font-weight: bold; color: {t['muted']}; font-size: 10px; padding: 1px 4px;")
        self.highlighter.set_text_styles(self.text_styles, muted_color=t["muted"], bg_color=t["bg_main"])
        if hasattr(self, "toast_lbl"):
            self.toast_lbl.setStyleSheet(
                f"background: {t['accent']}; color: {t['bg_main']}; font-weight: bold; "
                f"padding: 2px 10px; border-radius: 10px; font-size: 11px;"
            )
        if hasattr(self, "workspace_bar"):
            self.workspace_bar.setStyleSheet(
                f"background: {t['bg_bar']}; border-bottom: 1px solid {t['border']}; border-radius: 4px;"
            )
            self.workspace_tabs.setStyleSheet(
                f"QTabBar {{ background: transparent; }}"
                f"QTabBar::tab {{ background: {t['bg_main']}; color: {t['muted']}; padding: 4px 12px; "
                f"margin: 2px 2px 0px 0px; border: 1px solid {t['border']}; border-bottom: none; "
                f"border-top-left-radius: 6px; border-top-right-radius: 6px; max-width: 220px; }}"
                f"QTabBar::tab:hover {{ color: {t['text']}; background: {t['btn']}; }}"
                f"QTabBar::tab:selected {{ color: {t['accent']}; background: {t['bg_panel']}; "
                f"border-color: {t['accent']}; border-bottom: 2px solid {t['accent']}; font-weight: bold; }}"
                f"QTabBar::close-button {{ subcontrol-position: right; margin-left: 4px; }}"
            )
            self.new_tab_btn.setStyleSheet(
                f"QPushButton {{ background: {t['btn']}; color: {t['text']}; border: 1px solid {t['border']}; "
                f"border-radius: 4px; font-size: 15px; font-weight: bold; padding: 0px; }}"
                f"QPushButton:hover {{ background: {t['btn_hover']}; color: {t['accent']}; border-color: {t['accent']}; }}"
            )
        self._sync_format_bar()
        self.reload_tree()
        if self._show_timeline_dock and self.panel_layout.get("timeline") == "bottom":
            self._mount_bottom_timeline(select_tab=False)
        self.refresh_bottom_bar()
        if not self._switching_tab and 0 <= self._active_tab_idx < len(self.workspace_sessions):
            self._capture_active_tab_state()
            self._refresh_workspace_tab_ui()
            self._persist_workspace_tabs()
        if save_pref:
            save_cfg({"theme": theme_name})

    def _tab_label_map(self):
        cfg = get_mode_cfg(self.app_mode)
        out = dict(cfg["top_tabs"])
        out.update(cfg["sub_tabs"])
        out.setdefault("vault", "Folders")
        out.setdefault("outline", "Outline")
        return out

    def _apply_hidden_tabs(self):
        for key, widget in self._top_tab_defs:
            if key in self.hidden_tabs["top"]:
                idx = self.notes_tabs.indexOf(widget)
                if idx != -1:
                    self.notes_tabs.removeTab(idx)
        for key, widget in self._sub_tab_defs:
            if key in self.hidden_tabs["sub"]:
                idx = self.world_tabs.indexOf(widget)
                if idx != -1:
                    self.world_tabs.removeTab(idx)

    def _close_top_tab(self, idx):
        w = self.notes_tabs.widget(idx)
        for key, widget in self._top_tab_defs:
            if widget is w:
                self.notes_tabs.removeTab(idx)
                if key not in self.hidden_tabs["top"]:
                    self.hidden_tabs["top"].append(key)
                save_cfg({"hidden_tabs": self.hidden_tabs})
                break

    def _close_sub_tab(self, idx):
        w = self.world_tabs.widget(idx)
        for key, widget in self._sub_tab_defs:
            if widget is w:
                self.world_tabs.removeTab(idx)
                if key not in self.hidden_tabs["sub"]:
                    self.hidden_tabs["sub"].append(key)
                save_cfg({"hidden_tabs": self.hidden_tabs})
                break

    def _reopen_top_tab(self, target_key):
        labels = self._tab_label_map()
        if target_key in self.hidden_tabs["top"]:
            self.hidden_tabs["top"].remove(target_key)
        for pos, (key, widget) in enumerate(self._top_tab_defs):
            if key == target_key:
                if self.notes_tabs.indexOf(widget) == -1:
                    insert_at = sum(1 for k, w in self._top_tab_defs[:pos] if self.notes_tabs.indexOf(w) != -1)
                    t_idx = self.notes_tabs.insertTab(insert_at, widget, _qt_amp(labels[key]))
                    self.notes_tabs.setTabToolTip(t_idx, labels[key])
                self.notes_tabs.setCurrentWidget(widget)
                break
        save_cfg({"hidden_tabs": self.hidden_tabs})

    def _reopen_sub_tab(self, target_key):
        labels = self._tab_label_map()
        self._reopen_top_tab("worldbuilding")
        if target_key in self.hidden_tabs["sub"]:
            self.hidden_tabs["sub"].remove(target_key)
        for pos, (key, widget) in enumerate(self._sub_tab_defs):
            if key == target_key:
                if self.world_tabs.indexOf(widget) == -1:
                    insert_at = sum(1 for k, w in self._sub_tab_defs[:pos] if self.world_tabs.indexOf(w) != -1)
                    t_idx = self.world_tabs.insertTab(insert_at, widget, _qt_amp(labels[key]))
                    self.world_tabs.setTabToolTip(t_idx, labels[key])
                self.world_tabs.setCurrentWidget(widget)
                break
        save_cfg({"hidden_tabs": self.hidden_tabs})

    def _restore_all_tabs(self):
        self.hidden_tabs = {"top": [], "sub": []}
        labels = self._tab_label_map()
        for pos, (key, widget) in enumerate(self._top_tab_defs):
            if self.notes_tabs.indexOf(widget) == -1:
                insert_at = sum(1 for k, w in self._top_tab_defs[:pos] if self.notes_tabs.indexOf(w) != -1)
                t_idx = self.notes_tabs.insertTab(insert_at, widget, _qt_amp(labels[key]))
                self.notes_tabs.setTabToolTip(t_idx, labels[key])
        for pos, (key, widget) in enumerate(self._sub_tab_defs):
            if self.world_tabs.indexOf(widget) == -1:
                insert_at = sum(1 for k, w in self._sub_tab_defs[:pos] if self.world_tabs.indexOf(w) != -1)
                t_idx = self.world_tabs.insertTab(insert_at, widget, _qt_amp(labels[key]))
                self.world_tabs.setTabToolTip(t_idx, labels[key])
        save_cfg({"hidden_tabs": self.hidden_tabs})

    def _show_reopen_tabs_menu(self):
        labels = self._tab_label_map()
        menu = QMenu(self.reopen_tabs_btn)
        closed_any = False
        for key, widget in self._top_tab_defs:
            if self.notes_tabs.indexOf(widget) == -1:
                closed_any = True
                menu.addAction(f"Show: {_qt_amp(labels[key])}", lambda checked=False, k=key: self._reopen_top_tab(k))
        for key, widget in self._sub_tab_defs:
            if self.world_tabs.indexOf(widget) == -1:
                closed_any = True
                menu.addAction(f"Show sub-tab: {_qt_amp(labels[key])}", lambda checked=False, k=key: self._reopen_sub_tab(k))
        if closed_any:
            menu.addSeparator()
        menu.addAction("Restore All Tabs", self._restore_all_tabs)
        menu.exec(self.reopen_tabs_btn.mapToGlobal(self.reopen_tabs_btn.rect().bottomLeft()))

    def _update_window_title(self):
        base = get_mode_cfg(self.app_mode)["window_title"]
        self.setWindowTitle(f"• {base}" if self.is_dirty else base)
        self._update_save_dot()
        if hasattr(self, "workspace_tabs") and 0 <= self._active_tab_idx < len(self.workspace_sessions):
            self._refresh_workspace_tab_ui(self._active_tab_idx)

    def _update_save_dot(self):
        if not hasattr(self, "save_dot_lbl"):
            return
        t = THEMES[self.current_theme]
        if self.is_dirty:
            self.save_dot_lbl.setText("● Unsaved")
            self.save_dot_lbl.setStyleSheet(f"color: {t['accent']}; font-size: 11px; font-weight: bold; padding: 0 4px;")
        else:
            ok_col = t["stages"].get("Done", "#a6e3a1")
            self.save_dot_lbl.setText("● Saved")
            self.save_dot_lbl.setStyleSheet(f"color: {ok_col}; font-size: 11px; padding: 0 4px;")

    def _sync_welcome_state(self):
        has_proj = self.tracker is not None
        if hasattr(self, "welcome_box"):
            self.welcome_box.setVisible(not has_proj)
            self.chapter_banner.setVisible(has_proj)
            if hasattr(self, "stage_pill_btn"):
                self.stage_pill_btn.setVisible(has_proj and bool(self.current_rel_path))
                self.outline_btn.setVisible(has_proj)
            self.format_bar.setVisible(has_proj and (not self.format_bar_minimized or self._fmt_hover_revealed))
            if hasattr(self, "format_bar_host"):
                self.format_bar_host.setVisible(has_proj)
            if has_proj:
                self._sync_format_bar_minimized_ui()
            self.editor_splitter.setVisible(has_proj)
            if hasattr(self, "center_stack"):
                self.center_stack.setVisible(has_proj)
            if not has_proj:
                self.find_bar.setVisible(False)
                self._rebuild_welcome_recent()

    def create_starter_project(self, mode):
        parent_dir = QFileDialog.getExistingDirectory(self, "Choose Location for New Project Folder")
        if not parent_dir:
            return
        defaults = {
            "book": "My Novel",
            "uni": PROFILE["starter_uni_folder"],
            "campaign": "My Campaign",
            "journal": "Daily Journal",
            "screenplay": "My Screenplay",
            "short_story": "Short Stories",
            "research": "My Thesis",
            "poetry": "My Poetry",
            "blog": "My Blog",
            "wiki": "My Wiki",
            "narrative": "My Narrative",
        }
        default_name = defaults.get(mode, "My Project")
        name, ok = QInputDialog.getText(self, "New Project Name", "Folder name:", text=default_name)
        if not ok or not name.strip():
            return
        clean = name.strip().replace("/", "_").replace("\\", "_")
        proj_dir = os.path.join(parent_dir, clean)
        os.makedirs(proj_dir, exist_ok=True)
        starters = {
            "screenplay": ("Act 1", "Scene 1.md", "INT. COFFEE SHOP - DAY\n\nOpening action line.\n\nCHARACTER\nFirst line of dialogue.\n"),
            "short_story": ("Collection", "Story 1.md", "# Story Title\n\n"),
            "research": ("01 Introduction", "Overview.md", "# Introduction\n\n## Research Question\n\n"),
            "poetry": ("Drafts", "Poem 1.md", "# Poem Title\n\nFirst line,\nSecond line.\n"),
            "blog": ("Drafts", "Post 1.md", "# Post Headline\n\nOpening hook.\n"),
            "wiki": ("Topics", "Home.md", "# Home\n\nWelcome to your wiki! Link pages with [[Topics]].\n"),
            "narrative": ("Act 1", "Node 01.md", "# Node 01\n\nHERO: What happens next?\n[[CHOICE: Investigate the door]]\n[[CHOICE: Turn back]]\n"),
        }
        if mode == "book":
            arc_dir = os.path.join(proj_dir, "Arc 1")
            os.makedirs(arc_dir, exist_ok=True)
            first_file = os.path.join(arc_dir, "Chapter 1.md")
            if not os.path.exists(first_file):
                with open(first_file, "w", encoding="utf-8") as f:
                    f.write("# Chapter 1\n\n")
            first_rel = os.path.join("Arc 1", "Chapter 1.md")
        elif mode == "campaign":
            arc_dir = os.path.join(proj_dir, "Arc 1")
            os.makedirs(arc_dir, exist_ok=True)
            first_file = os.path.join(arc_dir, "Session 1.md")
            if not os.path.exists(first_file):
                with open(first_file, "w", encoding="utf-8") as f:
                    f.write("# Session 1\n\n## Hooks & Recap\n\n## Encounters & Scenes\n\n")
            first_rel = os.path.join("Arc 1", "Session 1.md")
        elif mode in starters:
            s_dir, s_fn, s_body = starters[mode]
            os.makedirs(os.path.join(proj_dir, s_dir), exist_ok=True)
            first_file = os.path.join(proj_dir, s_dir, s_fn)
            if not os.path.exists(first_file):
                with open(first_file, "w", encoding="utf-8") as f:
                    f.write(s_body)
            first_rel = os.path.join(s_dir, s_fn)
        elif mode == "journal":
            today = datetime.date.today()
            m_dir = today.strftime("%Y-%m")
            os.makedirs(os.path.join(proj_dir, m_dir), exist_ok=True)
            fn = f"{today.isoformat()}.md"
            first_file = os.path.join(proj_dir, m_dir, fn)
            if not os.path.exists(first_file):
                with open(first_file, "w", encoding="utf-8") as f:
                    f.write(f"# {today.strftime('%A, %d %B %Y')}\n\n")
            first_rel = os.path.join(m_dir, fn)
        else:
            lec_dir = os.path.join(proj_dir, "Lecture Notes")
            course_dir = os.path.join(proj_dir, "Course 1")
            os.makedirs(lec_dir, exist_ok=True)
            os.makedirs(course_dir, exist_ok=True)
            lec_file = os.path.join(lec_dir, "Week 1.md")
            if not os.path.exists(lec_file):
                with open(lec_file, "w", encoding="utf-8") as f:
                    f.write("# Week 1 Lecture Notes\n\n")
            first_file = os.path.join(course_dir, "Assignment 1.md")
            if not os.path.exists(first_file):
                with open(first_file, "w", encoding="utf-8") as f:
                    f.write("# Assignment 1\n\n")
            first_rel = os.path.join("Course 1", "Assignment 1.md")
        self.app_mode = mode
        for m_id, act in self.mode_actions.items():
            act.setChecked(m_id == mode)
        self._apply_mode_labels()
        self.open_project(proj_dir)
        self._open_chapter_rel(first_rel)

    def _apply_mode_labels(self):
        cfg = get_mode_cfg(self.app_mode)
        labels = self._tab_label_map()
        self.file_menu.setTitle(cfg["file_menu"])
        self.act_open_folder.setText(cfg["open_folder"])
        self.act_save_now.setText(cfg["save_now"])
        self.act_snapshots.setText(cfg["snapshots"])
        self.act_rename_item.setText(cfg["rename_item"])
        self.act_delete_item.setText(cfg["delete_item"])
        self.act_new_item.setText(cfg["new_item"])
        self.act_new_group.setText(cfg["new_group"])
        self.act_import_odt.setText(cfg["import_odt"])
        self.act_export.setText(cfg["export"])
        self.left_hdr.setText(cfg["sidebar_header"])
        self.tree.setHeaderLabels(list(cfg["tree_headers"]))
        self.new_ch_btn.setText(cfg["new_btn"])
        self.notes_hdr.setText(cfg["notes_header"])
        for key, widget in self._top_tab_defs:
            idx = self.notes_tabs.indexOf(widget)
            if idx != -1:
                self.notes_tabs.setTabText(idx, _qt_amp(labels[key]))
                self.notes_tabs.setTabToolTip(idx, labels[key])
        for key, widget in self._sub_tab_defs:
            idx = self.world_tabs.indexOf(widget)
            if idx != -1:
                self.world_tabs.setTabText(idx, _qt_amp(labels[key]))
                self.world_tabs.setTabToolTip(idx, labels[key])
        self.apa_bar.setVisible(self.app_mode in ("uni", "research"))
        if hasattr(self, "corkboard_btn"):
            self._apply_format_bar_visibility()
        if hasattr(self, "act_new_lecture"):
            self.act_new_lecture.setVisible(self.app_mode == "uni")
        if hasattr(self, "new_lec_btn"):
            self.new_lec_btn.setVisible(self.app_mode == "uni")
        if hasattr(self, "academic_menu"):
            self.academic_menu.menuAction().setVisible(self.app_mode in ("uni", "research"))
        if hasattr(self, "campaign_menu"):
            self.campaign_menu.menuAction().setVisible(self.app_mode == "campaign")
        if hasattr(self, "mode_tools_menu"):
            self._rebuild_mode_tools_menu()
        if hasattr(self, "campaign_strip"):
            show_cs = (self.app_mode == "campaign" and self.tracker is not None)
            self.campaign_strip.setVisible(show_cs)
            if show_cs:
                self._load_campaign_strip()
        if hasattr(self, "mode_actions"):
            self._apply_enabled_modes(self.enabled_modes, save=False)
        if hasattr(self, "act_assign_meta"):
            self.act_assign_meta.setVisible(self.app_mode in ("uni", "short_story", "research"))
        is_tl_mode = self.app_mode in TIMELINE_MODES
        if hasattr(self, "act_timeline"):
            self.act_timeline.setVisible(is_tl_mode)
        if hasattr(self, "timeline_pane_btn"):
            self.timeline_pane_btn.setVisible(is_tl_mode and bool(self.format_bar_items.get("timeline_btn", True)))
        if hasattr(self, "tl_pos_menu"):
            self.tl_pos_menu.menuAction().setVisible(is_tl_mode)
        if hasattr(self, "read_mode_btn"):
            if self.app_mode == "wiki":
                self.read_mode_btn.setText("Edit Page" if self._read_mode else "Browse Wiki")
                self.read_mode_btn.setToolTip("Switch between Wiki Browse (Use Mode) and Markdown Editing (Ctrl+Shift+V)")
            else:
                self.read_mode_btn.setText("Read")
                self.read_mode_btn.setToolTip("Toggle Reading / Preview Mode (Ctrl+Shift+V)")
        if hasattr(self, "read_mode_act"):
            self.read_mode_act.setText("Browse Wiki (Use Mode)" if self.app_mode == "wiki" else "Reading / Preview Mode")
        if hasattr(self, "wiki_nav_bar"):
            self.wiki_nav_bar.setVisible(self._read_mode and self.app_mode == "wiki")
        if self._show_timeline_dock or self._timeline_widget is not None:
            self._apply_panel_layout(save=False)
        if hasattr(self, "editor"):
            self._sync_all_block_alignments()
        self._update_window_title()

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
        save_cfg({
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
            self.save_current_chapter()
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
                self.save_current_chapter()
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
        menu = QMenu(self)
        menu.addAction("Open Folder in New Tab...", self._open_folder_in_new_tab)
        menu.addAction("New Blank Tab (Welcome)", lambda: self.add_workspace_tab(mode=self.app_mode, folder=""))
        menu.addSeparator()
        mode_hdr = menu.addMenu("Open Mode in New Tab")
        for m_id in MODE_ORDER:
            if m_id not in self.enabled_modes and m_id != self.app_mode:
                continue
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

    def switch_mode(self, new_mode):
        if new_mode not in MODES:
            return
        self.save_current_chapter()
        self.save_notes()
        self.app_mode = new_mode
        for m_id, act in self.mode_actions.items():
            act.setChecked(m_id == new_mode)
        self._apply_mode_labels()
        target = self.mode_folders.get(new_mode, "")
        if target and os.path.isdir(target):
            self.open_project(target)
        else:
            cfg = get_mode_cfg(new_mode)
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
        if not self._switching_tab and 0 <= self._active_tab_idx < len(self.workspace_sessions):
            self._capture_active_tab_state()
            self._refresh_workspace_tab_ui()
            self._persist_workspace_tabs()

    def choose_project_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Project Folder")
        if folder:
            self.open_project(folder)

    def open_project(self, folder):
        self.save_current_chapter()
        self.save_notes()
        if self.tracker:
            self.tracker.flush_time()
        self.current_rel_path = None
        self.current_full_path = None
        self.editor.clear()
        abs_folder = os.path.abspath(folder)
        self.mode_folders[self.app_mode] = abs_folder
        self.book_folder = self.mode_folders["book"]
        self.uni_folder = self.mode_folders["uni"]
        cfg_updates = {"app_mode": self.app_mode, "last_folder": abs_folder}
        for m_id in MODE_ORDER:
            cfg_updates[MODES[m_id]["folder_key"]] = self.mode_folders[m_id]
        self._record_recent_project(abs_folder, self.app_mode)
        cfg_updates["recent_projects"] = self.recent_projects
        save_cfg(cfg_updates)
        self._rebuild_recent_projects_menu()
        self.tracker = ProjectTracker(folder, idle_timeout=self.idle_timeout_seconds, mode=self.app_mode)
        load_project_lore_words(folder)
        self._apply_mode_labels()
        notes_dir = os.path.join(folder, ".notes")
        os.makedirs(notes_dir, exist_ok=True)
        self._loading = True
        self.chapter_note_editor.setPlainText("")
        self.chapter_note_editor.setEnabled(False)
        self.chapter_note_lbl.setText(f"Select {get_mode_cfg(self.app_mode)['item_singular']} to view its notes")
        if self.app_mode == "uni":
            for te in self.note_editors.values():
                te.setPlainText("")
        else:
            for key, te in self.note_editors.items():
                fp = os.path.join(notes_dir, f"{key}.md")
                if os.path.exists(fp):
                    with open(fp, "r", encoding="utf-8", errors="replace") as f:
                        te.setPlainText(f.read())
                else:
                    te.setPlainText("")
        self._loading = False
        self._world_vault_rel_path = None
        if hasattr(self, "world_vault_editor"):
            self.world_vault_editor.setPlainText("")
            self.world_vault_editor.setEnabled(False)
        self._reload_world_vault_tree()
        self._sync_welcome_state()
        self._update_window_title()
        self.reload_tree()
        if self._show_timeline_dock and self.panel_layout.get("timeline") == "bottom":
            self._mount_bottom_timeline(select_tab=False)
        self.refresh_bottom_bar()
        if not self._switching_tab and 0 <= self._active_tab_idx < len(self.workspace_sessions):
            self._capture_active_tab_state()
            self._refresh_workspace_tab_ui()
            self._persist_workspace_tabs()


    def set_item_stage(self, rel_p, stage):
        if self.tracker:
            self.tracker.set_status(rel_p, stage)
            self.reload_tree()
            self.update_banner()

    def duplicate_item_by_rel(self, rel_p):
        if not self.tracker or not rel_p:
            return None
        root = self.tracker.root_folder
        src_p = os.path.join(root, rel_p)
        if not os.path.isfile(src_p):
            return None
        dir_name = os.path.dirname(rel_p)
        stem, ext = os.path.splitext(os.path.basename(rel_p))
        candidate = f"{stem}_copy{ext or '.md'}"
        n = 2
        while os.path.exists(os.path.join(root, dir_name, candidate)):
            candidate = f"{stem}_copy{n}{ext or '.md'}"
            n += 1
        dst_rel = os.path.join(dir_name, candidate) if dir_name else candidate
        dst_p = os.path.join(root, dst_rel)
        shutil.copy2(src_p, dst_p)
        self.reload_tree()
        self._open_chapter_rel(dst_rel)
        self.show_toast(f"Duplicated -> {os.path.basename(dst_rel)}")
        return dst_rel


    def _record_recent_project(self, abs_folder, mode):
        clean = [
            e for e in self.recent_projects
            if isinstance(e, dict) and e.get("path") and os.path.abspath(e["path"]) != abs_folder
        ]
        clean.insert(0, {"path": abs_folder, "mode": mode})
        self.recent_projects = clean[:10]

    def _rebuild_recent_projects_menu(self):
        if not hasattr(self, "recent_menu"):
            return
        self.recent_menu.clear()
        valid = [e for e in self.recent_projects if isinstance(e, dict) and e.get("path") and os.path.isdir(e["path"])]
        if not valid:
            empty_act = self.recent_menu.addAction("(No recent projects)")
            empty_act.setEnabled(False)
            return
        for entry in valid:
            p = entry["path"]
            m = entry.get("mode", "book")
            lbl = f"{os.path.basename(p) or p}  [{m}]"
            self.recent_menu.addAction(lbl, lambda checked=False, path=p, mode=m: self._open_recent_project(path, mode))
        self.recent_menu.addSeparator()
        self.recent_menu.addAction("Clear Recent List", self._clear_recent_projects)
        self._rebuild_welcome_recent()

    def _rebuild_welcome_recent(self):
        if not hasattr(self, "welcome_recent_lay"):
            return
        while self.welcome_recent_lay.count():
            item = self.welcome_recent_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        valid = [e for e in self.recent_projects if isinstance(e, dict) and e.get("path") and os.path.isdir(e["path"])][:4]
        if not valid:
            return
        t = THEMES[self.current_theme]
        lbl = QLabel("Recent Projects")
        lbl.setAlignment(Qt.AlignCenter)
        lbl.setStyleSheet(f"color: {t['muted']}; font-size: 11px; font-weight: bold; padding-top: 6px;")
        self.welcome_recent_lay.addWidget(lbl)
        row = QHBoxLayout()
        row.addStretch(1)
        for entry in valid:
            p = entry["path"]
            m = entry.get("mode", "book")
            btn = QPushButton(f"{os.path.basename(p) or p} [{m}]")
            btn.setToolTip(p)
            btn.setStyleSheet(f"QPushButton {{ background: {t['bg_panel']}; border: 1px solid {t['border']}; padding: 5px 10px; }} QPushButton:hover {{ border-color: {t['accent']}; }}")
            btn.clicked.connect(lambda checked=False, path=p, mode=m: self._open_recent_project(path, mode))
            row.addWidget(btn)
        row.addStretch(1)
        wrap = QWidget()
        wrap.setLayout(row)
        self.welcome_recent_lay.addWidget(wrap)

    def _open_recent_project(self, path, mode):
        if not os.path.isdir(path):
            self.show_toast("Folder no longer exists.")
            return
        if mode in MODES and mode != self.app_mode:
            self.app_mode = mode
            for m_id, act in self.mode_actions.items():
                act.setChecked(m_id == mode)
            self._apply_mode_labels()
        self.open_project(path)

    def _clear_recent_projects(self):
        self.recent_projects = []
        save_cfg({"recent_projects": []})
        self._rebuild_recent_projects_menu()
        self.show_toast("Cleared recent projects")

    def show_toast(self, msg, duration_ms=3200):
        if not hasattr(self, "toast_lbl"):
            return
        self.toast_lbl.setText(f"  {msg}  ")
        self.toast_lbl.setVisible(True)
        self._toast_timer.start(max(800, int(duration_ms)))

    def toggle_typewriter_mode(self, checked):
        self.typewriter_mode = bool(checked)
        save_cfg({"typewriter_mode": self.typewriter_mode})
        if self.typewriter_mode:
            self._apply_typewriter_scroll()
        self.show_toast("Typewriter Scrolling ON" if self.typewriter_mode else "Typewriter Scrolling OFF")

    def _apply_typewriter_scroll(self):
        if not self.typewriter_mode or self._loading:
            return
        sb = self.editor.verticalScrollBar()
        vp_h = self.editor.viewport().height()
        if vp_h <= 0:
            return
        cy = self.editor.cursorRect().center().y()
        target = sb.value() + (cy - vp_h // 2)
        sb.setValue(max(sb.minimum(), min(sb.maximum(), target)))

    def toggle_dim_paragraphs(self, checked):
        self.dim_paragraphs = bool(checked)
        save_cfg({"dim_paragraphs": self.dim_paragraphs})
        self._apply_paragraph_dimming()
        self.show_toast("Focus Paragraph Dimming ON" if self.dim_paragraphs else "Focus Paragraph Dimming OFF")

    def _apply_paragraph_dimming(self):
        if not hasattr(self, "editor"):
            return
        if not self.dim_paragraphs or self._loading:
            self.editor.setExtraSelections([])
            return
        doc = self.editor.document()
        cur_num = self.editor.textCursor().blockNumber()
        dim_col = QColor(THEMES[self.current_theme]["text"])
        dim_col.setAlpha(95)
        fmt = QTextCharFormat()
        fmt.setForeground(dim_col)
        sels = []
        start_num = max(0, cur_num - 60)
        end_num = min(doc.blockCount() - 1, cur_num + 60)
        blk = doc.findBlockByNumber(start_num)
        while blk.isValid() and blk.blockNumber() <= end_num:
            if blk.blockNumber() != cur_num and blk.length() > 1:
                c = QTextCursor(blk)
                c.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
                es = QTextEdit.ExtraSelection()
                es.cursor = c
                es.format = fmt
                sels.append(es)
            blk = blk.next()
        self.editor.setExtraSelections(sels)

    def _update_selection_word_count(self):
        if not hasattr(self, "sel_words_lbl"):
            return
        cur = self.editor.textCursor()
        if cur.hasSelection():
            txt = cur.selectedText().replace("\u2029", "\n")
            wc = count_words(txt)
            if wc > 0:
                t = THEMES[self.current_theme]
                self.sel_words_lbl.setText(f"Selected: {wc:,}w")
                self.sel_words_lbl.setStyleSheet(f"color: {t['accent']}; font-size: 11px; font-weight: bold; padding: 0 6px;")
                self.sel_words_lbl.setVisible(True)
                return
        self.sel_words_lbl.setVisible(False)

    def _show_stage_pill_menu(self):
        if not self.tracker or not self.current_rel_path:
            return
        menu = QMenu(self)
        cur = self.tracker.get_status(self.current_rel_path)
        for st in get_mode_cfg(self.app_mode)["stages"]:
            a = menu.addAction(st, lambda checked=False, s=st: self.set_item_stage(self.current_rel_path, s))
            a.setCheckable(True)
            a.setChecked(st == cur)
        menu.exec(self.stage_pill_btn.mapToGlobal(self.stage_pill_btn.rect().bottomLeft()))

    def _collect_doc_headings(self):
        out = []
        if not hasattr(self, "editor"):
            return out
        for idx, line in enumerate(self.editor.toPlainText().splitlines()):
            s = line.strip()
            if not s:
                continue
            if self._is_book_scene_break(s):
                out.append((idx, "— Scene Break —"))
            elif s.startswith("#"):
                style, _align, inner, _pre, _suf = parse_block(s)
                if inner.strip():
                    prefix = "  " if style == "subtitle" else ""
                    out.append((idx, f"{prefix}{inner.strip()[:48]}"))
            elif s.startswith("<h1") or s.startswith("<h2"):
                style, _align, inner, _pre, _suf = parse_block(s)
                if inner.strip():
                    prefix = "  " if style == "subtitle" else ""
                    out.append((idx, f"{prefix}{inner.strip()[:48]}"))
        return out

    def _show_outline_menu(self):
        menu = QMenu(self)
        headings = self._collect_doc_headings()
        if not headings:
            a = menu.addAction("(No headings or scene breaks)")
            a.setEnabled(False)
        else:
            for line_idx, label in headings:
                menu.addAction(label, lambda checked=False, ln=line_idx: self._jump_to_block(ln))
        menu.exec(self.outline_btn.mapToGlobal(self.outline_btn.rect().bottomLeft()))

    def _jump_to_block(self, block_num):
        blk = self.editor.document().findBlockByNumber(max(0, block_num))
        if blk.isValid():
            cur = QTextCursor(blk)
            self.editor.setTextCursor(cur)
            self.editor.ensureCursorVisible()
            self.editor.setFocus()

    def toggle_smart_punctuation(self, checked):
        self.smart_punctuation = bool(checked)
        save_cfg({"smart_punctuation": self.smart_punctuation})
        self.show_toast("Smart Punctuation ON" if self.smart_punctuation else "Smart Punctuation OFF")

    def toggle_auto_minor_correct(self, checked):
        self.auto_minor_correct = bool(checked)
        save_cfg({"auto_minor_correct": self.auto_minor_correct})
        self.show_toast("Auto-Fix Apostrophes & Caps ON" if self.auto_minor_correct else "Auto-Fix Apostrophes & Caps OFF")

    def zoom_editor(self, delta):
        self._editor_zoom_delta = max(-6, min(20, self._editor_zoom_delta + int(delta)))
        new_sz = max(8, min(36, self.editor_font_size + self._editor_zoom_delta))
        self.editor.setFont(QFont(self.editor_font_family, new_sz))
        scaled = {
            k: {**v, "size": max(8, min(56, int(v["size"]) + self._editor_zoom_delta))}
            for k, v in self.text_styles.items()
        }
        self.highlighter.set_text_styles(scaled, muted_color=THEMES[self.current_theme]["muted"], bg_color=THEMES[self.current_theme]["bg_main"])
        self.show_toast(f"Zoom: {new_sz} pt")

    def reset_editor_zoom(self):
        self._editor_zoom_delta = 0
        self.editor.setFont(QFont(self.editor_font_family, self.editor_font_size))
        self.highlighter.set_text_styles(self.text_styles, muted_color=THEMES[self.current_theme]["muted"], bg_color=THEMES[self.current_theme]["bg_main"])
        self.show_toast(f"Zoom reset ({self.editor_font_size} pt)")

    def cycle_chapter_stage(self):
        if not self.tracker or not self.current_rel_path:
            return
        cur = self.tracker.get_status(self.current_rel_path)
        active_stages = get_mode_cfg(self.app_mode)["stages"]
        chosen, ok = QInputDialog.getItem(self, "Stage", f"Stage for {self.current_rel_path}:", active_stages, active_stages.index(cur) if cur in active_stages else 0, False)
        if ok and chosen:
            self.set_item_stage(self.current_rel_path, chosen)

    def toggle_item_ignore(self, rel_p):
        if self.tracker:
            self.tracker.toggle_ignore(rel_p)
            self.reload_tree()
            self.update_banner()
            self.refresh_bottom_bar()

    def toggle_item_lecture_note(self, rel_p):
        if self.tracker:
            self.tracker.toggle_lecture_note(rel_p)
            self.reload_tree()
            self.update_banner()
            self.refresh_bottom_bar()

    def _clear_active_editor(self):
        self.idle_save_timer.stop()
        self.is_dirty = False
        self._update_window_title()
        self.current_rel_path = None
        self.current_full_path = None
        self._loading = True
        self.editor.setPlainText("")
        self.chapter_note_editor.setPlainText("")
        self.chapter_note_editor.setEnabled(False)
        self._loading = False
        self.chapter_note_lbl.setText(f"Select {get_mode_cfg(self.app_mode)['item_singular']} to view its notes")
        self.chapter_banner.setText("Select a document from the left sidebar to begin writing")

    def delete_current_item(self):
        if self.tracker and self.current_rel_path:
            self.delete_item_by_rel(self.current_rel_path)

    def rename_current_item(self):
        if self.tracker and self.current_rel_path:
            self.rename_item_by_rel(self.current_rel_path)

    def _migrate_sidecar_paths(self, old_rel, new_rel):
        root = self.tracker.root_folder
        old_safe = old_rel.replace("/", "__").replace(chr(92), "__")
        new_safe = new_rel.replace("/", "__").replace(chr(92), "__")
        # Chapter note
        old_cn = os.path.join(root, ".notes", "chapters", f"{old_safe}.md")
        new_cn = os.path.join(root, ".notes", "chapters", f"{new_safe}.md")
        if os.path.exists(old_cn) and not os.path.exists(new_cn):
            os.rename(old_cn, new_cn)
        # Uni assignment notes folder
        old_un = os.path.join(root, ".notes", old_safe)
        new_un = os.path.join(root, ".notes", new_safe)
        if os.path.isdir(old_un) and not os.path.exists(new_un):
            os.rename(old_un, new_un)
        # Snapshots folder
        old_sn = os.path.join(root, ".snapshots", old_safe)
        new_sn = os.path.join(root, ".snapshots", new_safe)
        if os.path.isdir(old_sn) and not os.path.exists(new_sn):
            os.rename(old_sn, new_sn)
        # Story Timeline chapter assignments
        if migrate_timeline_chapter_path(root, old_rel, new_rel):
            ch_list = self._collect_timeline_chapters()
            if self._timeline_widget is not None:
                self._timeline_widget.reload_from_disk(chapters=ch_list, theme=THEMES[self.current_theme])
            if self._timeline_dlg is not None:
                self._timeline_dlg.widget.reload_from_disk(chapters=ch_list, theme=THEMES[self.current_theme])

    def rename_item_by_rel(self, rel_p):
        if not self.tracker or not rel_p:
            return
        old_base = os.path.splitext(os.path.basename(rel_p))[0]
        new_name, ok = QInputDialog.getText(self, "Rename Document", "New filename:", text=old_base)
        if not ok or not new_name.strip():
            return
        fn = new_name.strip() if new_name.strip().lower().endswith(".md") else f"{new_name.strip()}.md"
        if "/" in fn or "\\" in fn:
            QMessageBox.warning(self, "Invalid Name", "Filename cannot contain path separators.")
            return
        parent_dir = os.path.dirname(rel_p)
        new_rel = os.path.join(parent_dir, fn) if parent_dir else fn
        if new_rel == rel_p:
            return
        old_full = os.path.join(self.tracker.root_folder, rel_p)
        new_full = os.path.join(self.tracker.root_folder, new_rel)
        if os.path.exists(new_full):
            QMessageBox.warning(self, "Rename Failed", f"'{new_rel}' already exists.")
            return
        if rel_p == self.current_rel_path:
            self.save_current_chapter()
            self.save_chapter_note()
        os.rename(old_full, new_full)
        self._migrate_sidecar_paths(rel_p, new_rel)
        self.tracker.rename_file_metadata(rel_p, new_rel)
        if rel_p == self.current_rel_path:
            self.current_rel_path = new_rel
            self.current_full_path = new_full
            self.chapter_note_lbl.setText(f"Notes for: {new_rel}")
        self.reload_tree()
        self.update_banner()
        self.refresh_bottom_bar()


    def toggle_line_prefix(self, prefix):
        blocks = self._selected_blocks()
        if not blocks:
            return
        doc = self.editor.document()
        edit_cur = QTextCursor(doc)
        edit_cur.beginEditBlock()
        try:
            for blk in reversed(blocks):
                txt = blk.text()
                bc = QTextCursor(blk)
                bc.setPosition(blk.position())
                bc.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
                if txt.startswith(prefix):
                    bc.insertText(txt[len(prefix):])
                else:
                    bc.insertText(prefix + txt)
        finally:
            edit_cur.endEditBlock()
        self.editor.setFocus()

    def open_find_bar(self):
        self.find_bar.setVisible(True)
        sel = self.editor.textCursor().selectedText()
        if sel and "\u2029" not in sel:
            self.doc_find_edit.setText(sel)
        self.doc_find_edit.setFocus()
        self.doc_find_edit.selectAll()
        self._update_doc_find_count()

    def close_find_bar(self):
        self.find_bar.setVisible(False)
        self.editor.setFocus()

    def _update_doc_find_count(self):
        needle = self.doc_find_edit.text()
        if not needle:
            self.doc_find_cnt.setText("0/0")
            return
        txt = self.editor.toPlainText().lower()
        cnt = txt.count(needle.lower())
        self.doc_find_cnt.setText(f"{cnt} match(es)")

    def find_in_doc(self, forward=True):
        needle = self.doc_find_edit.text()
        if not needle:
            return False
        flags = QTextDocument.FindFlag(0) if forward else QTextDocument.FindFlag.FindBackward
        found = self.editor.find(needle, flags)
        if not found:
            cur = self.editor.textCursor()
            cur.movePosition(QTextCursor.Start if forward else QTextCursor.End)
            self.editor.setTextCursor(cur)
            found = self.editor.find(needle, flags)
        if found:
            self.editor.ensureCursorVisible()
        self._update_doc_find_count()
        return found

    def replace_in_doc_one(self):
        needle = self.doc_find_edit.text()
        if not needle:
            return
        cur = self.editor.textCursor()
        if cur.hasSelection() and cur.selectedText().lower() == needle.lower():
            cur.insertText(self.doc_repl_edit.text())
        self.find_in_doc(forward=True)

    def replace_in_doc_all(self):
        needle = self.doc_find_edit.text()
        if not needle:
            return
        repl = self.doc_repl_edit.text()
        cur = self.editor.textCursor()
        cur.movePosition(QTextCursor.Start)
        self.editor.setTextCursor(cur)
        count = 0
        edit_cur = QTextCursor(self.editor.document())
        edit_cur.beginEditBlock()
        try:
            while self.editor.find(needle):
                c = self.editor.textCursor()
                c.insertText(repl)
                count += 1
        finally:
            edit_cur.endEditBlock()
        self.doc_find_cnt.setText(f"Replaced {count}")

    def _refresh_ref_combo(self, rel_paths=None):
        if not hasattr(self, "ref_combo"):
            return
        if rel_paths is None:
            rel_paths = []
            if self.tracker:
                root = self.tracker.root_folder
                for dp, dns, fns in os.walk(root):
                    dns[:] = sorted([d for d in dns if not d.startswith(".")])
                    for fn in sorted(fns):
                        if fn.lower().endswith(".md") and not fn.startswith(".") and fn != "worldbuilding_notes.md":
                            rel_paths.append(os.path.relpath(os.path.join(dp, fn), root))
                rel_paths.sort()
        img_rels = []
        if self.tracker:
            root = self.tracker.root_folder
            for dp, dns, fns in os.walk(root):
                dns[:] = sorted([d for d in dns if not d.startswith(".")])
                for fn in sorted(fns):
                    if fn.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".svg")) and not fn.startswith("."):
                        img_rels.append(os.path.relpath(os.path.join(dp, fn), root))
            img_rels.sort()
        prev = self.ref_combo.currentData()
        self.ref_combo.blockSignals(True)
        self.ref_combo.clear()
        self.ref_combo.addItem("(Choose reference doc or map...)", None)
        for rp in rel_paths:
            self.ref_combo.addItem(rp, rp)
        for ir in img_rels:
            self.ref_combo.addItem(f"[Map] {ir}", ir)
        wv_root = self._world_vault_root()
        if wv_root and os.path.isdir(wv_root):
            for dp, dns, fns in os.walk(wv_root):
                dns[:] = sorted([d for d in dns if not d.startswith(".")])
                for fn in sorted(fns):
                    if fn.lower().endswith(".md") and not fn.startswith("."):
                        fp = os.path.join(dp, fn)
                        sub_rel = os.path.relpath(fp, wv_root)
                        self.ref_combo.addItem(f"[World] {sub_rel}", f"ABS:{fp}")
        if not IS_PUBLIC and self.tracker:
            for vname, vpath in discover_sibling_vault_dirs(self.tracker.root_folder).items():
                for dp, dns, fns in os.walk(vpath):
                    dns[:] = sorted([d for d in dns if not d.startswith(".")])
                    for fn in sorted(fns):
                        if fn.startswith("."):
                            continue
                        fp = os.path.join(dp, fn)
                        sub_rel = os.path.relpath(fp, vpath)
                        if vname in ("Characters", "Assorted notes") and fn.lower().endswith(".md"):
                            self.ref_combo.addItem(f"[{vname}] {sub_rel}", f"ABS:{fp}")
                        elif vname == "Images" and fn.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".svg")):
                            self.ref_combo.addItem(f"[Map] {vname}/{sub_rel}", f"ABS:{fp}")
        if prev:
            idx = self.ref_combo.findData(prev)
            if idx != -1:
                self.ref_combo.setCurrentIndex(idx)
        self.ref_combo.blockSignals(False)
        if self.ref_pane.isVisible():
            self._load_ref_document()

    def _load_ref_document(self):
        if not self.tracker:
            return
        rel = self.ref_combo.currentData()
        if not rel:
            self.ref_viewer.clear()
            self.ref_stack.setCurrentWidget(self.ref_viewer)
            return
        fp = rel[4:] if rel.startswith("ABS:") else os.path.join(self.tracker.root_folder, rel)
        if not os.path.isfile(fp):
            return
        if fp.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".svg")):
            pm = QIcon(fp).pixmap(1200, 1200) if fp.lower().endswith(".svg") else QPixmap(fp)
            self._ref_image_pixmap = pm if not pm.isNull() else None
            self._ref_image_zoom = 1.0
            self._render_ref_image()
            self.ref_stack.setCurrentWidget(self.ref_img_wrap)
        else:
            with open(fp, "r", encoding="utf-8", errors="replace") as f:
                raw_txt = f.read()
            card_html = None
            if not IS_PUBLIC and fp.lower().endswith(".md"):
                vdirs = discover_sibling_vault_dirs(self.tracker.root_folder)
                img_dirs = [vdirs["Images"]] if "Images" in vdirs else []
                card_html = render_character_card_html(raw_txt, fp, images_dirs=img_dirs, theme=THEMES[self.current_theme])
            if card_html:
                self.ref_viewer.setHtml(card_html)
            else:
                self.ref_viewer.setPlainText(raw_txt)
            self.ref_stack.setCurrentWidget(self.ref_viewer)

    def _zoom_ref_image(self, delta, reset=False):
        if reset:
            self._ref_image_zoom = 1.0
        else:
            self._ref_image_zoom = max(0.25, min(4.0, self._ref_image_zoom + delta))
        self._render_ref_image()

    def _render_ref_image(self):
        pm = self._ref_image_pixmap
        if pm is None or pm.isNull():
            self.ref_image_lbl.setText("(Unable to load image)")
            return
        target_w = max(80, int(pm.width() * self._ref_image_zoom))
        target_h = max(80, int(pm.height() * self._ref_image_zoom))
        if self._ref_image_zoom == 1.0:
            avail_w = max(200, self.ref_image_scroll.viewport().width() - 16)
            if pm.width() > avail_w:
                self.ref_image_lbl.setPixmap(pm.scaledToWidth(avail_w, Qt.SmoothTransformation))
                return
        self.ref_image_lbl.setPixmap(pm.scaled(target_w, target_h, Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def _open_wiki_link(self, target):
        clean = (target or "").strip()
        if not clean or not self.tracker or ":" in clean:
            return False
        root = self.tracker.root_folder
        c_low = clean.lower().replace("\\", "/")
        matched_rel = None
        for dp, dns, fns in os.walk(root):
            dns[:] = sorted([d for d in dns if not d.startswith(".")])
            for fn in sorted(fns):
                if fn.lower().endswith((".md", ".png", ".jpg", ".jpeg", ".webp", ".svg")) and not fn.startswith("."):
                    rel = os.path.relpath(os.path.join(dp, fn), root)
                    stem = os.path.splitext(fn)[0].lower()
                    if rel.lower().replace("\\", "/") == c_low or stem == c_low or c_low in stem:
                        matched_rel = rel
                        if stem == c_low:
                            break
            if matched_rel and os.path.splitext(os.path.basename(matched_rel))[0].lower() == c_low:
                break
        if matched_rel:
            self.split_view_act.setChecked(True)
            self.toggle_split_view(True)
            self._refresh_ref_combo()
            idx = self.ref_combo.findData(matched_rel)
            if idx != -1:
                self.ref_combo.setCurrentIndex(idx)
            self.show_toast(f"Opened [[{clean}]] in Split View")
            return True
        if not IS_PUBLIC:
            vault_hit = None
            for vname, vpath in discover_sibling_vault_dirs(root).items():
                for dp, dns, fns in os.walk(vpath):
                    dns[:] = sorted([d for d in dns if not d.startswith(".")])
                    for fn in sorted(fns):
                        if fn.lower().endswith((".md", ".png", ".jpg", ".jpeg", ".webp", ".svg")) and not fn.startswith("."):
                            fp = os.path.join(dp, fn)
                            stem = os.path.splitext(fn)[0].lower()
                            if stem == c_low or c_low in stem:
                                vault_hit = f"ABS:{fp}"
                                if stem == c_low:
                                    break
                    if vault_hit and os.path.splitext(os.path.basename(vault_hit[4:]))[0].lower() == c_low:
                        break
                if vault_hit and os.path.splitext(os.path.basename(vault_hit[4:]))[0].lower() == c_low:
                    break
            if vault_hit:
                self.split_view_act.setChecked(True)
                self.toggle_split_view(True)
                self._refresh_ref_combo()
                idx = self.ref_combo.findData(vault_hit)
                if idx != -1:
                    self.ref_combo.setCurrentIndex(idx)
                self.show_toast(f"Opened [[{clean}]] in Split View")
                return True
        # Check nested .notes/world/ files before searching single-file note tabs
        wv_root = self._world_vault_root()
        if wv_root and os.path.isdir(wv_root):
            wv_hit = None
            for dp, dns, fns in os.walk(wv_root):
                dns[:] = sorted([d for d in dns if not d.startswith(".")])
                for fn in sorted(fns):
                    if fn.lower().endswith(".md") and not fn.startswith("."):
                        fp = os.path.join(dp, fn)
                        sub_rel = os.path.relpath(fp, wv_root).lower().replace("\\", "/")
                        stem = os.path.splitext(fn)[0].lower()
                        if sub_rel == c_low or stem == c_low or c_low in stem:
                            wv_hit = f"ABS:{fp}"
                            if stem == c_low:
                                break
                if wv_hit and os.path.splitext(os.path.basename(wv_hit[4:]))[0].lower() == c_low:
                    break
            if wv_hit:
                self.split_view_act.setChecked(True)
                self.toggle_split_view(True)
                self._refresh_ref_combo()
                idx = self.ref_combo.findData(wv_hit)
                if idx != -1:
                    self.ref_combo.setCurrentIndex(idx)
                self.show_toast(f"Opened [[{clean}]] in Split View")
                return True
        # Fall back to searching .notes/*.md tabs
        notes_dir = os.path.join(root, ".notes")
        if os.path.isdir(notes_dir):
            for key in ("characters", "timeline", "lore", "general"):
                fp = os.path.join(notes_dir, f"{key}.md")
                if os.path.isfile(fp):
                    with open(fp, "r", encoding="utf-8", errors="replace") as f:
                        if c_low in f.read().lower():
                            self.toggle_notes_pane(True)
                            self._reopen_sub_tab(key)
                            self.show_toast(f"Found [[{clean}]] in {key.title()} notes")
                            return True
        self.show_toast(f"No note or file matching [[{clean}]] yet")
        return False

    def _apply_enabled_modes(self, modes, save=True):
        clean = [m for m in (modes or []) if m in MODE_ORDER]
        if not clean:
            clean = list(MODE_ORDER)
        self.enabled_modes = clean
        for m_id, act in getattr(self, "mode_actions", {}).items():
            act.setVisible(m_id in clean)
        for m_id, btn in getattr(self, "_welcome_mode_btns", {}).items():
            btn.setVisible(m_id in clean)
        if save:
            save_cfg({"enabled_modes": clean})
        if self.app_mode not in clean:
            self.switch_mode(clean[0])

    def _run_first_time_setup(self):
        if self._setup_completed:
            return
        dlg = FirstRunModesDialog(self, CORE_MODES)
        if dlg.exec() == QDialog.Accepted:
            self._apply_enabled_modes(dlg.get_selected_modes(), save=True)
        self._setup_completed = True
        save_cfg({"setup_completed": True, "enabled_modes": self.enabled_modes})

    def _load_campaign_strip(self):
        if not self.tracker or not hasattr(self, "cal_date_edit"):
            return
        data = load_campaign_tools(self.tracker.root_folder)
        cal = data.get("calendar", {})
        self.cal_date_edit.blockSignals(True)
        self.recap_edit.blockSignals(True)
        self.cal_date_edit.setText(cal.get("date_label", "Day 1"))
        self.recap_edit.setText(cal.get("recap", ""))
        self.cal_date_edit.blockSignals(False)
        self.recap_edit.blockSignals(False)

    def _save_campaign_strip(self):
        if not self.tracker:
            return
        data = load_campaign_tools(self.tracker.root_folder)
        cal = data.setdefault("calendar", {"date_label": "Day 1", "day_count": 1, "recap": ""})
        cal["date_label"] = self.cal_date_edit.text().strip() or "Day 1"
        cal["recap"] = self.recap_edit.text().strip()
        save_campaign_tools(self.tracker.root_folder, data)

    def _step_campaign_day(self, delta):
        if not self.tracker:
            return
        data = load_campaign_tools(self.tracker.root_folder)
        cal = data.setdefault("calendar", {"date_label": "Day 1", "day_count": 1, "recap": ""})
        cur = int(cal.get("day_count", 1))
        nxt = max(1, cur + delta)
        cal["day_count"] = nxt
        lbl = self.cal_date_edit.text().strip()
        if re.search(r"Day\s+\d+", lbl, re.IGNORECASE):
            lbl = re.sub(r"Day\s+\d+", f"Day {nxt}", lbl, count=1, flags=re.IGNORECASE)
        else:
            lbl = f"Day {nxt}"
        cal["date_label"] = lbl
        save_campaign_tools(self.tracker.root_folder, data)
        self._load_campaign_strip()

    def open_campaign_tools(self):
        if not self.tracker:
            self.show_toast("Open a campaign folder first.")
            return
        if self._campaign_tools_dlg is not None and self._campaign_tools_dlg.root_folder == self.tracker.root_folder:
            self._campaign_tools_dlg.refresh_random_tables()
            self._campaign_tools_dlg.show()
            self._campaign_tools_dlg.raise_()
            self._campaign_tools_dlg.activateWindow()
            return
        self._campaign_tools_dlg = CampaignToolsDialog(
            self,
            self.tracker.root_folder,
            get_active_text=lambda: self.editor.toPlainText(),
            theme=THEMES[self.current_theme],
        )
        self._campaign_tools_dlg.show()

    def insert_ttrpg_template(self, tpl_name):
        body = TTRPG_TEMPLATES.get(tpl_name, "")
        if not body or not self.current_rel_path:
            self.show_toast("Open a session or entry document first.")
            return
        cur = self.editor.textCursor()
        cur.insertText(("\n" if cur.positionInBlock() > 0 else "") + body)
        self.editor.setTextCursor(cur)
        self.show_toast(f"Inserted template: {tpl_name}")

    def insert_gm_secret_block(self):
        if not self.current_rel_path:
            return
        cur = self.editor.textCursor()
        sel = cur.selectedText().replace("\u2029", "\n")
        cur.insertText(f"[[GM: {sel or 'Secret / DC / twist'}]]")
        self.editor.setTextCursor(cur)

    def roll_doc_random_table(self):
        tables = extract_rollable_tables(self.editor.toPlainText())
        if not tables:
            self.show_toast("No rollable list or Markdown table found in this document.")
            return
        names = [f"{n} ({len(rows)})" for n, rows in tables]
        picked_name, ok = QInputDialog.getItem(self, "Roll Random Table", "Choose table:", names, 0, False)
        if ok and picked_name:
            idx = names.index(picked_name)
            t_name, entries = tables[idx]
            num, val = roll_table_entry(entries)
            QMessageBox.information(self, f"Roll: {t_name}", f"Rolled #{num} of {len(entries)}:\n\n{val}")

    def toggle_split_view(self, checked):
        self.ref_pane.setVisible(bool(checked))
        if hasattr(self, "split_btn"):
            self.split_btn.blockSignals(True)
            self.split_btn.setChecked(bool(checked))
            self.split_btn.blockSignals(False)
        if checked:
            self._load_ref_document()

    def delete_item_by_rel(self, rel_p):
        if not self.tracker or not rel_p:
            return
        ans = QMessageBox.question(
            self,
            "Delete Document",
            f"Move '{rel_p}' to Trash?\n\n(Any saved .snapshots/ backups will remain untouched.)",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ans != QMessageBox.Yes:
            return
        if rel_p == self.current_rel_path:
            self._clear_active_editor()
        full_p = os.path.join(self.tracker.root_folder, rel_p)
        if os.path.exists(full_p):
            try:
                moved_id = move_to_project_trash(self.tracker.root_folder, rel_p, tracker=self.tracker)
                if moved_id is None and os.path.exists(full_p):
                    if not QFile.moveToTrash(full_p) and os.path.exists(full_p):
                        os.remove(full_p)
                    self.tracker.remove_file_metadata(rel_p)
            except Exception:
                moved = bool(QFile.moveToTrash(full_p))
                if not moved and os.path.exists(full_p):
                    os.remove(full_p)
                self.tracker.remove_file_metadata(rel_p)
        else:
            self.tracker.remove_file_metadata(rel_p)
        self._session_passphrases.pop(rel_p, None)
        self.reload_tree()
        if self._show_timeline_dock and self.panel_layout.get("timeline") == "bottom":
            self._mount_bottom_timeline(select_tab=False)
        self.refresh_bottom_bar()
        if not self._switching_tab and 0 <= self._active_tab_idx < len(self.workspace_sessions):
            self._capture_active_tab_state()
            self._refresh_workspace_tab_ui()
            self._persist_workspace_tabs()


    def create_new_lecture_note(self):
        if not self.tracker:
            return
        root = self.tracker.root_folder
        existing_dirs = sorted([d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d)) and not d.startswith(".")])
        folders = ["Lecture Notes"] + [d for d in existing_dirs if d.lower() != "lecture notes"]
        folder, ok = QInputDialog.getItem(self, "New Lecture Note", "Select folder:", folders, 0, False)
        if not ok:
            return
        name, ok = QInputDialog.getText(self, "New Lecture Note", "Lecture title / filename (e.g. Week 1 - Intro):")
        if ok and name.strip():
            fn = name.strip() if name.strip().lower().endswith(".md") else f"{name.strip()}.md"
            target_dir = os.path.join(root, folder)
            os.makedirs(target_dir, exist_ok=True)
            full_p = os.path.join(target_dir, fn)
            if not os.path.exists(full_p):
                with open(full_p, "w", encoding="utf-8"):
                    pass
            rel_p = os.path.relpath(full_p, root)
            self.tracker.set_lecture_note(rel_p, True)
            self.reload_tree()
            self._open_chapter_rel(rel_p)

    def move_selected_chapter(self, direction):
        item = self.tree.currentItem()
        if item and item.data(0, Qt.UserRole):
            self.move_chapter_by_rel(item.data(0, Qt.UserRole), direction)

    def move_chapter_by_rel(self, rel_p, direction):
        if not self.tracker:
            return
        parent_dir = os.path.dirname(os.path.join(self.tracker.root_folder, rel_p))
        siblings = [os.path.relpath(os.path.join(parent_dir, fn), self.tracker.root_folder) for fn in os.listdir(parent_dir) if fn.lower().endswith(".md") and not fn.startswith(".") and fn != "worldbuilding_notes.md"]
        self.tracker.move_chapter(rel_p, direction, siblings)
        self.reload_tree()

    def on_editor_changed(self):
        if self._loading or not self.tracker or not self.current_rel_path:
            return
        self._sync_current_block_alignment()
        self._sync_format_bar()
        self._refresh_doc_outline()
        if self._read_mode:
            self._refresh_read_preview()
        self.is_dirty = True
        cur_ed = self.editor.textCursor()
        self._last_edit_pos = (self.current_rel_path, cur_ed.blockNumber() + 1, cur_ed.positionInBlock())
        self._update_window_title()
        if self.dim_paragraphs:
            self._apply_paragraph_dimming()
        self.tracker.record_keystroke()
        self._update_wikilink_completer()
        if self.autosave_idle_seconds > 0:
            self.idle_save_timer.start()


    def _selected_blocks(self):
        cur = self.editor.textCursor()
        doc = self.editor.document()
        start_blk = doc.findBlock(cur.selectionStart())
        end_pos = cur.selectionEnd()
        end_blk = doc.findBlock(end_pos)
        if end_pos > cur.selectionStart() and end_blk.position() == end_pos and end_blk.previous().isValid():
            end_blk = end_blk.previous()
        blocks = []
        blk = start_blk
        while blk.isValid():
            blocks.append(blk)
            if blk == end_blk:
                break
            blk = blk.next()
        return blocks

    def _rewrite_selected_blocks(self, new_style=None, new_align=None):
        blocks = self._selected_blocks()
        if not blocks:
            return
        doc = self.editor.document()
        edit_cur = QTextCursor(doc)
        prev_loading = self._loading
        self._loading = True
        edit_cur.beginEditBlock()
        try:
            for blk in reversed(blocks):
                cur_style, cur_align, inner, _pre, _suf = parse_block(blk.text())
                st = new_style if new_style is not None else cur_style
                al = new_align if new_align is not None else cur_align
                updated = format_block(st, al, inner)
                bc = QTextCursor(blk)
                bc.setPosition(blk.position())
                bc.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
                bc.insertText(updated)
                bf = blk.blockFormat()
                bf.setAlignment(_QT_ALIGNS.get(al, Qt.AlignLeft))
                QTextCursor(blk).setBlockFormat(bf)
        finally:
            edit_cur.endEditBlock()
            self._loading = prev_loading
        if self.tracker and self.current_rel_path:
            self.is_dirty = True
            self.tracker.record_keystroke()
            if self.autosave_idle_seconds > 0:
                self.idle_save_timer.start()
        self._sync_format_bar()
        self.editor.setFocus()

    def apply_block_style(self, style_key):
        self._rewrite_selected_blocks(new_style=style_key)


    def _auto_save_if_dirty(self):
        if self.is_dirty:
            self.save_current_chapter()

    def save_current_chapter(self, show_toast_msg=False):
        if not self.tracker or not self.current_full_path or not self.current_rel_path:
            return
        self.is_dirty = False
        self._update_window_title()
        self.idle_save_timer.stop()
        text = self.editor.toPlainText()
        out_text = text
        pw = self._session_passphrases.get(self.current_rel_path)
        if pw:
            out_text = encrypt_text(text, pw)
        atomic_write_text(self.current_full_path, out_text)
        wc = count_words(text, exclude_references=(self.app_mode == "uni"), exclude_cover=(self.app_mode == "uni"))
        self.tracker.update_chapter_words(self.current_rel_path, wc)
        self.last_saved_str = datetime.datetime.now().strftime("%H:%M:%S")
        self._update_tree_row_words(self.current_rel_path, wc)
        self.refresh_bottom_bar()
        if show_toast_msg:
            self.show_toast(f"Saved {os.path.basename(self.current_rel_path)}")

    def save_note_tab(self, key):
        if self._loading or not self.tracker or key not in self.note_editors:
            return
        if self.app_mode == "uni":
            if not self.current_rel_path:
                return
            notes_dir = os.path.join(self.tracker.root_folder, ".notes", self.current_rel_path.replace("/", "__"))
        else:
            notes_dir = os.path.join(self.tracker.root_folder, ".notes")
        atomic_write_text(os.path.join(notes_dir, f"{key}.md"), self.note_editors[key].toPlainText())

    def _chapter_note_path(self, rel_p=None):
        rel = rel_p or self.current_rel_path
        if not self.tracker or not rel:
            return None
        safe_name = rel.replace("/", "__").replace(chr(92), "__")
        ch_dir = os.path.join(self.tracker.root_folder, ".notes", "chapters")
        os.makedirs(ch_dir, exist_ok=True)
        return os.path.join(ch_dir, f"{safe_name}.md")

    def _load_chapter_note(self):
        if not self.tracker or not self.current_rel_path:
            self.chapter_note_editor.setEnabled(False)
            return
        fp = self._chapter_note_path()
        self._loading = True
        if fp and os.path.exists(fp):
            with open(fp, "r", encoding="utf-8", errors="replace") as f:
                self.chapter_note_editor.setPlainText(f.read())
        else:
            self.chapter_note_editor.setPlainText("")
        self._loading = False
        self.chapter_note_editor.setEnabled(True)
        name = os.path.splitext(os.path.basename(self.current_rel_path))[0]
        self.chapter_note_lbl.setText(f"Notes for: {self.current_rel_path}")
        self.chapter_note_editor.setPlaceholderText(f"Notes for {name}...")

    def save_chapter_note(self):
        if self._loading or not self.tracker or not self.current_rel_path:
            return
        fp = self._chapter_note_path()
        if fp:
            with open(fp, "w", encoding="utf-8") as f:
                f.write(self.chapter_note_editor.toPlainText())


    def save_notes(self):
        self.save_chapter_note()
        for key in self.note_editors:
            self.save_note_tab(key)
        self._save_world_vault_file()

    def _load_uni_assignment_notes(self):
        if not self.tracker or not self.current_rel_path:
            return
        notes_dir = os.path.join(self.tracker.root_folder, ".notes", self.current_rel_path.replace("/", "__"))
        os.makedirs(notes_dir, exist_ok=True)
        self._loading = True
        for key, te in self.note_editors.items():
            fp = os.path.join(notes_dir, f"{key}.md")
            if os.path.exists(fp):
                with open(fp, "r", encoding="utf-8", errors="replace") as f:
                    te.setPlainText(f.read())
            else:
                te.setPlainText("")
        self._loading = False

    def update_banner(self):
        t = THEMES[self.current_theme]
        if self.tracker and self.current_rel_path:
            is_lec = self.app_mode == "uni" and self.tracker.is_lecture_note(self.current_rel_path)
            is_ign = self.tracker.is_ignored(self.current_rel_path)
            if is_lec:
                st = "Lecture Note"
                pill_col = t["stages"].get("Outlining", t["muted"])
            elif is_ign:
                st = "IGNORED"
                pill_col = t["muted"]
            else:
                st = self.tracker.get_status(self.current_rel_path)
                pill_col = t["stages"].get(st, t["accent"])
            banner_txt = f"  {self.current_rel_path}"
            if self.app_mode != "uni":
                wc = count_words(self.editor.toPlainText())
                rt = format_reading_time(wc)
                if rt:
                    banner_txt += f"   •   {rt}"
            self.chapter_banner.setText(banner_txt)
            if hasattr(self, "stage_pill_btn"):
                self.stage_pill_btn.setText(f"{st} ▾" if not (is_lec or is_ign) else st)
                self.stage_pill_btn.setEnabled(not (is_lec or is_ign))
                self.stage_pill_btn.setStyleSheet(
                    f"QPushButton {{ background: {t['bg_panel']}; color: {pill_col}; border: 1px solid {pill_col}; "
                    f"border-radius: 10px; padding: 3px 10px; font-size: 11px; font-weight: bold; }}"
                    f"QPushButton:hover {{ background: {t['btn_hover']}; }}"
                )
                self.stage_pill_btn.setVisible(True)
        elif hasattr(self, "stage_pill_btn"):
            self.stage_pill_btn.setVisible(False)

    def toggle_pause(self):
        if not self.tracker:
            return
        paused = self.tracker.toggle_pause()
        self.pause_btn.setText("Resume Timer" if paused else "Pause Timer")
        self.refresh_bottom_bar()

    def refresh_bottom_bar(self):
        if not self.tracker:
            return
        if self.tracker.tick_sprint():
            self.sprint_btn.setText("Start Sprint")
            self.sprint_bar.setVisible(False)
            mins = int(round(self.tracker.sprint_total_secs / 60.0))
            QApplication.beep()
            QMessageBox.information(self, "Sprint Complete!", f"Time's up! ({mins} min sprint)" + chr(10) + f"Words written: {self.tracker.sprint_words:,}")
        ch_words = count_words(self.editor.toPlainText(), exclude_references=(self.app_mode == "uni"), exclude_cover=(self.app_mode == "uni")) if self.current_rel_path else 0
        s = self.tracker.get_summary_stats(self.current_rel_path, ch_words)
        tag = "  [PAUSED]" if self.tracker.is_paused else ("  [IDLE]" if self.tracker.is_idle_paused() else "")
        pace = f"  |  {s['pace_wph']:,} wph" if s["pace_wph"] > 0 else ""
        t_goal_m = s["daily_time_goal_mins"]
        time_str = f"  |  Time: {format_duration(s['today_secs'])}/{t_goal_m}m" if t_goal_m > 0 else f"  |  Time: {format_duration(s['today_secs'])}"
        if self.tracker.sprint_active:
            rem = int(max(0, self.tracker.sprint_remaining_secs))
            tot = int(max(1, self.tracker.sprint_total_secs))
            mm, ss = divmod(rem, 60)
            self.sprint_bar.setMaximum(tot)
            self.sprint_bar.setValue(max(0, tot - rem))
            self.sprint_bar.setFormat(f"SPRINT:  {mm:02d}:{ss:02d} remaining   •   +{self.tracker.sprint_words:,} words written")
            self.sprint_bar.setVisible(True)
        else:
            self.sprint_bar.setVisible(False)
        t = THEMES[self.current_theme]
        self._update_save_dot()
        if hasattr(self, "daily_goal_bar"):
            dg = s["daily_goal"]
            show_dg = dg > 0 and self.width() >= 900
            self.daily_goal_bar.setVisible(show_dg)
            if show_dg:
                self.daily_goal_bar.setMaximum(dg)
                self.daily_goal_bar.setValue(min(dg, s["today_words"]))
                pct = int(round(100.0 * s["today_words"] / max(1, dg)))
                self.daily_goal_bar.setToolTip(f"Daily goal: {s['today_words']:,} / {dg:,} words ({pct}%)")
        if self.spotify_bar is not None and self.spotify_bar._last_state:
            st_sp = self.spotify_bar._last_state
            has_media = not (st_sp.get("status") == "Stopped" and not st_sp.get("title"))
            self.spotify_bar.setVisible(self.show_spotify_bar and has_media and self.width() >= 960)
        if self.app_mode == "uni":
            if self.current_rel_path and self.tracker.is_lecture_note(self.current_rel_path):
                self.stats_label.setStyleSheet(f"font-weight: bold; color: {t['text']}; padding: 4px 8px;")
                cap_str = f"Lecture Note: {ch_words:,} words"
                self.stats_label.setText(f"{cap_str}  |  Today: {s['today_words']:,}w{time_str}{pace}{tag}" + (f"  |  Saved {self.last_saved_str}" if self.last_saved_str else ""))
            else:
                cap = self.tracker.get_word_cap(self.current_rel_path) if self.current_rel_path else 0
                due = self.tracker.get_due_countdown(self.current_rel_path) if self.current_rel_path else ""
                pace_info = self.tracker.get_due_pace(self.current_rel_path, ch_words) if self.current_rel_path else None
                pace_due = f" • {pace_info['words_per_day']:,}w/d needed" if (pace_info and pace_info["words_per_day"] > 0) else ""
                due_part = f" ({due}{pace_due})" if due else ""
                if cap > 0 and self.current_rel_path:
                    low_ok, high_ok = int(round(cap * 0.90)), int(round(cap * 1.10))
                    if ch_words > high_ok:
                        cap_str = f"Essay: {ch_words:,}/{cap:,}w [Safe: {low_ok:,}–{high_ok:,}] OVER +10% by +{ch_words - high_ok:,}w!{due_part}"
                        self.stats_label.setStyleSheet("font-weight: bold; color: #f38ba8; padding: 4px 8px;")
                    elif ch_words > cap:
                        cap_str = f"Essay: {ch_words:,}/{cap:,}w [Safe: {low_ok:,}–{high_ok:,}] (+{ch_words - cap:,}w in +10% buffer){due_part}"
                        self.stats_label.setStyleSheet(f"font-weight: bold; color: {t['accent']}; padding: 4px 8px;")
                    elif ch_words >= low_ok:
                        cap_str = f"Essay: {ch_words:,}/{cap:,}w [In ±10% Safe Zone: {low_ok:,}–{high_ok:,}]{due_part}"
                        self.stats_label.setStyleSheet("font-weight: bold; color: #a6e3a1; padding: 4px 8px;")
                    else:
                        cap_str = f"Essay: {ch_words:,}/{cap:,}w [Safe: {low_ok:,}–{high_ok:,}] ({low_ok - ch_words:,}w to -10% min){due_part}"
                        self.stats_label.setStyleSheet(f"font-weight: bold; color: {t['text']}; padding: 4px 8px;")
                else:
                    cap_str = f"Essay: {ch_words:,} words{due_part}"
                    self.stats_label.setStyleSheet(f"font-weight: bold; color: {t['text']}; padding: 4px 8px;")
                self.stats_label.setText(f"{cap_str}  |  Today: {s['today_words']:,}w{time_str}{pace}{tag}" + (f"  |  Saved {self.last_saved_str}" if self.last_saved_str else ""))
        elif self.app_mode == "campaign":
            self.stats_label.setStyleSheet(f"font-weight: bold; color: {t['text']}; padding: 4px 8px;")
            self.stats_label.setText(f"Session: {ch_words:,}w  |  Campaign: {s['book_total']:,}w  |  Today: {s['today_words']:,}w{time_str}{pace}{tag}" + (f"  |  Saved {self.last_saved_str}" if self.last_saved_str else ""))
        elif self.app_mode == "journal":
            st = self._get_app_streak_stats()
            self.stats_label.setStyleSheet(f"font-weight: bold; color: {t['text']}; padding: 4px 8px;")
            self.stats_label.setText(f"Entry: {ch_words:,}w  |  Streak: {st['current_streak']}d (Best: {st['longest_streak']}d)  |  Today: {s['today_words']:,}w{time_str}{tag}" + (f"  |  Saved {self.last_saved_str}" if self.last_saved_str else ""))
        elif self.app_mode == "screenplay":
            sc_mins = round(ch_words / 220.0, 1)
            tot_mins = int(round(s["book_total"] / 220.0))
            self.stats_label.setStyleSheet(f"font-weight: bold; color: {t['text']}; padding: 4px 8px;")
            self.stats_label.setText(f"Scene: {ch_words:,}w (~{sc_mins:.1f} min)  |  Script: {s['book_total']:,}w (~{tot_mins} min){time_str}{tag}" + (f"  |  Saved {self.last_saved_str}" if self.last_saved_str else ""))
        elif self.app_mode == "short_story":
            cap = self.tracker.get_word_cap(self.current_rel_path) if self.current_rel_path else 0
            if cap > 0 and self.current_rel_path:
                lo, hi = int(round(cap * 0.90)), int(round(cap * 1.10))
                col = "#f38ba8" if ch_words > hi else (t["accent"] if ch_words > cap else ("#a6e3a1" if ch_words >= lo else t["text"]))
                self.stats_label.setStyleSheet(f"font-weight: bold; color: {col}; padding: 4px 8px;")
                self.stats_label.setText(f"Story: {ch_words:,}/{cap:,}w [Safe: {lo:,}–{hi:,}]  |  Today: {s['today_words']:,}w{time_str}{tag}")
            else:
                self.stats_label.setStyleSheet(f"font-weight: bold; color: {t['text']}; padding: 4px 8px;")
                self.stats_label.setText(f"Story: {ch_words:,}w  |  Collection: {s['book_total']:,}w  |  Today: {s['today_words']:,}w{time_str}{tag}")
        elif self.app_mode == "research":
            self.stats_label.setStyleSheet(f"font-weight: bold; color: {t['text']}; padding: 4px 8px;")
            self.stats_label.setText(f"Section: {ch_words:,}w  |  Project: {s['book_total']:,}w  |  Today: {s['today_words']:,}w{time_str}{pace}{tag}")
        elif self.app_mode == "poetry":
            raw_txt = self.editor.toPlainText() if self.current_rel_path else ""
            lines_c = sum(1 for ln in raw_txt.splitlines() if ln.strip())
            stanzas = len([b for b in re.split(r"\n\s*\n", raw_txt.strip()) if b.strip()]) if raw_txt.strip() else 0
            syls = estimate_syllables(raw_txt)
            self.stats_label.setStyleSheet(f"font-weight: bold; color: {t['text']}; padding: 4px 8px;")
            self.stats_label.setText(f"Poem: {ch_words:,}w  |  Lines: {lines_c}  |  Stanzas: {stanzas}  |  ~{syls} syl{time_str}{tag}")
        elif self.app_mode == "blog":
            raw_txt = self.editor.toPlainText() if self.current_rel_path else ""
            rt = format_reading_time(ch_words) or "< 1 min read"
            grade = flesch_kincaid_grade(raw_txt)
            self.stats_label.setStyleSheet(f"font-weight: bold; color: {t['text']}; padding: 4px 8px;")
            self.stats_label.setText(f"Post: {ch_words:,}w ({rt} • Grade {grade:.1f})  |  Today: {s['today_words']:,}w{time_str}{tag}")
        elif self.app_mode == "wiki":
            bl = count_backlinks(self.tracker.root_folder, self.current_rel_path) if self.current_rel_path else 0
            pages = len(self.tracker.data.get("file_totals", {}))
            self.stats_label.setStyleSheet(f"font-weight: bold; color: {t['text']}; padding: 4px 8px;")
            self.stats_label.setText(f"Page: {ch_words:,}w  |  Backlinks: {bl}  |  Vault: {pages} pages" + (f"  |  Saved {self.last_saved_str}" if self.last_saved_str else ""))
        elif self.app_mode == "narrative":
            ns = count_narrative_stats(self.editor.toPlainText() if self.current_rel_path else "")
            self.stats_label.setStyleSheet(f"font-weight: bold; color: {t['text']}; padding: 4px 8px;")
            self.stats_label.setText(f"Node: {ch_words:,}w  |  Choices: {ns['choices']}  |  Dialogue: {ns['dialogue_lines']} lines{time_str}{tag}")
        else:
            self.stats_label.setStyleSheet(f"font-weight: bold; color: {t['text']}; padding: 4px 8px;")
            self.stats_label.setText(f"Ch: {ch_words:,}  |  Book: {s['book_total']:,}/{s['book_goal']:,}  |  Today: {s['today_words']:,}/{s['daily_goal']:,}{time_str}  |  Week: {s['week_words']:,}/{s['weekly_goal']:,}{pace}{tag}" + (f"  |  Saved {self.last_saved_str}" if self.last_saved_str else ""))

    def create_new_chapter(self, default_folder=None):
        if not self.tracker:
            return
        if self.app_mode == "journal":
            today = datetime.date.today()
            month_dir = today.strftime("%Y-%m")
            fn = f"{today.isoformat()}.md"
            rel_p = os.path.join(month_dir, fn)
            full_p = os.path.join(self.tracker.root_folder, rel_p)
            os.makedirs(os.path.dirname(full_p), exist_ok=True)
            if not os.path.exists(full_p):
                with open(full_p, "w", encoding="utf-8") as f:
                    f.write(f"# {today.strftime('%A, %d %B %Y')}\n\n")
            self.reload_tree()
            self._open_chapter_rel(rel_p)
            return
        arcs = self._list_all_project_folders()
        target_default = default_folder if default_folder is not None else self._selected_tree_folder()
        idx = arcs.index(target_default) if target_default in arcs else 0
        arc, ok = QInputDialog.getItem(self, "New File", "Select folder:", arcs, idx, False)
        if not ok:
            return
        name, ok = QInputDialog.getText(self, "New File", "Filename (use / for subfolders):")
        if ok and name.strip():
            raw = name.strip().replace("\\", "/").lstrip("/")
            fn = raw if raw.lower().endswith(".md") else f"{raw}.md"
            base_dir = self.tracker.root_folder if arc == "." else os.path.join(self.tracker.root_folder, arc)
            try:
                full_p = safe_subpath(self.tracker.root_folder, base_dir, fn)
            except ValueError as err:
                QMessageBox.warning(self, "Invalid Path", str(err))
                return
            os.makedirs(os.path.dirname(full_p), exist_ok=True)
            if not os.path.exists(full_p):
                with open(full_p, "w", encoding="utf-8"):
                    pass
            rel_p = os.path.relpath(full_p, self.tracker.root_folder)
            self.reload_tree()
            self._open_chapter_rel(rel_p)

    def create_new_arc(self, default_parent=None):
        if not self.tracker:
            return
        parents = self._list_all_project_folders()
        target_default = default_parent if default_parent is not None else self._selected_tree_folder()
        idx = parents.index(target_default) if target_default in parents else 0
        parent_dir, ok = QInputDialog.getItem(self, "New Folder", "Parent folder:", parents, idx, False)
        if not ok:
            return
        name, ok = QInputDialog.getText(self, "New Folder", "Folder name (use / for nested folders):")
        if ok and name.strip():
            raw = name.strip().replace("\\", "/").lstrip("/")
            base_dir = self.tracker.root_folder if parent_dir == "." else os.path.join(self.tracker.root_folder, parent_dir)
            try:
                target_dir = safe_subpath(self.tracker.root_folder, base_dir, raw)
            except ValueError as err:
                QMessageBox.warning(self, "Invalid Path", str(err))
                return
            os.makedirs(target_dir, exist_ok=True)
            self.reload_tree()


    def open_project_in_file_manager(self):
        if not self.tracker or not os.path.isdir(self.tracker.root_folder):
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.tracker.root_folder))

    def open_export_dialog(self, default_scope="book", default_arc=""):
        if not self.tracker:
            return
        self.save_current_chapter()
        arcs = self._list_all_project_folders()[1:]
        dlg = ExportDialog(self, self.tracker.root_folder, arcs, self.current_rel_path, default_scope, default_arc, cfg_loader=load_cfg, cfg_saver=save_cfg)
        if dlg.exec() == QDialog.Accepted:
            meta = {"institution": dlg.m_inst_edit.text().strip(), "name": dlg.m_name_edit.text().strip(), "student_id": dlg.m_id_edit.text().strip(), "paper": dlg.m_paper_edit.text().strip(), "lecturer": dlg.m_lect_edit.text().strip()}
            save_cfg({"massey_meta": meta})
            try:
                export_custom(
                    self.tracker.root_folder, dlg.path_edit.text().strip(),
                    scope=dlg.scope_combo.currentData(), arc_name=dlg.arc_combo.currentText(),
                    chapter_rel=self.current_rel_path or "", page_size_name=dlg.page_combo.currentText(),
                    page_breaks=dlg.breaks_chk.isChecked(), include_headings=dlg.headings_chk.isChecked(),
                    academic_style=dlg.academic_chk.isChecked(),
                    references_text=self.note_editors["general"].toPlainText() if self.app_mode == "uni" else "",
                    massey_meta=meta, text_styles=self.text_styles,
                    book_paragraph_style=self.book_paragraph_style,
                    strip_gm=dlg.handout_chk.isChecked(),
                    epub_cover_path=dlg.epub_cover_edit.text().strip() or None,
                    reference_doc_path=dlg.ref_doc_edit.text().strip() or None,
                )
                QMessageBox.information(self, "Export Complete", f"Exported to:{chr(10)}{dlg.path_edit.text().strip()}")
            except Exception as err:
                QMessageBox.warning(self, "Export Failed", str(err))

    def _known_project_folders(self):
        cfg = load_cfg()
        candidates = []
        for k, v in cfg.items():
            if k.endswith("_folder") and isinstance(v, str) and v:
                candidates.append(v)
        for v in cfg.get("recent_folders", []) or []:
            if isinstance(v, str) and v:
                candidates.append(v)
        for tab in (cfg.get("workspace_tabs", []) or []):
            if isinstance(tab, dict) and isinstance(tab.get("folder"), str) and tab["folder"]:
                candidates.append(tab["folder"])
        for tab in (getattr(self, "workspace_sessions", None) or []):
            if isinstance(tab, dict) and isinstance(tab.get("folder"), str) and tab["folder"]:
                candidates.append(tab["folder"])
        for v in (getattr(self, "mode_folders", None) or {}).values():
            if isinstance(v, str) and v:
                candidates.append(v)
        if self.tracker and self.tracker.root_folder:
            candidates.append(self.tracker.root_folder)
        return [p for p in candidates if os.path.isdir(p)]

    def _get_app_streak_stats(self):
        extra = self._known_project_folders()
        if self.tracker:
            return self.tracker.get_streak_stats(min_words=self.streak_min_words, extra_folders=extra)
        return get_app_wide_streak_stats(extra, min_words=self.streak_min_words)

    def edit_goals(self):
        if not self.tracker:
            return
        dlg = GoalsDialog(
            self,
            daily_goal=self.tracker.data.get("daily_goal", 500),
            weekly_goal=self.tracker.data.get("weekly_goal", 2500),
            book_goal=self.tracker.data.get("book_goal", 100000),
            writing_days=self.tracker.data.get("writing_days_per_week", 5),
            streak_min_words=self.streak_min_words,
        )
        if dlg.exec() == QDialog.Accepted:
            d, w, b, wd, smin = dlg.get_values()
            self.streak_min_words = max(1, int(smin))
            save_cfg({"streak_min_words": self.streak_min_words})
            self.tracker.set_goals(d, w, b, writing_days=wd)
            self.refresh_bottom_bar()

    def edit_assignment_meta(self):
        if not self.tracker or not self.current_rel_path:
            QMessageBox.information(self, "Assignment Settings", "Select an assignment file first.")
            return
        cap, ok1 = QInputDialog.getInt(self, "Word Cap", "Target word count (0 = no cap):", self.tracker.get_word_cap(self.current_rel_path), 0, 100000)
        if not ok1:
            return
        due, ok2 = QInputDialog.getText(self, "Due Date", "Due date (YYYY-MM-DD):", text=self.tracker.get_due_date(self.current_rel_path))
        if ok2:
            self.tracker.set_word_cap(self.current_rel_path, cap)
            self.tracker.set_due_date(self.current_rel_path, due)
            self.reload_tree()
            self.refresh_bottom_bar()

    def edit_time_goal(self):
        if not self.tracker:
            return
        mins, ok = QInputDialog.getInt(self, "Daily Time Goal", "Target active typing minutes/day:", self.tracker.data.get("daily_time_goal_minutes", 45), 0, 720)
        if ok:
            self.tracker.set_time_goal(mins)
            self.refresh_bottom_bar()

    def toggle_sprint(self):
        if not self.tracker:
            return
        if self.tracker.sprint_active:
            self.tracker.stop_sprint()
            self.sprint_btn.setText("Start Sprint")
            self.sprint_bar.setVisible(False)
            self.refresh_bottom_bar()
            return
        mins, ok = QInputDialog.getInt(self, "Start Sprint", "Sprint duration (minutes):", 25, 1, 240)
        if ok:
            self.tracker.start_sprint(mins)
            self.sprint_btn.setText("Stop Sprint")
            self.refresh_bottom_bar()

    def configure_idle_timeout(self):
        val, ok = QInputDialog.getDouble(self, "Idle Timeout", "Pause timer after inactivity (seconds):", self.idle_timeout_seconds, 1.0, 600.0, 0)
        if ok:
            self.idle_timeout_seconds = val
            if self.tracker:
                self.tracker.idle_timeout = val
            save_cfg({"idle_timeout_seconds": val})

    def add_backlog(self):
        if not self.tracker:
            return
        extra, ok = QInputDialog.getInt(self, "Add Backlogged Words", "Words to add:", 1000, 1, 500000)
        if ok:
            self.tracker.add_backlog(extra)
            self.refresh_bottom_bar()

    def show_detailed_stats(self):
        if not self.tracker:
            return
        ch_w = count_words(self.editor.toPlainText(), exclude_references=(self.app_mode == "uni"), exclude_cover=(self.app_mode == "uni")) if self.current_rel_path else 0
        s = self.tracker.get_summary_stats(self.current_rel_path, ch_w)
        st = self._get_app_streak_stats()
        rt = format_reading_time(ch_w)
        rt_line = f"\nCurrent Document: {ch_w:,} words ({rt})" if (self.current_rel_path and rt) else ""
        msg = (
            f"Book: {s['book_total']:,}/{s['book_goal']:,} ({s['book_pct']:.1f}%){rt_line}\n"
            f"Today: {s['today_words']:,}w ({format_duration(s['today_secs'])}) | Week: {s['week_words']:,}w | Month: {s['month_words']:,}w\n"
            f"Schedule: {s['writing_days_per_week']} days/week ({s['target_words_per_writing_day']:,}w/writing day)\n"
            f"App-Wide Streak: {st['current_streak']}d current  |  {st['longest_streak']}d longest  |  {st['active_days']} active day(s) (≥{st['min_words']:,}w/day across {st.get('project_count', 1)} project(s))\n"
            f"Est. Finish (actual): {s['est_date_actual'] or 'N/A'}  |  Est. Finish (goal): {s['est_date_goal'] or 'N/A'}"
        )
        if self.app_mode == "uni" and self.current_rel_path:
            p = self.tracker.get_due_pace(self.current_rel_path, ch_w)
            if p:
                if p.get("writing_days_per_week", 7) < 7 and p.get("writing_days_left", 0) > 0:
                    msg += (
                        f"\nDue-Date Pace: {p['words_per_writing_day']:,}w/writing day "
                        f"({p['writing_days_left']} writing day(s) left, {p['words_per_day']:,}w/calendar day, {p['words_remaining']:,}w left)"
                    )
                else:
                    msg += f"\nDue-Date Pace: {p['words_per_day']:,} words/day needed ({p['words_remaining']:,}w left, {p['days_left']}d left)"
        QMessageBox.information(self, "Progress & Projections", msg)

    def show_history_window(self):
        if not self.tracker:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Writing History, Streaks & Heatmap")
        dlg.resize(740, 560)
        lay = QVBoxLayout(dlg)

        st = self._get_app_streak_stats()
        t = THEMES[self.current_theme]
        streak_lbl = QLabel(
            f"App-Wide Streak: {st['current_streak']} day(s)   •   "
            f"Longest: {st['longest_streak']} day(s)   •   "
            f"Active Days: {st['active_days']} (≥{st['min_words']:,}w/day across {st.get('project_count', 1)} project(s))"
        )
        streak_lbl.setStyleSheet(f"font-weight: bold; color: {t['accent']}; padding: 4px 2px;")
        lay.addWidget(streak_lbl)

        # 12-week calendar heatmap
        hm_frame = QFrame()
        hm_grid = QGridLayout(hm_frame)
        hm_grid.setSpacing(3)
        hm_grid.setContentsMargins(2, 2, 2, 6)
        daily_map = st["daily_map"]
        d_goal = max(1, self.tracker.data.get("daily_goal", 500))
        today = datetime.date.today()
        start_col_date = today - datetime.timedelta(days=today.weekday() + 11 * 7)
        for row_idx, day_name in enumerate(["M", "T", "W", "T", "F", "S", "S"]):
            dl = QLabel(day_name)
            dl.setStyleSheet(f"color: {t['muted']}; font-size: 10px;")
            hm_grid.addWidget(dl, row_idx, 0)
        base_acc = QColor(t["accent"])
        for w_idx in range(12):
            for d_idx in range(7):
                d = start_col_date + datetime.timedelta(days=w_idx * 7 + d_idx)
                if d > today:
                    continue
                cnt = daily_map.get(d.isoformat(), 0)
                cell = QLabel()
                cell.setFixedSize(16, 16)
                cell.setToolTip(f"{d.isoformat()}: {cnt:,} words")
                if cnt <= 0:
                    bg = t["bg_bar"]
                else:
                    ratio = min(1.0, cnt / d_goal)
                    alpha = int(75 + ratio * 180)
                    bg = f"rgba({base_acc.red()}, {base_acc.green()}, {base_acc.blue()}, {alpha})"
                cell.setStyleSheet(f"background: {bg}; border: 1px solid {t['border']}; border-radius: 3px;")
                hm_grid.addWidget(cell, d_idx, w_idx + 1)
        hm_grid.setColumnStretch(13, 1)
        lay.addWidget(hm_frame)

        tbl = QTableWidget()
        headers = ["Date", "Typed", "Backlog", "Total", "Time", "WPH", "Sprints"]
        tbl.setColumnCount(len(headers))
        tbl.setHorizontalHeaderLabels(headers)
        tbl.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        items = sorted(self.tracker.data.get("daily", {}).items(), reverse=True)
        tbl.setRowCount(len(items))
        csv_rows = [headers]
        for r, (dk, e) in enumerate(items):
            w, bg, sc, sp = e.get("words", 0), e.get("backlog_words", 0), e.get("seconds", 0.0), e.get("sprints_count", 0)
            wph = int(round((w / sc) * 3600)) if (sc >= 30 and w > 0) else 0
            vals = [dk, f"{w:,}", f"{bg:,}", f"{w+bg:,}", format_duration(sc), f"{wph:,}" if wph else "—", str(sp)]
            csv_rows.append([dk, str(w), str(bg), str(w+bg), str(round(sc/60.0, 1)), str(wph), str(sp)])
            for c, v in enumerate(vals):
                tbl.setItem(r, c, QTableWidgetItem(v))
        lay.addWidget(tbl)
        btn = QPushButton("Export to CSV Spreadsheet")
        def _exp():
            out, _ = QFileDialog.getSaveFileName(dlg, "Export CSV", os.path.join(self.tracker.root_folder, "Writing_Log.csv"), "CSV (*.csv)")
            if out:
                with open(out, "w", newline="", encoding="utf-8") as f:
                    csv.writer(f).writerows(csv_rows)
                QMessageBox.information(dlg, "Saved", f"Saved to {out}")
        btn.clicked.connect(_exp)
        lay.addWidget(btn)
        dlg.exec()

    def configure_autosave(self):
        iv, ok1 = QInputDialog.getDouble(self, "Autosave", "Seconds AFTER stopping typing:", self.autosave_idle_seconds, 0.0, 600.0, 1)
        if not ok1:
            return
        mv, ok2 = QInputDialog.getDouble(self, "Autosave", "MINUTES between saves while writing:", round(self.autosave_interval_seconds / 60.0, 2), 0.0, 120.0, 1)
        if ok2:
            self.autosave_idle_seconds, self.autosave_interval_seconds = iv, mv * 60.0
            if iv > 0:
                self.idle_save_timer.setInterval(max(500, int(iv * 1000)))
            else:
                self.idle_save_timer.stop()
            if mv > 0:
                self.periodic_save_timer.setInterval(max(1000, int(mv * 60000)))
                self.periodic_save_timer.start()
            else:
                self.periodic_save_timer.stop()
            save_cfg({"autosave_idle_seconds": iv, "autosave_interval_seconds": mv * 60.0})

    def configure_cloud_backup(self):
        dest, ok = QInputDialog.getText(self, "Cloud Backup", "rclone destination:", text=self.backup_remote or PROFILE["cloud_placeholder"].removeprefix("e.g. "))
        if ok:
            self.backup_remote = dest.strip()
            ans = QMessageBox.question(self, "Auto-Backup", "Backup automatically on exit?", QMessageBox.Yes | QMessageBox.No)
            self.backup_on_exit = (ans == QMessageBox.Yes)
            save_cfg({"backup_remote": self.backup_remote, "backup_on_exit": self.backup_on_exit})

    def run_cloud_backup(self, silent=False):
        if not self.tracker:
            return
        if not self.backup_remote:
            self.configure_cloud_backup()
            if not self.backup_remote:
                return
        self.save_current_chapter()
        self.save_notes()
        self.backup_btn.setEnabled(False)
        self.backup_btn.setText("Backing up...")
        self.stats_label.setText("Backing up to cloud & syncing dictionary...")
        self.backup_worker = CloudBackupWorker(self.tracker.root_folder, self.backup_remote)
        def _on_bkp_conflict(newer_list):
            if not newer_list:
                return
            sample = "\n".join(f"• {rel} ({mt})" for rel, mt in newer_list[:10])
            extra = f"\n...and {len(newer_list) - 10} more" if len(newer_list) > 10 else ""
            QMessageBox.warning(
                self,
                "Remote Files Are Newer",
                f"Some cloud files are newer than your local copies ({PROFILE['sync_devices_hint']}).\n\n"
                f"{PROFILE['app_name']} ran rclone with --update so those newer remote files were NOT overwritten:\n\n"
                f"{sample}{extra}",
            )
        def _on_bkp_ok(msg):
            self.backup_btn.setEnabled(True)
            self.backup_btn.setText("Backup Now")
            if self.tracker:
                self.tracker.data = self.tracker._load()
                self.reload_tree()
            self.refresh_bottom_bar()
            try:
                from checker import load_custom_words
                load_custom_words()
                self.highlighter.rehighlight()
            except Exception:
                pass
            if not silent:
                self.show_toast(msg, duration_ms=4500)
        def _on_bkp_fail(err):
            self.backup_btn.setEnabled(True)
            self.backup_btn.setText("Backup Now")
            self.refresh_bottom_bar()
            QMessageBox.warning(self, "Backup Error", err)
        self.backup_worker.conflict_warning.connect(_on_bkp_conflict)
        self.backup_worker.finished_ok.connect(_on_bkp_ok)
        self.backup_worker.failed.connect(_on_bkp_fail)
        self.backup_worker.start()

    def open_find_replace(self):
        if self.tracker:
            self.save_current_chapter()
            FindReplaceDialog(self, self.tracker.root_folder, self.reload_tree).exec()

    def open_snapshots_dialog(self):
        if self.tracker and self.current_rel_path:
            self.open_snapshots_for_rel(self.current_rel_path)

    def open_snapshots_for_rel(self, rel_p):
        full_p = os.path.join(self.tracker.root_folder, rel_p)
        if rel_p == self.current_rel_path:
            cur_txt = self.editor.toPlainText()
        else:
            with open(full_p, "r", encoding="utf-8", errors="replace") as f:
                cur_txt = f.read()
        def _rest(txt):
            with open(full_p, "w", encoding="utf-8") as f:
                f.write(txt)
            if rel_p == self.current_rel_path:
                self._loading = True
                self.editor.setPlainText(txt)
                self._loading = False
                self._sync_all_block_alignments()
                self._sync_format_bar()
            self.reload_tree()
        SnapshotDialog(self, self.tracker.root_folder, rel_p, cur_txt, _rest).exec()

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
                (self.panel_layout["notes"] == "bottom" and not self._show_notes_pane)
                or (self.panel_layout["timeline"] == "bottom" and not self._show_timeline_dock)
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
        save_cfg({"companion_arrangement": arr})

    def _save_companion_geometry(self):
        if self._companion_win is None:
            return
        self._companion_size = [self._companion_win.width(), self._companion_win.height()]
        self._companion_pos = [self._companion_win.x(), self._companion_win.y()]
        save_cfg({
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
        save_cfg({"companion_arrangement": new_arr})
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
            elif tl_pos == "companion" and self.tracker is not None:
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
            save_cfg({"panel_layout": self.panel_layout, "show_timeline_dock": self._show_timeline_dock})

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
            is_uni = (self.app_mode == "uni")
            self.left_hdr.setVisible(lw >= 155)
            self.tree.setColumnHidden(2, lw < 245)
            self.tree.setColumnHidden(1, lw < 185)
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
                self.outline_btn.setVisible(cw >= 480 and self.tracker is not None)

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

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_responsive_panels()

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
        save_cfg({"splitter_ratios": None, "v_splitter_ratio": None})
        self._apply_panel_layout(save=True)
        self._apply_initial_splitter_sizes(use_saved=False)
        self.show_toast("Reset default panel layout")

    def _on_timeline_btn_toggled(self, checked):
        if self.panel_layout["timeline"] == "bottom":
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

    def configure_typography(self):
        dlg = TextStylesDialog(self, self.text_styles, self.editor_max_width, self.book_paragraph_style, self.editor_line_spacing)
        if dlg.exec() == QDialog.Accepted:
            styles, w, pstyle, line_spacing = dlg.get_values()
            self.text_styles = styles
            self.editor_font_family = styles["body"]["family"]
            self.editor_font_size = styles["body"]["size"]
            self.editor_max_width = w
            self.book_paragraph_style = pstyle
            self.editor_line_spacing = max(1.0, min(2.5, float(line_spacing)))
            self.editor.setFont(QFont(self.editor_font_family, self.editor_font_size))
            self.editor.setMinimumWidth(min(220, w))
            self.editor.setMaximumWidth(w)
            if hasattr(self, "editor_stack"):
                self.editor_stack.setMinimumWidth(min(220, w))
                self.editor_stack.setMaximumWidth(w)
                self.preview_browser.setMinimumWidth(min(220, w))
                self.preview_browser.setMaximumWidth(w)
            self.highlighter.set_text_styles(self.text_styles, muted_color=THEMES[self.current_theme]["muted"], bg_color=THEMES[self.current_theme]["bg_main"])
            self._sync_all_block_alignments()
            save_cfg({
                "text_styles": self.text_styles,
                "editor_font_family": self.editor_font_family,
                "editor_font_size": self.editor_font_size,
                "editor_max_width": self.editor_max_width,
                "book_paragraph_style": self.book_paragraph_style,
                "editor_line_spacing": self.editor_line_spacing,
            })

    def _insert_from_source_library(self, insert_text, apa_ref):
        if insert_text:
            self.editor.insertPlainText(insert_text)
        if apa_ref and self.app_mode == "uni":
            ref_ed = self.note_editors.get("general")
            if ref_ed is not None:
                cur_refs = ref_ed.toPlainText().strip()
                if apa_ref not in cur_refs:
                    updated = f"{cur_refs}\n\n{apa_ref}" if cur_refs else apa_ref
                    ref_ed.setPlainText(updated)
                    self.save_note_tab("general")

    def open_apa_helper(self):
        APAHelperDialog(self, on_insert_callback=self._insert_from_source_library).exec()

    def open_source_library(self):
        if not self.tracker:
            return
        SourceLibraryDialog(self, self.tracker.root_folder, on_insert_callback=self._insert_from_source_library).exec()

    def open_marker_navigator(self):
        if not self.tracker:
            return
        self.save_current_chapter()
        MarkerNavigatorDialog(self, self.tracker.root_folder, on_jump_callback=self._open_chapter_rel).exec()

    def insert_apa_citation(self):
        au, ok1 = QInputDialog.getText(self, "APA 7th Cite", "Author(s) (separate multiple with ';'):")
        if not ok1 or not au.strip():
            return
        yr, ok2 = QInputDialog.getText(self, "APA 7th Cite", "Year:", text="2024")
        if ok2:
            pg, _ = QInputDialog.getText(self, "APA 7th Cite", "Page (optional):")
            cite = format_apa7_intext(au, yr, pg)
            self.editor.insertPlainText(cite)

    def sort_references_az(self):
        ed = self.note_editors.get("general")
        if ed and ed.toPlainText().strip():
            lines = sorted([l.strip() for l in ed.toPlainText().splitlines() if l.strip()], key=str.lower)
            ed.setPlainText((chr(10) + chr(10)).join(lines))
            self.save_note_tab("general")

    def on_editor_context_menu(self, pos):
        menu = self.editor.createStandardContextMenu()
        cur = self.editor.cursorForPosition(pos)
        blk = cur.block()
        blk_text = blk.text()
        span = select_word_span_at(blk_text, cur.positionInBlock())
        if span is not None:
            m_start, m_end, raw_w = span
            cur.setPosition(blk.position() + m_start)
            cur.setPosition(blk.position() + m_end, QTextCursor.KeepAnchor)
            w = raw_w.strip("'\u2019")
        else:
            cur.select(QTextCursor.WordUnderCursor)
            w = cur.selectedText().strip("'\u2019")
        if w and self.highlighter.enabled:
            _st, _al, inner, pre_len, _suf = parse_block(blk_text)
            col_in_inner = (cur.selectionStart() - blk.position()) - pre_len
            cap_fix = check_word_capitalization(w.replace("\u2019", "'"), inner, col_in_inner) if col_in_inner >= 0 else None
            first = menu.actions()[0] if menu.actions() else None
            for s in get_suggestions(w, expected_cap=cap_fix):
                act = QAction(f"Replace: {s}", menu)
                act.triggered.connect(lambda checked=False, c=QTextCursor(cur), r=s: (c.beginEditBlock(), c.removeSelectedText(), c.insertText(r), c.endEditBlock()))
                menu.insertAction(first, act)
            if is_unknown_word(w):
                add_act = QAction(f"Add '{w}' to Dictionary", menu)
                add_act.triggered.connect(lambda checked=False, word=w: (add_custom_word(word), self.highlighter.rehighlight()))
                menu.insertAction(first, add_act)
        menu.exec(self.editor.mapToGlobal(pos))

    def toggle_spellcheck(self, checked):
        self.highlighter.enabled = checked
        self.highlighter.rehighlight()

    def _jump_to_current_line(self, line_no):
        blk = self.editor.document().findBlockByNumber(max(0, int(line_no) - 1))
        if blk.isValid():
            cur = QTextCursor(blk)
            cur.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
            self.editor.setTextCursor(cur)
            self.editor.ensureCursorVisible()
            self.raise_()
            self.activateWindow()
            self.editor.setFocus()

    def open_spellcheck_walkthrough(self):
        if not self.editor.toPlainText().strip():
            QMessageBox.information(self, "Spellcheck Walkthrough", "Open a document with some text first.")
            return
        SpellCheckDialog(self, self.editor, self.highlighter).exec()

    def run_grammar_check(self):
        txt = self.editor.toPlainText()
        if not txt.strip():
            QMessageBox.information(self, "Prose, Tense & Craft Check", "Current document is empty.")
            return
        title = self.current_rel_path or "Current Document"
        ProseCheckDialog(
            self,
            title,
            txt,
            academic_mode=(self.app_mode == "uni"),
            on_jump_line=self._jump_to_current_line,
            on_send_antigravity=self.open_antigravity_review,
        ).exec()

    def open_antigravity_review(self):
        txt = self.editor.toPlainText()
        if not self.tracker and not txt.strip():
            QMessageBox.information(self, "AI Deep Review", "Open a project folder or document first.")
            return
        self.save_current_chapter()
        root = self.tracker.root_folder if self.tracker else os.getcwd()
        arcs = sorted([d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d)) and not d.startswith(".")]) if self.tracker else []
        default_arc = os.path.dirname(self.current_rel_path).split(os.sep)[0] if (self.current_rel_path and os.sep in self.current_rel_path) else (arcs[0] if arcs else "")
        default_scope = "chapter" if (self.current_rel_path and txt.strip()) else "book"
        labels = self._tab_label_map()
        notes_dict = {labels[k]: ed.toPlainText() for k, ed in self.note_editors.items()}
        if not IS_PUBLIC and self.tracker:
            vdirs = discover_sibling_vault_dirs(self.tracker.root_folder)
            vchunks = []
            total_len = 0
            for vname in ("Characters", "Assorted notes"):
                vpath = vdirs.get(vname)
                if not vpath:
                    continue
                for dp, dns, fns in os.walk(vpath):
                    dns[:] = sorted([d for d in dns if not d.startswith(".")])
                    for fn in sorted(fns):
                        if not fn.lower().endswith(".md") or fn.startswith("."):
                            continue
                        fp = os.path.join(dp, fn)
                        try:
                            with open(fp, "r", encoding="utf-8", errors="replace") as f:
                                txt_v = f.read(1500).strip()
                        except Exception:
                            continue
                        if txt_v and total_len < 16000:
                            chunk = f"#### {vname}/{os.path.relpath(fp, vpath)}\n{txt_v}"
                            vchunks.append(chunk)
                            total_len += len(chunk)
            if vchunks:
                notes_dict["Vault Reference (Characters & Lore)"] = "\n\n".join(vchunks)
        ch_note = self.chapter_note_editor.toPlainText() if self.current_rel_path else ""
        def _append_note(review_md, scope="chapter"):
            if scope == "chapter" and self.current_rel_path:
                cur = self.chapter_note_editor.toPlainText().rstrip()
                self.chapter_note_editor.setPlainText((cur + review_md) if cur else review_md.lstrip())
                self.save_chapter_note()
            elif "general" in self.note_editors:
                ed = self.note_editors["general"]
                cur = ed.toPlainText().rstrip()
                ed.setPlainText((cur + review_md) if cur else review_md.lstrip())
                self.save_note_tab("general")
        AntigravityReviewDialog(
            self,
            root,
            self.current_rel_path or "",
            txt,
            notes_dict=notes_dict,
            chapter_note=ch_note,
            is_uni=(self.app_mode == "uni"),
            on_save_note_callback=_append_note,
            arcs=arcs,
            default_scope=default_scope,
            default_arc=default_arc,
        ).exec()

    def _build_help_pages(self):
        overview_md = f"""# {PROFILE['app_name']} — Overview & Shortcuts

## 1. Keyboard Shortcuts
- **F1**: Open this User Guide & Mode How-Tos
- **Ctrl + Tab / Ctrl + Shift + Tab**: Switch to next / previous Workspace Tab
- **Ctrl + W**: Close current Workspace Tab
- **Ctrl + P**: Command Palette (Quick Switcher for files, notes & commands)
- **Ctrl + O**: Open Project Folder
- **Ctrl + S**: Save current document immediately
- **Ctrl + N**: Create new document
- **Ctrl + E**: Open Export Studio (`.pdf`, `.odt`, `.docx`, `.epub`, `.md`)
- **Ctrl + B**: Backup project & dictionary to cloud now
- **Ctrl + F**: Find & Replace in current document
- **Ctrl + Shift + F**: Find & Replace across the whole project (auto-snapshots first)
- **Ctrl + Shift + H**: Search Across Project (with line snippets across docs & `.notes/world/`)
- **Ctrl + Shift + M**: Draft Markers & Comment Navigator (`[[TODO: ...]]`, `[[CHECK: ...]]`, etc.)
- **Ctrl + Shift + L**: Continuity & Research Lookup
- **Ctrl + Shift + T**: Story Timeline (narrative/story modes: Novel, Campaign, Screenplay, Short Story, Narrative)
- **Ctrl + Shift + V**: Toggle Reading / Preview Mode (**Browse Wiki** in Wiki Mode)
- **Alt + Left / Alt + Right**: Go Back / Forward inside **Browse Wiki** mode
- **Ctrl + Shift + R**: Lecture Notes & Source Library (with BibTeX import)
- **Ctrl + Shift + A**: AI Deep Review / Prompt Builder (auto-detects local CLIs or Copy & Paste)
- **Ctrl + Shift + G**: TTRPG GM Toolkit (Dice, Combat, Party, Clocks)
- **Shift + F7**: Interactive Spellcheck Walkthrough
- **F7**: Run NZ English Prose, Tense, Style & Tone Check
- **Ctrl + T**: Start / Stop Writing Sprint timer
- **Ctrl + G**: Edit Daily, Weekly, **Writing Days per Week**, **Streak Day Minimum** & Total word goals
- **Ctrl + H**: Open Writing History, **App-Wide Streaks** & 12-Week Heatmap
- **Ctrl + Shift + W**: Detailed Progress & Completion Projections report
- **Ctrl + Shift + S**: Toggle left-hand sidebar
- **Ctrl + Shift + N**: Toggle right-hand Notes drawer
- **Ctrl + \\\\**: Toggle Side-by-Side Reference / Image Map View
- **F11**: Focus Mode (hide left & right sidebars)
- **Shift + F11**: Fullscreen Window (remembered across launches)
- **Ctrl + = / Ctrl + - / Ctrl + 0**: Zoom In / Out / Reset Editor Zoom
- **Ctrl + R**: Full App Refresh (reload files, notes, dictionary, theme & timeline)
- **Ctrl + ,**: Open Unified Preferences (including Enabled Modes & Format Bar)

## 2. Switching & Enabling Modes
Use the **top Workspace Tab Bar** (`+` button) to keep multiple projects or modes open simultaneously and swap with a single click (`Ctrl + Tab` / `Ctrl + Shift + Tab`, `Ctrl + W` to close). You can also switch the current tab's mode under **Project → Switch Mode** and hide modes you don't use inside **Preferences → Writing & Panels → Enabled Modes**.

## 3. Timers, Autosave, Atomic Saves & Backups
- **Smart Activity Clock**: Auto-pauses after 15 seconds of inactivity (`[IDLE]`).
- **Dual Autosave**: Saves 3 seconds after you stop typing and every 1 minute during continuous writing.
- **Atomic Saves**: Chapters, notes, config, word logs, dictionaries, and timelines save via a temp file + atomic swap to prevent corruption on crash or power loss.
- **Standalone / Cloud Sync**: Uses ordered `rclone copy --update --filter` rules to prevent overwriting newer files edited on another device while keeping hidden files (like `.snapshots/`) out of backups. Also merges your word log and custom dictionary two-way.
"""

        markers_md = """# Markers, [[Links]] & #Tags

Use simple bracket and hash syntax directly in your prose. Everything stays plain Markdown so your files remain portable.

## 1. Inline Draft Markers (`[[TODO: ...]]`, `[[CHECK: ...]]`, etc.)
- Wrap reminders or revision notes anywhere in double brackets, for example:
  - `[[TODO: Tighten this dialogue beat]]`
  - `[[CHECK: Verify historical date]]`
  - `[[FIX: Aria's eye colour]]`
  - `[[NOTE: Foreshadow the harbour fire]]`
- **How they behave:**
  - Highlighted visually inside the editor so they stand out while drafting.
  - **Automatically excluded** from chapter, project, and assessment word counts.
  - **Automatically stripped** when exporting (`.pdf`, `.odt`, `.docx`, `.epub`, `.md`), printing, or running **Copy as Clean HTML**.
- **Draft Markers & Comments Navigator (`Ctrl + Shift + M`):** Lists every `[[...]]` marker across your entire project with a filter box. **Double-click** any row to jump straight to that file and line.

## 2. GM Secret Blocks (`[[GM: ...]]` / `[[SECRET: ...]]`)
- Highlighted purple in the editor for hidden traps, DCs, NPC motives, or twists.
- Tick **Player Handout** in Export Studio (`Ctrl + E`) to strip all `[[GM: ...]]` and `[[SECRET: ...]]` blocks cleanly while keeping player-facing text.

## 3. Branching Narrative Choices (`[[CHOICE: ...]]`)
- Mark interactive fiction or game dialogue branches with `[[CHOICE: Option text]]` (highlighted teal).
- Counted live in the bottom bar alongside dialogue cues (`CHARACTER: Line`) in **Comic / Game Narrative Mode**.

## 4. Clickable `[[Wiki-Links]]`
- Write `[[Character Name]]`, `[[Tavern]]`, or `[[Chapter Title]]` to link files and notes.
- **Ctrl + Click** any `[[Wiki-Link]]` to open the matching document, note, or image side-by-side in **Split View (`Ctrl + \\\\`)**.

## 5. `#Tags` & Backlinks
- Drop `#tag` labels anywhere in your drafts or notes (e.g. `#subplot-a`, `#revise`, `#lore`).
- Open **Write → Backlinks & #Tags...** to see every document linking back to the current file and browse all `#tags` across the project.
- Open **Continuity & Research Lookup (`Ctrl + Shift + L`)** to search names, dates, `#tags`, and phrases across both drafts and notes.

## 6. Read-Aloud / Blockquote Callouts
- Start any line with `> ` to render it as a warm-tinted callout block in the editor and a boxed cream callout in PDF/Print exports.
"""

        spotify_note = (
            "\n- **Spotify Mini-Player (Personal only):** Compact MPRIS2 controller in the bottom bar (auto-hides when Spotify is closed; toggle under **View → Panels & Layout**)."
            if not IS_PUBLIC else ""
        )
        editor_md = f"""# Editor, Panels & Tools

## 1. Formatting Bar, Auto-Lists & `Aa Styles`
- **Block styles & alignment:** Switch lines between **Title (`H1`)**, **Subtitle (`H2`)**, **Heading 3 (`H3`)**, and **Body**, align **Left / Center / Right / Justify**, and use live inline formatting (`**bold**`, `*italic*`, `~~strikethrough~~`, `` `code` ``), numbered lists, and scene breaks.
- **Customizable & Minimizable Format Bar:** Toggle individual buttons or turn on **Minimize Format Bar (Hover to Reveal)** inside **Preferences → Format Bar**.
- **Auto-Continuing Lists:** Pressing `Enter` on a bullet (`- `, `* `, `+ `), checkbox (`- [ ] `), or numbered list (`1. `) inserts the next item automatically; press `Enter` on an empty item (or delete the bullet) to exit, or use `Shift + Enter` for a plain newline.
- **`Aa Styles` dialog:** Customize font families, sizes, bold/italic, Style Presets, **line spacing (`1.0–2.0`)**, maximum page width, and **Paragraph Gap vs. First-Line Indent**.

## 2. Banner Controls, Views & Writing Comfort
- **Clickable Stage Pill:** Click the status badge in the banner to move the current document through your mode's stages.
- **Document Outline tab:** Live clickable list of `#` / `##` / `###` headings and footnotes inside long documents.
- **Corkboard & Reading / Preview Mode (`Ctrl + Shift + V`):** Switch narrative projects to index-card synopses, or toggle rendered Markdown reading mode (becomes **Browse Wiki** in Wiki Mode with Back/Forward/Home, clickable `[[Wiki-Links]]`, `#tags`, and Backlinks).
- **Search Across Project (`Ctrl + Shift + H`):** Fast full-text search with line snippets across both project documents and `.notes/world/`.
- **Distraction-Free Tools:** **Focus Mode (`F11`)**, **Fullscreen (`Shift + F11`)**, **Typewriter Scrolling**, **Dim Inactive Paragraphs**, **Smart Punctuation** (`—`, `…`, curly quotes), and **Zoom (`Ctrl + =` / `Ctrl + -` / `Ctrl + 0`)**.
- **Live Status Bar:** Shows word counts, live **`Selected: Xw`** count when highlighting text, daily goal bar, and a **`● Saved` / `● Unsaved`** indicator.{spotify_note}

## 3. Customizable Panels, Tabs & Split View
- **Collapse / Expand Arrows:** Hide either sidebar, the Notes drawer, or the bottom dock; large directional arrows remain along the edges to bring them back anytime.
- **`View → Panels & Layout`:** Move **Chapters** (Left / Right / Companion Window), **Notes & Worldbuilding** (Left / Right / Bottom / Companion Window), **Story Timeline** (Bottom Dock / Pop-out Window / Companion Window — narrative modes only), **Swap Left & Right Panels**, or **Reset Default Layout**.
- **Companion Window (2nd Screen):** Click `↗` on any panel header (or choose **Send All Panels to Companion Window**) to group any combination of Chapters, Notes, and Story Timeline together on a second monitor in **Side-by-Side** or **Tabbed** layout while keeping the main window pure writing. Click **Dock All Back** (or close the window) to restore them cleanly.
- **Closeable & Expanding Notes Tabs:** Selectively close tabs and reopen via `+ Tabs` or **View → Panels & Layout → Restore All Notes Tabs**. The active tab stays fully readable while inactive tabs shrink gracefully when narrow.
- **Split View (`Ctrl + \\\\`):** View any chapter, note, or zoomable image map (`.png`, `.jpg`, `.jpeg`, `.webp`, `.svg`) side-by-side.

## 4. Nested Folders, Imports & Document Management
- **Nested Folders & Worldbuilding Vault:** Create arbitrarily deep nested folders in both the main project tree and the **Worldbuilding → Folders** sub-tab (`.notes/world/`).
- **Live Filter:** Type in the sidebar filter box to narrow chapters, nested paths, tags, or stages instantly.
- **Drag-and-Drop & Move Up:** Drag files or entire folders to reorder or move them up/down the tree (or right-click **Move Up a Level** / **Move to Folder...**), preserving sidecar notes, snapshots, word caps, due dates, synopses, and Story Timeline references.
- **Right-Click Context Menu:** **Rename / Move**, **Duplicate**, **Snapshots...** (diff & restore; Bulk Find & Replace snapshots automatically), **Ignore** from word goals, **Mark as Lecture Note** (University mode), and **Delete**.
- **Multi-Format Import & Backups:** Import `.docx`, `.odt`, `.rtf`, `.html`, `.epub`, `.txt`, `.org`, `.rst`, `.tex`, and `.adoc` (or drop external files onto the sidebar, drop images into the editor, optionally split by headings), **Extract Text from PDF...**, **Export Project Backup (.zip)...**, and **Open Project Folder in File Manager**.

## 5. Story Timeline (`Ctrl + Shift + T` — Story / Narrative Modes)
- Available in **Novel**, **Campaign**, **Screenplay**, **Short Story**, and **Narrative** modes to track character locations across horizontal timepoints and assign **multiple chapters** to each timepoint.
- **Direct Inline Editing:** Double-click column headers, character names, or empty cells, or right-click headers for Beat Notes / Move / Delete.

## 6. Proofreading & Universal AI Review
- **Live NZ English Spellcheck & Auto-Fixes:** Bundled `en_NZ` dictionary + custom dictionary, capitalization & contraction apostrophe auto-fixes (including context-aware `cant` → `can't`), and plural/possessive support for custom words.
- **Spellcheck Walkthrough (`Shift + F7`) & Prose Check (`F7`):** Step through misspellings or run local tense, filter/crutch word, dialogue-tag, and academic contraction checks.
- **AI Deep Review (`Ctrl + Shift + A`):** Auto-detects installed local CLIs (**Antigravity**, **Claude Code**, **Gemini CLI**, **OpenAI Codex**, **Ollama (Local)**, **llm CLI**) or offers a **Copy & Paste Prompt Builder** if none is installed.

## 7. Goals, Updates, Export & Themes
- **Goals & App-Wide Streaks (`Ctrl + G` / `Ctrl + H`):** Choose **Writing Days per Week (`1–7`)** to auto-calculate weekly targets & due-date pace, set a **Streak Day Minimum**, and track streaks across all projects in the 12-week heatmap.
- **Auto-Check & In-App Updates:** Checks GitHub Releases on launch (toggleable in **Help** / **Preferences**) with formatted Markdown release notes and safe automatic swapping.
- **Export & Print (`Ctrl + E`):** Export to `.pdf` (A5 paperback or A4 academic), `.docx`, `.odt`, `.epub`, or `.md`, plus **Print Preview**, **Print**, and **Write → Copy as Clean HTML**.
- **Built-In Themes:** Switch anytime under **View → Theme** (`Catppuccin Mocha`, `Classic Paper`, `Warm Sepia`, `Nordic Slate`, `Solarized Light`).
"""

        pages = [
            ("Overview & Shortcuts", overview_md),
            ("Markers, [[Links]] & #Tags", markers_md),
            ("Editor, Panels & Tools", editor_md),
        ]
        for m_id in MODE_ORDER:
            lbl = MODES[m_id]["menu_label"].replace(" Mode", "")
            pages.append((lbl, MODE_GUIDES.get(m_id, f"# {lbl}\n")))
        return pages

    def show_help_window(self):
        dlg = QDialog(self)
        dlg.setWindowTitle(f"{PROFILE['app_name']} — User Guide, Mode How-Tos & Shortcuts")
        dlg.resize(860, 600)
        lay = QVBoxLayout(dlg)
        split = QSplitter(Qt.Horizontal)
        nav = QListWidget()
        nav.setMinimumWidth(220)
        nav.setMaximumWidth(280)
        guide = QTextEdit()
        guide.setReadOnly(True)
        guide.setFont(QFont("Sans", 11))

        pages = self._build_help_pages()
        active_row = 0
        offset = 3  # Core reference pages before per-mode guides
        for idx, m_id in enumerate(MODE_ORDER):
            if m_id == self.app_mode:
                active_row = offset + idx

        for title, _md in pages:
            nav.addItem(title)

        def _show_page(row):
            if 0 <= row < len(pages):
                guide.setMarkdown(pages[row][1])

        nav.currentRowChanged.connect(_show_page)
        nav.setCurrentRow(active_row)
        split.addWidget(nav)
        split.addWidget(guide)
        split.setSizes([240, 600])
        lay.addWidget(split, 1)

        btn = QPushButton("Close")
        btn.setFixedWidth(100)
        btn.clicked.connect(dlg.accept)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(btn)
        lay.addLayout(row)
        dlg.exec()

    def toggle_left_pane(self, checked):
        self._show_left_pane = bool(checked)
        self.toggle_left_act.setChecked(self._show_left_pane)
        self.left_pane_btn.blockSignals(True)
        self.left_pane_btn.setChecked(self._show_left_pane)
        self.left_pane_btn.blockSignals(False)
        self._apply_panel_layout(save=False)
        save_cfg({"show_left_pane": self._show_left_pane})

    def toggle_notes_pane(self, checked):
        self._show_notes_pane = bool(checked)
        self.toggle_notes_act.setChecked(self._show_notes_pane)
        self.notes_pane_btn.blockSignals(True)
        self.notes_pane_btn.setChecked(self._show_notes_pane)
        self.notes_pane_btn.blockSignals(False)
        self._apply_panel_layout(save=False)
        save_cfg({"show_notes_pane": self._show_notes_pane})

    def refresh_app(self):
        if self.is_dirty:
            self.save_current_chapter()

        cfg = load_cfg()
        theme_name = cfg.get("theme", self.current_theme)
        if theme_name in THEMES:
            self.current_theme = theme_name
        self.editor_font_family = cfg.get("editor_font_family", self.editor_font_family)
        self.editor_font_size = int(cfg.get("editor_font_size", self.editor_font_size))
        self.text_styles = normalize_text_styles(
            cfg.get("text_styles", self.text_styles),
            fallback_family=self.editor_font_family,
            fallback_size=self.editor_font_size,
        )
        self.editor_font_family = self.text_styles["body"]["family"]
        self.editor_font_size = self.text_styles["body"]["size"]
        self.editor_max_width = int(cfg.get("editor_max_width", self.editor_max_width))
        pstyle = cfg.get("book_paragraph_style", self.book_paragraph_style)
        if pstyle in ("gap", "indent"):
            self.book_paragraph_style = pstyle
        try:
            self.editor_line_spacing = max(1.0, min(2.5, float(cfg.get("editor_line_spacing", self.editor_line_spacing))))
        except (TypeError, ValueError):
            pass
        self.autosave_idle_seconds = float(cfg.get("autosave_idle_seconds", self.autosave_idle_seconds))
        self.autosave_interval_seconds = float(cfg.get("autosave_interval_seconds", self.autosave_interval_seconds))
        self.idle_timeout_seconds = float(cfg.get("idle_timeout_seconds", self.idle_timeout_seconds))
        self.backup_remote = cfg.get("backup_remote", self.backup_remote)
        self.backup_on_exit = bool(cfg.get("backup_on_exit", self.backup_on_exit))

        self.editor.setFont(QFont(self.editor_font_family, self.editor_font_size))
        self.editor.setMinimumWidth(min(220, self.editor_max_width))
        self.editor.setMaximumWidth(self.editor_max_width)
        self.idle_save_timer.setInterval(max(500, int(self.autosave_idle_seconds * 1000)))
        if self.autosave_interval_seconds > 0:
            self.periodic_save_timer.setInterval(max(1000, int(self.autosave_interval_seconds * 1000)))
            if not self.periodic_save_timer.isActive():
                self.periodic_save_timer.start()
        else:
            self.periodic_save_timer.stop()

        load_custom_words()
        if self.tracker and os.path.isdir(self.tracker.root_folder):
            root = self.tracker.root_folder
            active_rel = self.current_rel_path
            cur_line = self.editor.textCursor().blockNumber() if active_rel else 0
            scroll_pos = self.editor.verticalScrollBar().value() if active_rel else 0
            self.tracker = ProjectTracker(root, idle_timeout=self.idle_timeout_seconds, mode=self.app_mode)
            notes_dir = os.path.join(root, ".notes")
            if self.app_mode != "uni" and os.path.isdir(notes_dir):
                self._loading = True
                for key, te in self.note_editors.items():
                    fp = os.path.join(notes_dir, f"{key}.md")
                    if os.path.exists(fp):
                        with open(fp, "r", encoding="utf-8", errors="replace") as f:
                            te.setPlainText(f.read())
                    else:
                        te.setPlainText("")
                self._loading = False
            self.apply_theme(self.current_theme, save_pref=False)
            self._apply_mode_labels()
            self._sync_pane_expand_bars()
            self.reload_tree()
            self._reload_world_vault_tree()
            if active_rel and os.path.isfile(os.path.join(root, active_rel)):
                self.current_rel_path = None
                self.current_full_path = None
                self._open_chapter_rel(active_rel, restore_line=cur_line, restore_scroll=scroll_pos)
            elif active_rel:
                self._clear_active_editor()
            if self.split_view_act.isChecked():
                self._refresh_ref_combo()
            ch_list = self._collect_timeline_chapters()
            if self._timeline_widget is not None:
                self._timeline_widget.reload_from_disk(chapters=ch_list, theme=THEMES[self.current_theme])
            if self._timeline_dlg is not None:
                self._timeline_dlg.widget.reload_from_disk(chapters=ch_list, theme=THEMES[self.current_theme])
        else:
            self.apply_theme(self.current_theme, save_pref=False)
            self._apply_mode_labels()
            self._sync_pane_expand_bars()
        self.highlighter.rehighlight()
        self.update_banner()
        self.refresh_bottom_bar()
        self.show_toast("Refreshed")

    def _open_chapter_rel(self, rel_p, restore_line=0, restore_scroll=0):
        if not self.tracker:
            return
        full_p = os.path.join(self.tracker.root_folder, rel_p)
        if not os.path.isfile(full_p):
            return
        self.save_current_chapter()
        self.save_chapter_note()
        self.current_rel_path = rel_p
        self.current_full_path = full_p
        with open(full_p, "r", encoding="utf-8", errors="replace") as f:
            raw_content = f.read()
        if is_encrypted_text(raw_content):
            pw = self._session_passphrases.get(rel_p)
            if not pw:
                pw, ok = QInputDialog.getText(
                    self, "Unlock Encrypted File",
                    f"Enter passphrase to unlock '{os.path.basename(rel_p)}':",
                    QLineEdit.Password,
                )
                if not ok or not pw:
                    return
            try:
                content = decrypt_text(raw_content, pw)
            except Exception as err:
                self._session_passphrases.pop(rel_p, None)
                QMessageBox.warning(self, "Unlock Failed", str(err))
                return
            self._session_passphrases[rel_p] = pw
        else:
            content = raw_content
        self._loading = True
        self.editor.setPlainText(content)
        self._loading = False
        self.is_dirty = False
        self._sync_all_block_alignments()
        self._sync_format_bar()
        self._refresh_doc_outline()
        if self._read_mode:
            self._refresh_read_preview()
        self._load_chapter_note()
        if self.app_mode == "uni":
            self._load_uni_assignment_notes()
        self.update_banner()
        self.refresh_bottom_bar()
        # Select matching tree item
        root_it = self.tree.invisibleRootItem()
        stack = [root_it.child(i) for i in range(root_it.childCount())]
        while stack:
            it = stack.pop()
            if it.data(0, Qt.UserRole) == rel_p:
                self.tree.setCurrentItem(it)
                break
            for j in range(it.childCount()):
                stack.append(it.child(j))
        if restore_line > 0 or restore_scroll > 0:
            def _restore():
                if restore_line > 0:
                    blk = self.editor.document().findBlockByNumber(max(0, restore_line - 1))
                    if blk.isValid():
                        cur = QTextCursor(blk)
                        if restore_scroll == 0:
                            cur.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
                        self.editor.setTextCursor(cur)
                        self.editor.ensureCursorVisible()
                        self.editor.setFocus()
                if restore_scroll > 0:
                    self.editor.verticalScrollBar().setValue(restore_scroll)
            QTimer.singleShot(0, _restore)
        if not self._switching_tab and 0 <= self._active_tab_idx < len(self.workspace_sessions):
            self._capture_active_tab_state()
            self._refresh_workspace_tab_ui(self._active_tab_idx)
            self._persist_workspace_tabs()

    def _save_last_session(self):
        if not self.tracker:
            return
        cur_line = self.editor.textCursor().blockNumber() + 1 if self.current_rel_path else 0
        scroll_pos = self.editor.verticalScrollBar().value() if self.current_rel_path else 0
        save_cfg({
            "last_session": {
                "mode": self.app_mode,
                "folder": self.tracker.root_folder,
                "rel_path": self.current_rel_path or "",
                "cursor_line": cur_line,
                "scroll_pos": scroll_pos,
            }
        })

    def open_print_preview(self):
        if not self.tracker:
            return
        self.save_current_chapter()
        is_uni = self.app_mode == "uni"
        scope = "chapter" if (is_uni and self.current_rel_path) else "book"
        md_text = compile_export_markdown(
            self.tracker.root_folder,
            scope=scope,
            chapter_rel=self.current_rel_path or "",
            academic_style=is_uni,
            references_text=self.note_editors["general"].toPlainText() if is_uni else "",
            massey_meta=load_cfg().get("massey_meta", {}),
        )
        preview_print(self, md_text, "A4 (Standard)" if is_uni else "A5 (Paperback)", is_uni, text_styles=self.text_styles, book_paragraph_style=self.book_paragraph_style)

    def open_print_dialog(self):
        if not self.tracker:
            return
        self.save_current_chapter()
        is_uni = self.app_mode == "uni"
        scope = "chapter" if (is_uni and self.current_rel_path) else "book"
        md_text = compile_export_markdown(
            self.tracker.root_folder,
            scope=scope,
            chapter_rel=self.current_rel_path or "",
            academic_style=is_uni,
            references_text=self.note_editors["general"].toPlainText() if is_uni else "",
            massey_meta=load_cfg().get("massey_meta", {}),
        )
        print_document(self, md_text, "A4 (Standard)" if is_uni else "A5 (Paperback)", is_uni, text_styles=self.text_styles, book_paragraph_style=self.book_paragraph_style)

    def configure_shortcuts(self):
        dlg = ShortcutsDialog(self, self.shortcuts)
        if dlg.exec() == QDialog.Accepted:
            self.shortcuts = dlg.get_shortcuts()
            for key, act in self._shortcut_actions.items():
                act.setShortcut(QKeySequence(self.shortcuts.get(key, "")))
            self.act_bkp.setText(f"Backup to Cloud Now\t{self.shortcuts.get('backup_now', '')}")
            save_cfg({"shortcuts": self.shortcuts})

    def open_command_palette(self):
        items = []
        if self.tracker:
            root = self.tracker.root_folder
            for dp, dns, fns in os.walk(root):
                dns[:] = sorted([d for d in dns if not d.startswith(".")])
                for fn in sorted(fns):
                    if fn.lower().endswith(".md") and not fn.startswith(".") and fn != "worldbuilding_notes.md":
                        rel = os.path.relpath(os.path.join(dp, fn), root)
                        if self.app_mode == "uni":
                            kind = "Lecture" if self.tracker.is_lecture_note(rel) else "Assignment"
                        else:
                            kind = get_mode_cfg(self.app_mode)["palette_kind"]
                        items.append((rel, kind, lambda r=rel: self._open_chapter_rel(r)))
        labels = self._tab_label_map()
        items.append((labels["chapter_notes"], "Notes", lambda: (self.toggle_notes_pane(True), self._reopen_top_tab("chapter_notes"))))
        for key, _w in self._sub_tab_defs:
            items.append((labels[key], "Notes", lambda k=key: (self.toggle_notes_pane(True), self._reopen_sub_tab(k))))
        items.extend([
            ("New Workspace Tab (Open Mode / Project)", "Command", self._show_new_tab_menu),
            ("Next Workspace Tab", "Command", lambda: self.cycle_workspace_tab(1)),
            ("Close Current Workspace Tab", "Command", lambda: self.close_workspace_tab(self._active_tab_idx)),
            ("Toggle Left Sidebar (Chapters)", "Command", lambda: self.toggle_left_pane(not self.left_box.isVisible())),
            ("Toggle Right Notes Pane (Notes & Worldbuilding)", "Command", lambda: self.toggle_notes_pane(not self.notes_box.isVisible())),
            ("Export Studio...", "Command", lambda: self.open_export_dialog()),
            ("Print Preview...", "Command", self.open_print_preview),
            ("Print...", "Command", self.open_print_dialog),
            ("Continuity & Research Lookup...", "Command", self.open_continuity_lookup),
            ("Story Timeline (Characters & Chapters)...", "Command", self.open_story_timeline),
            ("Insert [[Wiki-Link]] (Ctrl+K)...", "Command", self.open_wiki_link_inserter),
            ("Jump to Last Edit (Ctrl+Shift+Backspace)", "Command", self.jump_to_last_edit),
            ("Search Across Project (Snippets)...", "Command", self.open_project_search),
            ("Import External Files to .md (.docx, .odt, .rtf, .epub, .html, .txt)...", "Command", self.import_external_files),
            ("Convert Existing Project Files to .md...", "Command", self.import_existing_odts),
            ("Extract Text from PDF...", "Command", self.extract_pdf_dialog),
            ("Export Project Backup (.zip)...", "Command", self.export_project_backup_zip),
            ("Open Project Folder in File Manager", "Command", self.open_project_in_file_manager),
            ("Toggle Minimize Format Bar (Hover to Reveal)", "Command", lambda: self.set_format_bar_minimized(not self.format_bar_minimized)),
            ("Toggle Reading / Preview Mode", "Command", lambda: self.read_mode_act.trigger()),
            ("Toggle Corkboard / Synopsis Cards", "Command", lambda: self.corkboard_act.trigger()),
            ("Insert Markdown Table...", "Command", self.insert_markdown_table),
            ("Insert Image File...", "Command", self.insert_local_image),
            ("Insert Footnote ([^1])", "Command", self.insert_footnote),
            ("Check for Updates...", "Command", self.check_for_updates_manual),
            *(
                [("Sardinia 1347 Interactive Story Map...", "Command", self.open_sardinia_map)]
                if not IS_PUBLIC
                else []
            ),
            ("Swap Left & Right Panels", "Command", self.swap_side_panels),
            ("Dock Story Timeline at Bottom", "Command", lambda: self.set_panel_location("timeline", "bottom")),
            ("Pop Out Story Timeline", "Command", lambda: self.set_panel_location("timeline", "popout")),
            ("Dock Notes & Worldbuilding at Bottom", "Command", lambda: self.set_panel_location("notes", "bottom")),
            ("Send All Panels to Companion Window (2nd Screen)", "Command", self.send_all_panels_to_companion),
            ("Dock All Companion Panels Back", "Command", self.dock_all_companion_panels),
            ("Toggle Companion Window Side-by-Side / Tabbed", "Command", self._toggle_companion_arrangement),
            ("Reset Default Panel Layout", "Command", self.reset_panel_layout),
            ("Spellcheck Walkthrough (Step Through Misspellings)...", "Command", self.open_spellcheck_walkthrough),
            ("Check Prose, Tense & Craft...", "Command", self.run_grammar_check),
            ("AI Deep Review...", "Command", self.open_antigravity_review),
            ("Draft Markers & Comment Navigator...", "Command", self.open_marker_navigator),
            ("Lecture Notes & Source Library...", "Command", self.open_source_library),
            ("APA 7th Reference & Citation Helper...", "Command", self.open_apa_helper),
            ("Restore All Notes Tabs", "Command", self._restore_all_tabs),
            ("Find & Replace in Current Document...", "Command", self.open_find_bar),
            ("Find & Replace Across Book...", "Command", self.open_find_replace),
            ("Rename Current Document...", "Command", self.rename_current_item),
            ("Duplicate Current Document", "Command", lambda: self.duplicate_item_by_rel(self.current_rel_path) if self.current_rel_path else None),
            ("Toggle Typewriter Scrolling", "Command", lambda: self.typewriter_act.trigger()),
            ("Toggle Smart Punctuation", "Command", lambda: self.smart_punct_act.trigger()),
            ("Zoom In Editor", "Command", lambda: self.zoom_editor(1)),
            ("Zoom Out Editor", "Command", lambda: self.zoom_editor(-1)),
            ("Reset Editor Zoom", "Command", self.reset_editor_zoom),
            ("Toggle Side-by-Side Reference View", "Command", lambda: self.split_view_act.trigger()),
            ("Writing History & Streak Heatmap...", "Command", self.show_history_window),
            ("Chapter Length Balance...", "Command", self.open_chapter_balance_dialog),
            ("Trash / Restore Deleted Files...", "Command", self.open_trash_dialog),
            ("Vault Health (Broken Links & Orphans)...", "Command", self.open_vault_health_dialog),
            ("Local Link Map...", "Command", self.open_local_link_map_dialog),
            ("Insert Markdown Table...", "Command", self.open_table_builder),
            ("Insert Footnote ([^n])", "Command", self.insert_next_footnote_cmd),
            ("Read Aloud (Selection / From Cursor)", "Command", self.read_aloud_current),
            ("Stop Read-Aloud", "Command", self.stop_read_aloud),
            ("Encrypt / Lock Current File...", "Command", self.encrypt_current_file),
            ("Remove File Encryption...", "Command", self.remove_current_file_encryption),
            ("Lock All Unlocked Files Now", "Command", self.lock_all_unlocked_files),
            ("Git Checkpoints...", "Command", self.open_git_checkpoints_dialog),
            ("Text Styles & Page Width...", "Command", self.configure_typography),
            ("Keyboard Shortcuts...", "Command", self.configure_shortcuts),
            ("Backup to Cloud Now", "Command", lambda: self.run_cloud_backup(False)),
            ("Toggle Focus Mode", "Command", lambda: self.focus_act.trigger()),
            ("Toggle Fullscreen Window", "Command", lambda: self.fullscreen_act.trigger()),
            ("Full App Refresh (Reload Project, Notes & Theme)", "Command", self.refresh_app),
            ("Preferences (Unified Settings)...", "Command", self.open_preferences),
            ("Report a Bug / Log Issue...", "Command", self.open_bug_report_dialog),
            (f"About {PROFILE['app_name']}...", "Command", self.show_about_dialog),
        ])
        dlg = CommandPaletteDialog(self, items)
        if dlg.exec() == QDialog.Accepted and dlg.chosen_callback:
            dlg.chosen_callback()

    def _rebuild_mode_tools_menu(self):
        m = self.mode_tools_menu
        m.clear()
        am = self.app_mode
        if am == "screenplay":
            m.setTitle("Screenplay")
            m.addAction("Insert Scene Heading (INT./EXT.)", lambda: self._insert_snippet("INT. LOCATION - DAY\n\n"))
            m.addAction("Insert Character + Dialogue", lambda: self._insert_snippet("CHARACTER\nDialogue line.\n\n"))
            m.addAction("Insert Parenthetical", lambda: self._insert_snippet("(quietly)\n"))
            m.addAction("Insert Transition (CUT TO:)", lambda: self._insert_snippet("\nCUT TO:\n\n"))
            m.menuAction().setVisible(True)
        elif am == "short_story":
            m.setTitle("Short Story")
            m.addAction("Submissions Tracker...", self.open_submissions_tracker)
            m.menuAction().setVisible(True)
        elif am == "poetry":
            m.setTitle("Poetry")
            m.addAction("Line-by-Line Syllable Breakdown...", self.open_syllable_breakdown)
            m.menuAction().setVisible(True)
        elif am == "blog":
            m.setTitle("Blog / Newsletter")
            m.addAction("Insert YAML Frontmatter", lambda: self._insert_snippet(f"---\ntitle: \ndate: {datetime.date.today().isoformat()}\nslug: \ntags: []\nexcerpt: \n---\n\n"))
            m.addAction("Copy as Clean HTML", self.copy_as_clean_html)
            m.menuAction().setVisible(True)
        elif am == "narrative":
            m.setTitle("Narrative")
            m.addAction("Insert Comic Page && Panel", lambda: self._insert_snippet("## Page 1\n### Panel 1\n**Art:** \nCHARACTER: \n\n"))
            m.addAction("Insert [[CHOICE: ...]]", lambda: self._insert_snippet("[[CHOICE: Option text]]\n"))
            m.addAction("Export Dialogue CSV...", self.export_narrative_dialogue_csv)
            m.menuAction().setVisible(True)
        else:
            m.menuAction().setVisible(False)

    def _insert_snippet(self, text):
        if not self.current_rel_path:
            self.show_toast("Open a document first.")
            return
        cur = self.editor.textCursor()
        cur.insertText(text)
        self.editor.setTextCursor(cur)

    def open_backlinks_tags_dialog(self):
        if not self.tracker:
            self.show_toast("Open a project folder first.")
            return
        BacklinksTagsDialog(self, self.tracker.root_folder, self.current_rel_path, on_jump_callback=self._open_chapter_rel).exec()

    def copy_as_clean_html(self):
        raw = self.editor.toPlainText()
        if not raw.strip():
            self.show_toast("Nothing to copy.")
            return ""
        doc = QTextDocument()
        doc.setMarkdown(strip_inline_markers(raw))
        out_html = doc.toHtml()
        QApplication.clipboard().setText(out_html)
        self.show_toast("Copied clean HTML to clipboard")
        return out_html

    def open_submissions_tracker(self):
        if not self.tracker:
            self.show_toast("Open a project folder first.")
            return
        default_st = os.path.splitext(os.path.basename(self.current_rel_path))[0] if self.current_rel_path else ""
        SubmissionsDialog(self, self.tracker.root_folder, default_story=default_st).exec()

    def open_syllable_breakdown(self):
        SyllableBreakdownDialog(self, self.editor.toPlainText()).exec()

    def export_narrative_dialogue_csv(self, output_path=None):
        if not self.tracker:
            return None
        out_p = output_path
        if not out_p:
            default_p = os.path.join(self.tracker.root_folder, "dialogue_export.csv")
            out_p, _ = QFileDialog.getSaveFileName(self, "Export Dialogue CSV", default_p, "CSV Files (*.csv)")
        if not out_p:
            return None
        cue_re = re.compile(r"^([A-Z][A-Z0-9 _.'-]{1,28}):\s+(.+)$")
        rows = []
        root = self.tracker.root_folder
        for dp, dns, fns in os.walk(root):
            dns[:] = sorted([d for d in dns if not d.startswith(".")])
            for fn in sorted(fns):
                if not fn.lower().endswith(".md") or fn.startswith("."):
                    continue
                fp = os.path.join(dp, fn)
                rel = os.path.relpath(fp, root)
                with open(fp, "r", encoding="utf-8", errors="replace") as f:
                    for ln, line in enumerate(f, 1):
                        m = cue_re.match(line.strip())
                        if m:
                            rows.append([rel, ln, m.group(1).strip(), m.group(2).strip()])
        with open(out_p, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["File", "Line", "Speaker", "Dialogue"])
            w.writerows(rows)
        self.show_toast(f"Exported {len(rows)} dialogue line(s) to CSV")
        return out_p

    def _open_abs_in_split_view(self, abs_ref):
        if not abs_ref:
            return
        ref = abs_ref if abs_ref.startswith("ABS:") else f"ABS:{abs_ref}"
        self.split_view_act.setChecked(True)
        self.toggle_split_view(True)
        self._refresh_ref_combo()
        idx = self.ref_combo.findData(ref)
        if idx != -1:
            self.ref_combo.setCurrentIndex(idx)

    def _collect_wikilink_candidates(self):
        cands = []
        seen = set()
        if not self.tracker:
            return cands
        root = self.tracker.root_folder
        def _add(name, kind):
            clean = (name or "").strip()
            low = clean.lower()
            if clean and low not in seen:
                seen.add(low)
                cands.append((clean, kind))
        for dp, dns, fns in os.walk(root):
            dns[:] = sorted([d for d in dns if not d.startswith(".")])
            for fn in sorted(fns):
                if fn.lower().endswith(".md") and not fn.startswith(".") and fn != "worldbuilding_notes.md":
                    _add(os.path.splitext(fn)[0], "Document")
        wv_root = self._world_vault_root()
        if wv_root and os.path.isdir(wv_root):
            for dp, dns, fns in os.walk(wv_root):
                dns[:] = sorted([d for d in dns if not d.startswith(".")])
                for fn in sorted(fns):
                    if fn.lower().endswith(".md") and not fn.startswith("."):
                        _add(os.path.splitext(fn)[0], "World")
        if not IS_PUBLIC:
            for vname, vpath in discover_sibling_vault_dirs(root).items():
                if vname not in ("Characters", "Assorted notes"):
                    continue
                for dp, dns, fns in os.walk(vpath):
                    dns[:] = sorted([d for d in dns if not d.startswith(".")])
                    for fn in sorted(fns):
                        if fn.lower().endswith(".md") and not fn.startswith("."):
                            _add(os.path.splitext(fn)[0], vname)
        cands.sort(key=lambda pair: pair[0].lower())
        return cands

    def open_wiki_link_inserter(self):
        if not self.tracker or not self.current_rel_path:
            self.show_toast("Open a document first.")
            return
        cands = self._collect_wikilink_candidates()
        if not cands:
            self.show_toast("No linkable documents or notes found.")
            return
        items = [
            (name, kind, lambda n=name: self.editor.textCursor().insertText(f"[[{n}]]"))
            for name, kind in cands
        ]
        dlg = CommandPaletteDialog(self, items)
        dlg.setWindowTitle("Insert [[Wiki-Link]]")
        if dlg.exec() == QDialog.Accepted and dlg.chosen_callback:
            dlg.chosen_callback()
            self.editor.setFocus()

    def jump_to_last_edit(self):
        if not self._last_edit_pos:
            self.show_toast("No recent edit position recorded yet.")
            return
        rel, line_no, col_no = self._last_edit_pos
        if rel and rel != self.current_rel_path:
            self._open_chapter_rel(rel, restore_line=line_no)
            return
        blk = self.editor.document().findBlockByNumber(max(0, line_no - 1))
        if blk.isValid():
            cur = QTextCursor(blk)
            cur.movePosition(QTextCursor.Right, QTextCursor.MoveAnchor, min(col_no, len(blk.text())))
            self.editor.setTextCursor(cur)
            self.editor.ensureCursorVisible()
            self.editor.setFocus()
            self.show_toast(f"Jumped to last edit (Line {line_no})")

    def toggle_sardinia_map_companion(self, checked=None):
        if IS_PUBLIC:
            return
        target = (not self._map_in_companion) if checked is None else bool(checked)
        self._map_in_companion = target
        if hasattr(self, "act_map_companion"):
            self.act_map_companion.blockSignals(True)
            self.act_map_companion.setChecked(target)
            self.act_map_companion.blockSignals(False)
        if target:
            if self._sardinia_map_dlg is not None:
                self._sardinia_map_dlg.close()
                self._sardinia_map_dlg = None
            self._apply_panel_layout(save=False)
            self.show_toast("Sardinia 1347 Map docked in Companion Window")
        else:
            self._apply_panel_layout(save=False)
            self.open_sardinia_map()

    def _reload_timeline_views(self):
        if self._timeline_widget is not None:
            self._timeline_widget.reload_from_disk()
        if self._timeline_dlg is not None:
            self._timeline_dlg.widget.reload_from_disk()
        if self._sardinia_map_widget is not None:
            self._sardinia_map_widget.reload_data()

    def open_sardinia_map(self):
        if IS_PUBLIC:
            return
        if not self.tracker:
            QMessageBox.information(self, "Sardinia 1347 Story Map", "Open your Sardinia project folder first.")
            return
        if self._map_in_companion:
            self._apply_panel_layout(save=False)
            return
        from sardinia_map import SardiniaMapDialog
        root = self.tracker.root_folder
        if self._sardinia_map_dlg is not None:
            if self._sardinia_map_dlg.root_folder == root:
                self._sardinia_map_dlg.reload_data()
                self._sardinia_map_dlg.show()
                self._sardinia_map_dlg.raise_()
                self._sardinia_map_dlg.activateWindow()
                return
            self._sardinia_map_dlg.close()
        self._sardinia_map_dlg = SardiniaMapDialog(
            self,
            root,
            on_open_chapter=self._open_chapter_rel,
            on_open_wiki_link=self._open_wiki_link,
            on_open_abs_note=self._open_abs_in_split_view,
            on_timeline_updated=self._reload_timeline_views,
            on_toggle_companion=lambda: self.toggle_sardinia_map_companion(True),
        )
        self._sardinia_map_dlg.setStyleSheet(build_stylesheet(THEMES[self.current_theme]))
        self._sardinia_map_dlg.show()
        self._sardinia_map_dlg.raise_()

    def open_continuity_lookup(self):
        if not self.tracker:
            return
        self.save_current_chapter()
        def _jump_lookup(ref, ln):
            if ref.startswith("ABS:"):
                self.split_view_act.setChecked(True)
                self.toggle_split_view(True)
                self._refresh_ref_combo()
                idx = self.ref_combo.findData(ref)
                if idx != -1:
                    self.ref_combo.setCurrentIndex(idx)
                return
            self._open_chapter_rel(ref, restore_line=ln)
        ContinuityLookupDialog(self, self.tracker.root_folder, on_jump_callback=_jump_lookup).exec()

    def open_story_timeline(self):
        if self.app_mode not in TIMELINE_MODES:
            self.show_toast("Story Timeline is available in narrative and story modes.")
            return
        if not self.tracker:
            QMessageBox.information(self, "Story Timeline", "Open a project folder first.")
            return
        self.save_current_chapter()
        self.save_notes()
        if self.panel_layout.get("timeline") == "bottom":
            self.toggle_timeline_dock(True)
            return
        chapters = self._collect_timeline_chapters()
        root = self.tracker.root_folder
        if self._timeline_dlg is not None:
            self._timeline_dlg.close()
        self._timeline_dlg = TimelineDialog(
            self,
            root,
            chapters=chapters,
            on_jump_chapter=self._open_chapter_rel,
            theme=THEMES[self.current_theme],
            on_timeline_md_exported=self._reload_timeline_note_tab,
            on_toggle_dock=lambda: self.set_panel_location("timeline", "bottom"),
        )
        self._timeline_dlg.setModal(False)
        self._timeline_dlg.show()
        self._timeline_dlg.raise_()
        self._timeline_dlg.activateWindow()

    def open_preferences(self):
        dlg = PreferencesDialog(self)
        if dlg.exec() != QDialog.Accepted:
            return
        vals = dlg.get_values()
        self.book_paragraph_style = vals["book_paragraph_style"]
        self.editor_max_width = vals["editor_max_width"]
        self.editor.setMinimumWidth(min(220, self.editor_max_width))
        self.editor.setMaximumWidth(self.editor_max_width)
        if hasattr(self, "editor_stack"):
            self.editor_stack.setMinimumWidth(min(220, self.editor_max_width))
            self.editor_stack.setMaximumWidth(self.editor_max_width)
            self.preview_browser.setMinimumWidth(min(220, self.editor_max_width))
            self.preview_browser.setMaximumWidth(self.editor_max_width)
        self.toggle_spell_act.setChecked(vals["spellcheck"])
        self.toggle_spellcheck(vals["spellcheck"])
        self.smart_punctuation = vals["smart_punctuation"]
        self.smart_punct_act.setChecked(self.smart_punctuation)
        self.auto_minor_correct = vals["auto_minor_correct"]
        self.auto_minor_correct_act.setChecked(self.auto_minor_correct)
        self.auto_check_updates = vals["auto_check_updates"]
        self.act_auto_updates.setChecked(self.auto_check_updates)
        self.format_bar_items = dict(DEFAULT_FORMAT_BAR_ITEMS)
        self.format_bar_items.update(vals["format_bar_items"])
        self._apply_format_bar_visibility()
        self.set_format_bar_minimized(vals["format_bar_minimized"], save=False)
        self.typewriter_mode = vals["typewriter_mode"]
        self.typewriter_act.setChecked(self.typewriter_mode)
        self.autosave_idle_seconds = vals["autosave_idle_seconds"]
        self.autosave_interval_seconds = vals["autosave_interval_seconds"]
        self.idle_timeout_seconds = vals["idle_timeout_seconds"]
        self.idle_save_timer.setInterval(max(500, int(self.autosave_idle_seconds * 1000)))
        if self.autosave_interval_seconds > 0:
            self.periodic_save_timer.setInterval(max(1000, int(self.autosave_interval_seconds * 1000)))
            if not self.periodic_save_timer.isActive():
                self.periodic_save_timer.start()
        else:
            self.periodic_save_timer.stop()
        if self.tracker:
            self.tracker.idle_timeout = self.idle_timeout_seconds
        self.backup_remote = vals["backup_remote"]
        self.backup_on_exit = vals["backup_on_exit"]
        self.panel_layout = dict(vals["panel_layout"])
        self._apply_enabled_modes(vals["enabled_modes"], save=False)
        self.shortcuts.update(vals["shortcuts"])
        for key, act in self._shortcut_actions.items():
            act.setShortcut(QKeySequence(self.shortcuts.get(key, "")))
        self.act_bkp.setText(f"Backup to Cloud Now\t{self.shortcuts.get('backup_now', '')}")
        self.apply_theme(vals["theme"], save_pref=False)
        self._apply_panel_layout(save=False)
        self._sync_all_block_alignments()
        save_cfg({
            "theme": self.current_theme,
            "book_paragraph_style": self.book_paragraph_style,
            "editor_max_width": self.editor_max_width,
            "smart_punctuation": self.smart_punctuation,
            "auto_minor_correct": self.auto_minor_correct,
            "auto_check_updates": self.auto_check_updates,
            "format_bar_minimized": self.format_bar_minimized,
            "format_bar_items": self.format_bar_items,
            "typewriter_mode": self.typewriter_mode,
            "autosave_idle_seconds": self.autosave_idle_seconds,
            "autosave_interval_seconds": self.autosave_interval_seconds,
            "idle_timeout_seconds": self.idle_timeout_seconds,
            "backup_remote": self.backup_remote,
            "backup_on_exit": self.backup_on_exit,
            "panel_layout": self.panel_layout,
            "enabled_modes": self.enabled_modes,
            "show_timeline_dock": self._show_timeline_dock,
            "shortcuts": self.shortcuts,
        })
        self.show_toast("Preferences saved")

    def _resolve_wiki_page_rel(self, target):
        clean = (target or "").strip()
        if not clean or not self.tracker or ":" in clean:
            return None
        root = self.tracker.root_folder
        c_low = clean.lower().replace("\\", "/")
        exact_stem = None
        partial_stem = None
        for dp, dns, fns in os.walk(root):
            dns[:] = sorted([d for d in dns if not d.startswith(".")])
            for fn in sorted(fns):
                if not fn.lower().endswith(".md") or fn.startswith(".") or fn == "worldbuilding_notes.md":
                    continue
                rel = os.path.relpath(os.path.join(dp, fn), root)
                rel_norm = rel.lower().replace("\\", "/")
                stem = os.path.splitext(fn)[0].lower()
                if rel_norm == c_low or rel_norm == c_low + ".md":
                    return rel
                if stem == c_low and exact_stem is None:
                    exact_stem = rel
                elif c_low in stem and partial_stem is None:
                    partial_stem = rel
        return exact_stem or partial_stem

    def _update_wiki_nav_ui(self):
        if not hasattr(self, "wiki_nav_bar"):
            return
        is_wiki_browse = bool(self._read_mode and self.app_mode == "wiki")
        self.wiki_nav_bar.setVisible(is_wiki_browse)
        if not is_wiki_browse:
            return
        self.wiki_back_btn.setEnabled(bool(self._wiki_nav_back))
        self.wiki_fwd_btn.setEnabled(bool(self._wiki_nav_fwd))
        if self.current_rel_path:
            parts = self.current_rel_path.replace("\\", "/").split("/")
            parts[-1] = os.path.splitext(parts[-1])[0]
            crumb = " › ".join(parts)
            stage = self.tracker.get_status(self.current_rel_path) if self.tracker else ""
            if stage:
                crumb = f"{crumb}  [{stage}]"
            self.wiki_breadcrumb_lbl.setText(crumb)
            self.wiki_breadcrumb_lbl.setToolTip(self.current_rel_path)
        else:
            self.wiki_breadcrumb_lbl.setText("Select a page to browse")
            self.wiki_breadcrumb_lbl.setToolTip("")

    def _navigate_wiki_page(self, rel_p, push_history=True):
        if not self.tracker or not rel_p:
            return False
        full_p = os.path.join(self.tracker.root_folder, rel_p)
        if not os.path.isfile(full_p):
            self.show_toast(f"Page not found: {rel_p}")
            return False
        prev_rel = self.current_rel_path
        if push_history and not self._wiki_nav_guard and prev_rel and prev_rel != rel_p:
            self._wiki_nav_back.append(prev_rel)
            if len(self._wiki_nav_back) > 50:
                self._wiki_nav_back = self._wiki_nav_back[-50:]
            self._wiki_nav_fwd.clear()
        self._wiki_nav_guard = True
        try:
            self._open_chapter_rel(rel_p)
            if not self._read_mode:
                self.toggle_read_mode(True)
            else:
                self._refresh_read_preview()
            if hasattr(self, "preview_browser"):
                self.preview_browser.verticalScrollBar().setValue(0)
        finally:
            self._wiki_nav_guard = False
        self._update_wiki_nav_ui()
        return True

    def _wiki_go_back(self):
        while self._wiki_nav_back:
            prev_rel = self._wiki_nav_back.pop()
            if self.tracker and os.path.isfile(os.path.join(self.tracker.root_folder, prev_rel)):
                if self.current_rel_path:
                    self._wiki_nav_fwd.append(self.current_rel_path)
                self._navigate_wiki_page(prev_rel, push_history=False)
                return
        self._update_wiki_nav_ui()

    def _wiki_go_forward(self):
        while self._wiki_nav_fwd:
            nxt_rel = self._wiki_nav_fwd.pop()
            if self.tracker and os.path.isfile(os.path.join(self.tracker.root_folder, nxt_rel)):
                if self.current_rel_path:
                    self._wiki_nav_back.append(self.current_rel_path)
                self._navigate_wiki_page(nxt_rel, push_history=False)
                return
        self._update_wiki_nav_ui()

    def _wiki_go_home(self):
        if not self.tracker:
            return
        for name in ("index", "home", "readme", "start", "overview"):
            hit = self._resolve_wiki_page_rel(name)
            if hit:
                self._navigate_wiki_page(hit, push_history=True)
                return
        root = self.tracker.root_folder
        first_rel = None
        for dp, dns, fns in os.walk(root):
            dns[:] = sorted([d for d in dns if not d.startswith(".")])
            for fn in sorted(fns):
                if fn.lower().endswith(".md") and not fn.startswith(".") and fn != "worldbuilding_notes.md":
                    first_rel = os.path.relpath(os.path.join(dp, fn), root)
                    break
            if first_rel:
                break
        if first_rel:
            self._navigate_wiki_page(first_rel, push_history=True)
        else:
            self.show_toast("No pages found in vault.")

    def _refresh_read_preview(self):
        if not hasattr(self, "preview_browser"):
            return
        root = self.tracker.root_folder if self.tracker else ""
        base_dir = os.path.dirname(self.current_full_path) if self.current_full_path else root
        raw_text = self.editor.toPlainText()
        t = THEMES[self.current_theme]
        html_doc = render_markdown_preview_html(
            raw_text,
            root_folder=base_dir or root,
            theme=t,
        )
        if self.app_mode == "wiki" and self.tracker and self.current_rel_path:
            import html as _html
            from urllib.parse import quote
            tags = sorted({m.group(1).lower() for m in re.finditer(r"(?:^|\s)#([A-Za-z][A-Za-z0-9_-]{1,32})", raw_text)})
            stem = os.path.splitext(os.path.basename(self.current_rel_path))[0]
            pat = re.compile(r"\[\[\s*" + re.escape(stem) + r"\s*\]\]", re.IGNORECASE)
            cur_norm = self.current_rel_path.replace("\\", "/").lower()
            backlinks = []
            for dp, dns, fns in os.walk(root):
                dns[:] = sorted([d for d in dns if not d.startswith(".")])
                for fn in sorted(fns):
                    if not fn.lower().endswith(".md") or fn.startswith(".") or fn == "worldbuilding_notes.md":
                        continue
                    fp = os.path.join(dp, fn)
                    rel = os.path.relpath(fp, root)
                    if rel.replace("\\", "/").lower() == cur_norm:
                        continue
                    try:
                        with open(fp, "r", encoding="utf-8", errors="replace") as f:
                            if pat.search(f.read()):
                                backlinks.append((rel, os.path.splitext(fn)[0]))
                    except Exception:
                        pass
            foot_parts = [
                f"<hr style='border:none; border-top:1px solid {t['border']}; margin-top:24px;'/>",
                f"<div style='font-size:0.9em; color:{t['muted']}; padding:6px 0;'>",
            ]
            if tags:
                tag_links = " ".join(
                    f"<a href='wikitag:{quote(tg)}' style='color:{t['accent']}; text-decoration:none; "
                    f"background:{t['bg_bar']}; padding:2px 6px; border-radius:4px; margin-right:4px;'>#{_html.escape(tg)}</a>"
                    for tg in tags
                )
                foot_parts.append(f"<p style='margin:6px 0;'><b>Tags:</b> {tag_links}</p>")
            if backlinks:
                bl_links = " · ".join(
                    f"<a href='wikipage:{quote(rel)}' style='color:{t['accent']}; text-decoration:none;'>{_html.escape(lbl)}</a>"
                    for rel, lbl in backlinks
                )
                foot_parts.append(f"<p style='margin:6px 0;'><b>Backlinks ({len(backlinks)}):</b> {bl_links}</p>")
            else:
                foot_parts.append("<p style='margin:6px 0;'><b>Backlinks (0):</b> No backlinks yet</p>")
            foot_parts.append("</div>")
            footer_html = "\n".join(foot_parts)
            if "</body>" in html_doc:
                html_doc = html_doc.replace("</body>", footer_html + "\n</body>", 1)
            else:
                html_doc += footer_html
        sb = self.preview_browser.verticalScrollBar()
        pos = sb.value()
        self.preview_browser.setHtml(html_doc)
        sb.setValue(pos)
        if self.app_mode == "wiki":
            self._update_wiki_nav_ui()


    def _create_missing_wiki_page(self, target, confirm=True):
        clean = (target or "").strip()
        if not clean or not self.tracker or ":" in clean:
            return False
        root = self.tracker.root_folder
        cur_dir = os.path.dirname(self.current_full_path) if self.current_full_path else root
        raw_rel = f"{clean}.md" if not clean.lower().endswith(".md") else clean
        try:
            full_p = safe_subpath(root, cur_dir, raw_rel)
        except ValueError as exc:
            self.show_toast(str(exc))
            return False
        if confirm:
            ans = QMessageBox.question(
                self,
                "Create Wiki Page",
                f"Page '[[{clean}]]' does not exist yet.\n\nCreate '{os.path.relpath(full_p, root)}' and open it for editing?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes,
            )
            if ans != QMessageBox.Yes:
                return False
        os.makedirs(os.path.dirname(full_p), exist_ok=True)
        if not os.path.exists(full_p):
            atomic_write_text(full_p, f"# {clean}\n\n")
        rel_p = os.path.relpath(full_p, root)
        self.reload_tree()
        self._open_chapter_rel(rel_p)
        if self._read_mode:
            self.toggle_read_mode(False)
        self.show_toast(f"Created wiki page: {rel_p}")
        return True

    def _on_preview_anchor_clicked(self, url):
        raw = url.toString()
        if raw.startswith("wikipage:"):
            from urllib.parse import unquote
            rel = unquote(raw[len("wikipage:"):])
            self._navigate_wiki_page(rel, push_history=True)
        elif raw.startswith("wikitag:"):
            self.open_backlinks_tags_dialog()
        elif raw.startswith("wikilink:"):
            from urllib.parse import unquote
            target = unquote(raw[len("wikilink:"):])
            if self.app_mode == "wiki" and self._read_mode:
                hit_rel = self._resolve_wiki_page_rel(target)
                if hit_rel:
                    self._navigate_wiki_page(hit_rel, push_history=True)
                    return
                if not self._open_wiki_link(target):
                    self._create_missing_wiki_page(target, confirm=True)
                return
            self._open_wiki_link(target)
        elif raw.startswith("#"):
            self.preview_browser.scrollToAnchor(raw[1:])
        elif raw.startswith(("http://", "https://")):
            QDesktopServices.openUrl(url)

    def toggle_corkboard_mode(self, checked):
        self._corkboard_mode = bool(checked)
        if hasattr(self, "corkboard_btn"):
            self.corkboard_btn.blockSignals(True)
            self.corkboard_btn.setChecked(self._corkboard_mode)
            self.corkboard_btn.blockSignals(False)
        if hasattr(self, "corkboard_act"):
            self.corkboard_act.blockSignals(True)
            self.corkboard_act.setChecked(self._corkboard_mode)
            self.corkboard_act.blockSignals(False)
        if self._corkboard_mode and self.tracker:
            self.save_current_chapter()
            self.corkboard_widget.load_project(self.tracker, theme=THEMES[self.current_theme], app_mode=self.app_mode)
            self.center_stack.setCurrentWidget(self.corkboard_widget)
        else:
            self._corkboard_mode = False
            self.center_stack.setCurrentWidget(self.editor_splitter)

    def _open_from_corkboard(self, rel_p):
        self.toggle_corkboard_mode(False)
        self._open_chapter_rel(rel_p)

    def _refresh_doc_outline(self):
        if not hasattr(self, "outline_list"):
            return
        self.outline_list.clear()
        text = self.editor.toPlainText()
        count = 0
        for line_no, line in enumerate(text.splitlines(), 1):
            style, _al, inner, _pre, _suf = parse_block(line)
            if style == "title":
                it = QListWidgetItem(f"{inner.strip() or '(Untitled)'}")
                f = it.font()
                f.setBold(True)
                it.setFont(f)
                it.setData(Qt.UserRole, line_no)
                self.outline_list.addItem(it)
                count += 1
            elif style == "subtitle":
                it = QListWidgetItem(f"  {inner.strip() or '(Untitled)'}")
                it.setData(Qt.UserRole, line_no)
                self.outline_list.addItem(it)
                count += 1
            elif style == "heading3":
                it = QListWidgetItem(f"    {inner.strip() or '(Untitled)'}")
                it.setData(Qt.UserRole, line_no)
                self.outline_list.addItem(it)
                count += 1
            else:
                fn_m = re.match(r"^\s*\[\^([^\]]+)\]:\s*(.*)$", line)
                if fn_m:
                    it = QListWidgetItem(f"  [^{fn_m.group(1)}] {fn_m.group(2)[:40]}")
                    it.setData(Qt.UserRole, line_no)
                    self.outline_list.addItem(it)
                    count += 1
        if hasattr(self, "outline_hint_lbl"):
            self.outline_hint_lbl.setText(f"Headings & footnotes ({count}):" if count else "No headings (# / ## / ###) or footnotes yet.")

    def _on_outline_item_clicked(self, item):
        line_no = item.data(Qt.UserRole) if item else None
        if line_no:
            if self._read_mode:
                self.toggle_read_mode(False)
            self._jump_to_current_line(line_no)

    def open_project_search(self):
        if not self.tracker:
            return
        self.save_current_chapter()
        self.save_notes()
        def _jump(source, rel_p, line_no):
            if source == "world":
                self.toggle_notes_pane(True)
                self._reopen_sub_tab("vault")
                self._open_world_vault_file(rel_p)
                blk = self.world_vault_editor.document().findBlockByNumber(max(0, int(line_no) - 1))
                if blk.isValid():
                    self.world_vault_editor.setTextCursor(QTextCursor(blk))
                    self.world_vault_editor.ensureCursorVisible()
                    self.world_vault_editor.setFocus()
            else:
                if self._corkboard_mode:
                    self.toggle_corkboard_mode(False)
                if self._read_mode:
                    self.toggle_read_mode(False)
                self._open_chapter_rel(rel_p)
                self._jump_to_current_line(line_no)
        ProjectSearchDialog(self, self.tracker.root_folder, on_jump_callback=_jump).exec()


    def toggle_auto_check_updates(self, checked):
        self.auto_check_updates = bool(checked)
        if hasattr(self, "act_auto_updates"):
            self.act_auto_updates.setChecked(self.auto_check_updates)
        save_cfg({"auto_check_updates": self.auto_check_updates})
        self.show_toast("Auto-check updates ON" if self.auto_check_updates else "Auto-check updates OFF")

    def _start_update_check(self, silent=False):
        if self._update_worker is not None and self._update_worker.isRunning():
            return
        self._update_check_silent = silent
        self._update_worker = UpdateCheckWorker(PROFILE["repo_url"], self.build_info["version"], parent=self)
        self._update_worker.update_available.connect(self._on_update_available)
        self._update_worker.up_to_date.connect(self._on_update_up_to_date)
        self._update_worker.check_failed.connect(self._on_update_check_failed)
        self._update_worker.start()

    def check_for_updates_manual(self):
        self.show_toast("Checking GitHub Releases for updates...")
        self._start_update_check(silent=False)

    def _on_update_available(self, info):
        dlg = UpdateDialog(self, self.build_info["version"], info, on_restart_apply=self.close)
        dlg.exec()

    def _on_update_up_to_date(self, latest):
        if not getattr(self, "_update_check_silent", False):
            QMessageBox.information(
                self,
                "Up to Date",
                f"{PROFILE['app_name']} v{self.build_info['version']} is up to date (latest release: v{latest}).",
            )

    def _on_update_check_failed(self, err):
        if not getattr(self, "_update_check_silent", False):
            QMessageBox.information(
                self,
                "Update Check",
                f"Could not check for updates right now:\n{err}",
            )

    def open_bug_report_dialog(self):
        BugReportDialog(
            self,
            build_info=self.build_info,
            active_mode=self.app_mode,
            theme=self.current_theme,
        ).exec()

    def show_about_dialog(self):
        mode = "Standalone bundle" if getattr(sys, "_MEIPASS", None) else "Source (.venv)"
        msg = QMessageBox(self)
        msg.setWindowTitle(f"About {PROFILE['app_name']}")
        msg.setText(f"<b>{PROFILE['app_name']} v{self.build_info['version']}</b>")
        msg.setInformativeText(
            f"Build date: {self.build_info['build_date']}\n"
            f"Runtime: {mode}\n"
            f"Python {sys.version.split()[0]}"
        )
        pm = _load_app_icon().pixmap(64, 64)
        if not pm.isNull():
            msg.setIconPixmap(pm)
        msg.exec()


    def _on_fmt_min_btn_clicked(self):
        if self.format_bar_minimized:
            self.set_format_bar_minimized(False)
        else:
            self.set_format_bar_minimized(True)


    def eventFilter(self, obj, event):
        if hasattr(self, "format_bar_host") and obj in (self.format_bar_host, getattr(self, "format_bar_strip", None)):
            if event.type() == QEvent.Enter:
                self._fmt_hover_hide_timer.stop()
                if QApplication.activePopupWidget() is None and self.format_bar_minimized and not self._fmt_hover_revealed:
                    if not self._fmt_hover_show_timer.isActive():
                        self._fmt_hover_show_timer.start()
            elif event.type() == QEvent.Leave:
                if obj is getattr(self, "format_bar_strip", None) and not self._fmt_hover_revealed:
                    self._fmt_hover_show_timer.stop()
                elif obj is self.format_bar_host:
                    self._fmt_hover_show_timer.stop()
                    if self.format_bar_minimized and self._fmt_hover_revealed:
                        self._fmt_hover_hide_timer.start()
        if hasattr(self, "workspace_tabs") and obj is self.workspace_tabs and event.type() == QEvent.MouseButtonRelease:
            if event.button() == Qt.MiddleButton:
                idx = self.workspace_tabs.tabAt(event.position().toPoint())
                if idx >= 0:
                    self.close_workspace_tab(idx)
                    return True
        if hasattr(self, "editor") and obj in (self.editor, self.editor.viewport()) and event.type() in (QEvent.DragEnter, QEvent.DragMove, QEvent.Drop):
            md = event.mimeData() if hasattr(event, "mimeData") else None
            if md and md.hasUrls():
                local_files = [u.toLocalFile() for u in md.urls() if u.isLocalFile() and os.path.isfile(u.toLocalFile())]
                if local_files:
                    if event.type() == QEvent.Drop:
                        img_exts = {".png", ".jpg", ".jpeg", ".webp", ".svg", ".gif"}
                        docs = []
                        for lp in local_files:
                            if os.path.splitext(lp)[1].lower() in img_exts:
                                self._insert_image_from_path(lp)
                            else:
                                docs.append(lp)
                        if docs:
                            self._handle_external_tree_drop(docs, self._selected_tree_folder())
                    event.acceptProposedAction()
                    return True
        if hasattr(self, "editor") and obj is self.editor.viewport() and event.type() == QEvent.MouseButtonRelease:
            if (event.modifiers() & Qt.ControlModifier) and event.button() == Qt.LeftButton:
                cur = self.editor.cursorForPosition(event.position().toPoint())
                line_txt = cur.block().text()
                col = cur.positionInBlock()
                for m in re.finditer(r"\[\[([^\[\]:\n]+)\]\]", line_txt):
                    if m.start() <= col <= m.end():
                        if self._open_wiki_link(m.group(1)):
                            return True
        if obj is getattr(self, "editor", None) and event.type() == QEvent.KeyPress:
            if getattr(self, "_wiki_completer", None) is not None and self._wiki_completer.isVisible():
                k = event.key()
                if k == Qt.Key_Down:
                    self._wiki_completer.move_selection(1)
                    return True
                if k == Qt.Key_Up:
                    self._wiki_completer.move_selection(-1)
                    return True
                if k in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Tab):
                    return self._wiki_completer.complete_into(self.editor)
                if k == Qt.Key_Escape:
                    self._wiki_completer.hide()
                    return True
            if not (event.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier)):
                txt = event.text()
                cur = self.editor.textCursor()
                wrap_pairs = {'"': ('"', '"'), "(": ("(", ")"), "*": ("*", "*"), "[": ("[", "]")}
                if cur.hasSelection() and txt in wrap_pairs:
                    op, cl = wrap_pairs[txt]
                    sel = cur.selectedText()
                    start = cur.selectionStart()
                    cur.beginEditBlock()
                    cur.insertText(op + sel + cl)
                    cur.endEditBlock()
                    cur.setPosition(start + len(op))
                    cur.setPosition(start + len(op) + len(sel), QTextCursor.KeepAnchor)
                    self.editor.setTextCursor(cur)
                    return True
                if self.auto_minor_correct and not cur.hasSelection():
                    if event.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter, Qt.Key_Tab) or txt in (" ", ".", ",", "!", "?", ";", ":", ")", '"', "\u201d", "—"):
                        apply_minor_autocorrect(self.editor, next_char=txt or " ")
                if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not (event.modifiers() & Qt.ShiftModifier):
                    if apply_list_continuation(self.editor):
                        return True
                if self.smart_punctuation and txt in ("-", ".", '"', "'") and apply_smart_punctuation(self.editor, txt):
                    return True
        if event.type() == QEvent.KeyPress and event.key() == Qt.Key_Escape:
            if getattr(self, "find_bar", None) and self.find_bar.isVisible() and obj in (self.doc_find_edit, self.doc_repl_edit):
                self.close_find_bar()
                return True
        if event.type() in (QEvent.ShortcutOverride, QEvent.KeyPress):
            bkp_seq = QKeySequence(self.shortcuts.get("backup_now", "Ctrl+B"))
            if not bkp_seq.isEmpty():
                combo = event.keyCombination()
                if QKeySequence(combo) == bkp_seq:
                    if QApplication.activeModalWidget() is not None or isinstance(QApplication.focusWidget(), QLineEdit):
                        return super().eventFilter(obj, event)
                    if self.tracker is not None:
                        if event.type() == QEvent.ShortcutOverride:
                            event.accept()
                        else:
                            self.run_cloud_backup(False)
                        return True
        return super().eventFilter(obj, event)

    def toggle_fullscreen(self, checked):
        if checked:
            if not self.isFullScreen():
                if not self.isMaximized():
                    self._last_normal_size = [self.width(), self.height()]
                self.showFullScreen()
        else:
            if self.isFullScreen():
                self.showNormal()

    def show_with_saved_state(self):
        st = self._initial_window_state
        if st == "fullscreen":
            self.fullscreen_act.setChecked(True)
            self.showFullScreen()
            QTimer.singleShot(0, lambda: self.showFullScreen() if not self.isFullScreen() else None)
        elif st == "maximized":
            self.showMaximized()
            QTimer.singleShot(0, lambda: self.showMaximized() if not self.isMaximized() else None)
        else:
            self.show()
        QTimer.singleShot(50, self._apply_initial_splitter_sizes)
        if not self._setup_completed and not self._has_prior_history and os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            QTimer.singleShot(120, self._run_first_time_setup)
        if self.auto_check_updates and os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            QTimer.singleShot(3000, lambda: self._start_update_check(silent=True))

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange and hasattr(self, "fullscreen_act"):
            self.fullscreen_act.blockSignals(True)
            self.fullscreen_act.setChecked(self.isFullScreen())
            self.fullscreen_act.blockSignals(False)

    def _save_window_state(self):
        if self.isFullScreen():
            state = "fullscreen"
            sz = self._last_normal_size
        elif self.isMaximized():
            state = "maximized"
            sz = self._last_normal_size
        else:
            state = "normal"
            sz = [self.width(), self.height()]
            self._last_normal_size = sz
        save_cfg({
            "window_state": state,
            "window_size": sz,
            "splitter_ratios": self._saved_splitter_ratios,
            "v_splitter_ratio": self._saved_v_ratio,
        })

    def toggle_spotify_bar(self, checked=None):
        if IS_PUBLIC or self.spotify_bar is None:
            return
        self.show_spotify_bar = (not self.show_spotify_bar) if checked is None else bool(checked)
        if hasattr(self, "act_spotify_bar"):
            self.act_spotify_bar.setChecked(self.show_spotify_bar)
        cfg = load_cfg()
        cfg["show_spotify_bar"] = self.show_spotify_bar
        save_cfg(cfg)
        self.spotify_bar.set_user_enabled(self.show_spotify_bar)

    def _update_wikilink_completer(self):
        comp = getattr(self, "_wiki_completer", None)
        if comp is None or not self.tracker or not self.current_rel_path:
            return
        cur = self.editor.textCursor()
        if cur.hasSelection():
            comp.hide()
            return
        before = cur.block().text()[:cur.positionInBlock()]
        match = extract_open_wikilink_query(before)
        if not match:
            comp.hide()
            return
        _start, query = match
        raw_cands = self._collect_wikilink_candidates()
        candidates = [c[0] if isinstance(c, (tuple, list)) and c else str(c) for c in raw_cands]
        comp.show_for_editor(self.editor, candidates, query)

    def open_trash_dialog(self):
        if not self.tracker:
            return
        def _after_restore(restored_rel):
            self.reload_tree()
            self.refresh_bottom_bar()
            self.show_toast(f"Restored {restored_rel}")
        dlg = TrashDialog(self, self.tracker.root_folder, tracker=self.tracker, on_restored=_after_restore)
        dlg.exec()

    def open_table_builder(self):
        dlg = TableBuilderDialog(self)
        if dlg.exec() == QDialog.Accepted and dlg.result_markdown:
            self._insert_snippet("\n" + dlg.result_markdown + "\n")

    def insert_next_footnote_cmd(self):
        if hasattr(self, "editor") and self.current_rel_path:
            insert_next_footnote(self.editor)

    def open_chapter_balance_dialog(self):
        if not self.tracker:
            return
        theme = THEMES.get(self.current_theme_name, {})
        dlg = ChapterBalanceDialog(
            self, self.tracker.root_folder, tracker=self.tracker, theme=theme,
            on_open_rel=lambda rp: self._open_chapter_rel(rp),
        )
        dlg.exec()

    def open_vault_health_dialog(self):
        if not self.tracker:
            return
        dlg = VaultHealthDialog(
            self, self.tracker.root_folder,
            on_open_rel=lambda rp: self._open_chapter_rel(rp),
            on_create_missing=lambda tgt: self._create_missing_wiki_page(tgt, confirm=True),
        )
        dlg.exec()

    def open_local_link_map_dialog(self):
        if not self.tracker or not self.current_rel_path:
            QMessageBox.information(self, "Local Link Map", "Open a document first to view its link map.")
            return
        theme = THEMES.get(self.current_theme_name, {})
        dlg = LocalLinkMapDialog(
            self, self.tracker.root_folder, self.current_rel_path, theme=theme,
            on_open_rel=lambda rp: self._open_chapter_rel(rp),
            on_create_missing=lambda tgt: self._create_missing_wiki_page(tgt, confirm=True),
        )
        dlg.exec()

    def read_aloud_current(self):
        if not hasattr(self, "editor"):
            return
        cur = self.editor.textCursor()
        text = cur.selectedText().replace("\u2029", "\n") if cur.hasSelection() else self.editor.toPlainText()[cur.position():]
        if not self._tts.backend:
            QMessageBox.information(
                self, "Read Aloud Unavailable",
                "Install a local Linux TTS tool (spd-say / speech-dispatcher or espeak-ng) to use Read Aloud.",
            )
            return
        if self._tts.speak(text):
            self.show_toast(f"Reading aloud ({self._tts.backend})")

    def stop_read_aloud(self):
        if hasattr(self, "_tts"):
            self._tts.stop()
            self.show_toast("Stopped reading")

    def encrypt_current_file(self):
        if not self.tracker or not self.current_rel_path:
            return
        pw1, ok1 = QInputDialog.getText(self, "Encrypt Current File", "New passphrase:", QLineEdit.Password)
        if not ok1 or not pw1:
            return
        pw2, ok2 = QInputDialog.getText(self, "Confirm Passphrase", "Re-enter passphrase:", QLineEdit.Password)
        if not ok2 or pw1 != pw2:
            QMessageBox.warning(self, "Passphrase Mismatch", "Passphrases did not match.")
            return
        self._session_passphrases[self.current_rel_path] = pw1
        self.save_current_chapter(show_toast_msg=True)
        # Offer to remove older plaintext snapshots so no unencrypted copy stays on disk
        safe_name = self.current_rel_path.replace("/", "__").replace(chr(92), "__")
        snap_dir = os.path.join(self.tracker.root_folder, ".snapshots", safe_name)
        if os.path.isdir(snap_dir):
            snaps = [fn for fn in os.listdir(snap_dir) if fn.lower().endswith(".md")]
            if snaps:
                ans = QMessageBox.question(
                    self, "Delete Plaintext Snapshots?",
                    f"Found {len(snaps)} older unencrypted snapshot(s) for '{os.path.basename(self.current_rel_path)}'.\n\nDelete them so no plaintext copy remains in .snapshots/?",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes,
                )
                if ans == QMessageBox.Yes:
                    shutil.rmtree(snap_dir, ignore_errors=True)
        self.show_toast(f"Encrypted {os.path.basename(self.current_rel_path)}")

    def remove_current_file_encryption(self):
        if not self.tracker or not self.current_rel_path:
            return
        if self.current_rel_path not in self._session_passphrases:
            QMessageBox.information(self, "Not Encrypted", "Current file is not locked/encrypted in this session.")
            return
        self._session_passphrases.pop(self.current_rel_path, None)
        self.save_current_chapter(show_toast_msg=True)
        self.show_toast(f"Removed encryption from {os.path.basename(self.current_rel_path)}")

    def lock_all_unlocked_files(self):
        if not self._session_passphrases:
            return
        self.save_current_chapter()
        if self.current_rel_path in self._session_passphrases:
            self._clear_active_editor()
        self._session_passphrases.clear()
        self.show_toast("Locked all encrypted files")

    def open_git_checkpoints_dialog(self):
        if not self.tracker:
            return
        def _after_restore(rel_p):
            if rel_p == self.current_rel_path:
                self._open_chapter_rel(rel_p)
            self.reload_tree()
        dlg = GitCheckpointsDialog(self, self.tracker.root_folder, current_rel=self.current_rel_path, on_changed=_after_restore)
        dlg.exec()

    def closeEvent(self, event):
        if hasattr(self, "_tts") and self._tts is not None:
            self._tts.stop()
        if hasattr(self, "_session_passphrases"):
            self._session_passphrases.clear()
        if self.spotify_bar is not None:
            self.spotify_bar.shutdown()
        self._save_window_state()
        self.hide()
        QApplication.processEvents()
        self.save_current_chapter()
        self.save_notes()
        self._save_last_session()
        self._capture_active_tab_state()
        self._persist_workspace_tabs()
        if self.tracker:
            self.tracker.flush_time()
            if self.backup_on_exit and self.backup_remote and shutil.which("rclone"):
                try:
                    subprocess.run([
                        "rclone", "copy", "--update", self.tracker.root_folder, self.backup_remote,
                        *RCLONE_FILTER_ARGS,
                    ], capture_output=True, timeout=15)
                except Exception:
                    pass
        if self._companion_win is not None:
            self._companion_win._closing_for_app_exit = True
            self._save_companion_geometry()
            self._companion_win.close()
        if self._sardinia_map_dlg is not None:
            self._sardinia_map_dlg.close()
        if self._update_worker is not None and self._update_worker.isRunning():
            self._update_worker.wait(500)
        event.accept()

if __name__ == "__main__":
    if "--smoke-test" in sys.argv[1:]:
        import checker as _checker
        import corkboard_view as _corkboard_view
        import dialogs as _dialogs
        import editor_helpers as _editor_helpers
        import exporter as _exporter
        import feature_pack as _feature_pack
        import modes as _modes
        import project_tree as _project_tree
        import updater as _updater
        if not IS_PUBLIC:
            import spotify_bar as _spotify_bar
        _app = QApplication(sys.argv[:1])
        print("Quire smoke test OK")
        sys.exit(0)
    install_crash_logger()
    app = QApplication(sys.argv)
    app.setDesktopFileName(PROFILE["desktop_id"])
    icon = _load_app_icon()
    if not icon.isNull():
        app.setWindowIcon(icon)
    win = QuireWindow(sys.argv[1] if len(sys.argv) > 1 else None)
    if not icon.isNull():
        win.setWindowIcon(icon)
    win.show_with_saved_state()
    sys.exit(app.exec())


ScriptoriumWindow = QuireWindow
