import csv
import datetime
import importlib.util
import json
import os
import re
import shutil
import sys
import time
from PySide6.QtCore import QEvent, QFile, QSize, QUrl, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QDesktopServices, QFont, QIcon, QKeySequence, QPainter, QPen, QPixmap, QShortcut, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFontComboBox,
    QFormLayout, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QInputDialog,
    QKeySequenceEdit, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu,
    QMessageBox, QProgressBar, QPushButton, QScrollArea, QSizePolicy, QSpinBox, QSplitter, QStackedWidget, QTableWidget, QTableWidgetItem,
    QTabBar, QTabWidget, QTextBrowser, QTextEdit, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget
)
from edition import IS_PUBLIC, PROFILE, atomic_write_json, atomic_write_text, get_config_file_path, load_json_file, migrate_legacy_config_file, read_text_file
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
from backup import (
    CloudBackupWorker, RcloneDryRunWorker, RcloneReconnectWorker,
    extract_rclone_remote_name, is_rclone_auth_error, resolve_project_backup_target,
)
from checker import SpellHighlighter, add_custom_word, check_word_capitalization, get_minor_autocorrect, get_suggestions, is_unknown_word, load_custom_words, load_project_lore_words, merge_custom_words, select_word_span_at
from formatting import DEFAULT_TEXT_STYLES, INLINE_MARKER_RE, STYLE_PRESETS, format_apa7_intext, format_apa7_reference, format_block, normalize_text_styles, parse_block, render_markdown_preview_html, strip_gm_blocks, strip_inline_markers
from antigrav_bridge import AntigravityReviewDialog
from bug_reporter import BugReportDialog, install_crash_logger
from corkboard_view import CorkboardWidget
from continuous_view import ContinuousViewWidget
from help_guide import HelpGuideMixin
from inline_images import MarkdownImageTextEdit
from panel_layout import PanelLayoutMixin
from workspace_tabs import WorkspaceTabsMixin
from updater import UpdateCheckWorker, UpdateDialog, WhatsChangedDialog, fetch_latest_release, is_newer_version, load_changelog_markdown
from studio_tools import (
    BacklinksTagsDialog, ContinuityLookupDialog, FindReplaceDialog, MarkerNavigatorDialog,
    ProjectSearchDialog, ProseCheckDialog, SnapshotDialog, SourceLibraryDialog, SpellCheckDialog,
    SubmissionsDialog, SyllableBreakdownDialog, create_chapter_snapshot,
    discover_sibling_vault_dirs, maybe_create_daily_auto_snapshot,
    render_character_card_html,
)
from timeline_view import TimelineDialog, TimelineWidget, migrate_timeline_chapter_path
from ttrpg_tools import (
    CampaignToolsDialog, TTRPG_TEMPLATES, extract_campaign_random_tables,
    extract_rollable_tables, load_campaign_tools, parse_statblock_to_combatant,
    roll_dice, roll_table_entry, save_campaign_tools,
)
from themes import THEMES, build_stylesheet


from dialogs import (
    APAHelperDialog, CommandPaletteDialog, CompanionPanelsWindow,
    DEFAULT_FORMAT_BAR_ITEMS, DEFAULT_SHORTCUTS, ExportDialog,
    FORMAT_BAR_ITEMS, FirstRunModesDialog, GoalsDialog, MINIMAL_FORMAT_BAR_ITEMS,
    PANEL_LAYOUT_PRESETS, PreferencesDialog, SHORTCUT_LABELS, ShortcutsDialog,
    TextStylesDialog,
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
from focus_tools import (
    FocusPresetsDialog, ParkingLotDialog, ParkingLotTriageDialog,
    QuickBreadcrumbDialog, ReEntryBannerWidget, ResolveLookupsDialog,
    SingleInstanceServer, SprintCompleteBanner, StartSprintDialog,
    append_parking_lot_item, extract_reentry_context, generate_essay_chunks,
    get_file_breadcrumb, get_local_cursor_pos, load_focus_presets,
    parse_unchecked_chunks, prune_local_cursor_state, save_file_breadcrumb,
    save_local_cursor_pos, scan_lookup_markers, send_to_running_instance,
)

CFG_PATH = get_config_file_path(PROFILE["cfg_filename"])

def load_cfg():
    migrate_legacy_config_file(CFG_PATH, PROFILE["legacy_cfg_filename"])
    return load_json_file(CFG_PATH) or {}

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

    def _sync_close_buttons(self):
        cur_idx = self.currentIndex()
        for i in range(self.count()):
            is_active = (i == cur_idx)
            for side in (QTabBar.RightSide, QTabBar.LeftSide):
                btn = self.tabButton(i, side)
                if btn is not None:
                    btn.setVisible(is_active)
                    if is_active:
                        btn.setMinimumSize(14, 14)
                        btn.setMaximumSize(18, 18)
                    else:
                        btn.setFixedSize(0, 0)

    def _on_active_tab_changed(self, _idx):
        self._sync_close_buttons()
        self.updateGeometry()
        self.update()

    def tabInserted(self, index):
        super().tabInserted(index)
        self._sync_close_buttons()
        QTimer.singleShot(0, self._sync_close_buttons)

    def tabRemoved(self, index):
        super().tabRemoved(index)
        self._sync_close_buttons()

    def tabLayoutChange(self):
        super().tabLayoutChange()
        self._sync_close_buttons()

    def showEvent(self, event):
        super().showEvent(event)
        self._sync_close_buttons()

    def tabSizeHint(self, index):
        sz = super().tabSizeHint(index)
        if self._in_size_hint or index < 0:
            return sz
        cnt = self.count()
        parent = self.parentWidget()
        bar_w = parent.width() if parent is not None and parent.width() > 0 else self.width()
        cur_idx = self.currentIndex()
        if cnt <= 1 or bar_w <= 0 or cur_idx < 0:
            return sz
        self._in_size_hint = True
        try:
            nat_widths = [super().tabSizeHint(i).width() for i in range(cnt)]
        finally:
            self._in_size_hint = False
        if sum(nat_widths) <= bar_w - 4:
            return sz
        min_inactive = 56
        max_active = max(84, bar_w - min_inactive * (cnt - 1) - 8)
        cur_w = min(nat_widths[cur_idx], max_active)
        if index == cur_idx:
            return QSize(cur_w, sz.height())
        avail = max(52, (bar_w - cur_w - 8) // max(1, cnt - 1))
        return QSize(min(sz.width(), avail), sz.height())


class _HorizontalScrollArea(QScrollArea):
    """QScrollArea that translates vertical wheel scrolling into horizontal scrolling and grows only when needed."""

    def __init__(self, base_height=34, bar_extra=6, parent=None):
        super().__init__(parent)
        self._base_height = int(base_height)
        self._bar_extra = int(bar_extra)
        self.setFrameShape(QFrame.NoFrame)
        self.setWidgetResizable(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.horizontalScrollBar().rangeChanged.connect(self._sync_bar_height)
        self._sync_bar_height()

    def _sync_bar_height(self, _min=0, _max=0):
        need_bar = self.horizontalScrollBar().maximum() > 0
        target = self._base_height + (self._bar_extra if need_bar else 0)
        if self.height() != target or self.minimumHeight() != target:
            self.setFixedHeight(target)

    def wheelEvent(self, event):
        ad = event.angleDelta()
        delta = ad.x() if ad.x() != 0 else ad.y()
        sb = self.horizontalScrollBar()
        if delta != 0 and sb.maximum() > 0:
            step = int(round(-delta / 3))
            if step == 0:
                step = -20 if delta > 0 else 20
            sb.setValue(sb.value() + step)
            event.accept()
            return
        super().wheelEvent(event)


class QuireWindow(QMainWindow, ProjectTreeMixin, EditorActionsMixin, WorkspaceTabsMixin, PanelLayoutMixin, HelpGuideMixin):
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
        try:
            self.streak_grace_days = max(0, min(2, int(cfg.get("streak_grace_days", 0) or 0)))
        except (TypeError, ValueError):
            self.streak_grace_days = 0
        self.calm_focus_bar = bool(cfg.get("calm_focus_bar", False))
        self.delayed_spellcheck = bool(cfg.get("delayed_spellcheck", False))
        self.prompt_breadcrumb_on_close = bool(cfg.get("prompt_breadcrumb_on_close", False))
        self.focus_presets, self.active_focus_preset = load_focus_presets(cfg)
        self._pre_focus_state = None
        self._sprint_chime_enabled = bool(cfg.get("sprint_chime_enabled", False))
        self._last_sprint_mins = max(1, int(cfg.get("last_sprint_mins", 25) or 25))
        self._micro_start_target_words = 0
        self._micro_start_mode = ""
        self._sprint_start_doc_words = 0
        self._sprint_pending_finish = False
        self._sprint_finish_words = 0
        self._sprint_finish_mins = 0
        self._sprint_bonus_words = 0
        self._sprint_parked_count = 0
        self._sprint_banner_active = False
        self._last_spell_block_num = -1
        self._ipc_server = None
        self.backup_remote = cfg.get("backup_remote", "")
        self.backup_on_exit = bool(cfg.get("backup_on_exit", False))
        self.backup_per_project_subfolder = bool(cfg.get("backup_per_project_subfolder", True))
        raw_pbr = cfg.get("project_backup_remotes", {})
        self.project_backup_remotes = dict(raw_pbr) if isinstance(raw_pbr, dict) else {}
        self._reconnect_worker = None
        self._dry_run_worker = None
        self._current_file_mtime = None
        self._recent_opened_rels = []
        self.seen_mode_tips = set(cfg.get("seen_mode_tips", []) if isinstance(cfg.get("seen_mode_tips"), list) else [])

        self.tracker = None
        self.current_rel_path = None
        self.current_full_path = None
        self.spellcheck_enabled = True
        self._full_stats_lines = []
        self._loading = False
        self.is_dirty = False
        self.last_saved_str = ""
        self.focus_mode = False
        self._player_view_mode = False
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
        self._wiki_scroll_memory = {}
        self._wiki_file_cache = {}
        self._read_mode_saved_notes_visible = None
        self._read_mode_saved_splitter_sizes = None
        self.show_spotify_bar = bool(cfg.get("show_spotify_bar", True))
        self.spotify_bar = None
        self._last_edit_pos = None
        self.typewriter_mode = bool(cfg.get("typewriter_mode", False))
        self.dim_paragraphs = bool(cfg.get("dim_paragraphs", False))
        self.show_inline_images = bool(cfg.get("show_inline_images", True))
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
        self._continuous_mode = False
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
        # Passphrases are kept per project: the same relative path in two projects
        # must never share one. _session_passphrases is the open project's dict.
        self._passphrases_by_root = {}
        self._session_passphrases = {}
        self._loaded_text = None
        self._current_file_mtime = None
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(lambda: self.toast_lbl.setVisible(False) if hasattr(self, "toast_lbl") else None)
        self.backup_worker = None
        self._closing = False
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

        self._delayed_spell_timer = QTimer(self)
        self._delayed_spell_timer.setSingleShot(True)
        self._delayed_spell_timer.setInterval(2500)
        self._delayed_spell_timer.timeout.connect(self._flush_delayed_spell_block)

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
        core_added = False
        extra_sep_added = False
        for m_id in MODE_ORDER:
            if m_id not in CORE_MODES and core_added and not extra_sep_added:
                mode_sub.addSeparator()
                extra_sep_added = True
            if m_id in CORE_MODES:
                core_added = True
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
        self.act_split_chapter = manage_sub.addAction("Split Chapter at Cursor...", self.split_current_chapter_at_cursor)
        self.act_merge_chapter = manage_sub.addAction("Merge with Next Chapter...", self.merge_current_chapter_with_next)
        self.act_delete_item = manage_sub.addAction("Delete Current Chapter...", self.delete_current_item)

        import_sub = self.file_menu.addMenu("Import && Convert")
        self.act_import_files = import_sub.addAction("Import External Files to .md...", self.import_external_files)
        self.act_import_odt = import_sub.addAction("Convert Folder Files to .md (.docx, .odt, .rtf...)...", self.import_existing_odts)
        self.act_extract_pdf = import_sub.addAction("Extract Text from PDF...", self.extract_pdf_dialog)

        self.act_save_now = self.file_menu.addAction("Save Current Chapter Now", lambda: self.save_current_chapter(show_toast_msg=True), QKeySequence(sc["save_now"]))
        self.file_menu.addSeparator()

        history_sub = self.file_menu.addMenu("History && Recovery")
        self.act_snapshots = history_sub.addAction("Chapter Snapshots...", self.open_snapshots_dialog)
        self.act_trash = history_sub.addAction("Trash / Restore Deleted...", self.open_trash_dialog)
        self.act_git_checkpoints = history_sub.addAction("Git Checkpoints...", self.open_git_checkpoints_dialog)

        export_sub = self.file_menu.addMenu("Export && Print")
        self.act_export = export_sub.addAction("Export...", lambda: self.open_export_dialog(), QKeySequence(sc["export"]))
        self.act_print_preview = export_sub.addAction("Print Preview...", self.open_print_preview)
        self.act_print = export_sub.addAction("Print...", self.open_print_dialog)

        backup_sub = self.file_menu.addMenu("Backup")
        self.act_bkp = backup_sub.addAction(f"Backup to Cloud Now\t{sc['backup_now']}", lambda: self.run_cloud_backup(False))
        self.act_bkp_dry_run = backup_sub.addAction("Preview Cloud Backup (Dry Run)...", lambda: self.preview_cloud_backup_dry_run())
        backup_sub.addAction("Export Project Backup (.zip)...", self.export_project_backup_zip)

        self.file_menu.addAction("Open Project Folder in File Manager", self.open_project_in_file_manager)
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
        insert_sub = write_menu.addMenu("Insert")
        self.act_insert_wikilink = insert_sub.addAction("[[Wiki-Link]]...", self.open_wiki_link_inserter, QKeySequence("Ctrl+K"))
        self.act_insert_lookup = insert_sub.addAction("[[LOOKUP: ...]] Marker", self.insert_lookup_marker, QKeySequence(sc["insert_lookup"]))
        self.act_insert_table = insert_sub.addAction("Markdown Table...", self.open_table_builder)
        self.act_insert_image = insert_sub.addAction("Image File...", self.insert_local_image)
        self.act_insert_footnote = insert_sub.addAction("Footnote ([^1])", self.insert_footnote)
        insert_sub.addAction("Scene Break (---)", self.insert_scene_break)
        self.act_undo_menu = write_menu.addAction("Undo", lambda: self.editor.undo() if hasattr(self, "editor") else None, QKeySequence.Undo)
        self.act_redo_menu = write_menu.addAction("Redo", lambda: self.editor.redo() if hasattr(self, "editor") else None, QKeySequence.Redo)
        write_menu.addSeparator()

        links_sub = write_menu.addMenu("Links && Research")
        self.act_lookup = links_sub.addAction("Continuity && Research Lookup...", self.open_continuity_lookup, QKeySequence(sc["lookup"]))
        self.act_resolve_lookups = links_sub.addAction("Resolve [[LOOKUP:]] Markers...", self.open_resolve_lookups_dialog)
        self.act_parking_lot = links_sub.addAction("Parking Lot (Quick Capture)...", self.open_parking_lot_capture, QKeySequence("Ctrl+Shift+Space"))
        self.act_parking_triage = links_sub.addAction("Triage Parking Lot...", self.open_parking_lot_triage)
        self.act_set_breadcrumb = links_sub.addAction("Set Next-Step Breadcrumb...", self.prompt_next_step_breadcrumb)
        self.act_backlinks = links_sub.addAction("Backlinks && #Tags...", self.open_backlinks_tags_dialog)
        self.act_link_map = links_sub.addAction("Local Link Map...", self.open_local_link_map_dialog)
        self.act_vault_health = links_sub.addAction("Vault Health (Broken Links && Orphans)...", self.open_vault_health_dialog)
        links_sub.addSeparator()
        self.act_markers = links_sub.addAction("Draft Markers && Comments...", self.open_marker_navigator, QKeySequence(sc["markers"]))

        self.act_timeline = write_menu.addAction("Story Timeline...", self.open_story_timeline, QKeySequence(sc["story_timeline"]))
        if _HAS_SARDINIA_MAP:
            self.act_sardinia_map = write_menu.addAction("Sardinia 1347 Story Map...", self.open_sardinia_map, QKeySequence("Ctrl+Shift+Y"))

        self.academic_menu = write_menu.addMenu(PROFILE["academic_menu"])
        self.act_sources = self.academic_menu.addAction("Lecture Notes && Source Library...", self.open_source_library, QKeySequence(sc["source_library"]))
        self.academic_menu.addAction("Citation && Reference Helper (APA / MLA / Chicago / IEEE)...", self.open_apa_helper)
        self.academic_menu.addAction("Generate Essay Micro-Chunks", self.generate_uni_essay_chunks)

        self.campaign_menu = write_menu.addMenu("Campaign (GM)")
        self.campaign_menu.addAction("GM Toolkit (Dice, Combat, Party, Clocks)...", self.open_campaign_tools, QKeySequence("Ctrl+Shift+G"))
        tpl_sub = self.campaign_menu.addMenu("Insert Template")
        for tpl_name in TTRPG_TEMPLATES:
            tpl_sub.addAction(tpl_name, lambda checked=False, tn=tpl_name: self.insert_ttrpg_template(tn))
        self.campaign_menu.addAction("Roll Random Table (Current Doc)...", self.roll_doc_random_table)
        self.campaign_menu.addAction("Insert [[GM: ...]] Secret Block", self.insert_gm_secret_block)
        self.campaign_menu.addSeparator()
        self.campaign_menu.addAction("Copy as Player Handout", self.copy_as_player_handout)
        self.campaign_menu.addAction("Send Statblock to Combat Tracker", self.send_statblock_to_combat)
        self.mode_tools_menu = write_menu.addMenu("Mode Tools")
        write_menu.addSeparator()

        proof_sub = write_menu.addMenu("Proofread && Review")
        self.act_spell_walk = proof_sub.addAction("Spellcheck Walkthrough...", self.open_spellcheck_walkthrough, QKeySequence(sc["spellcheck_walkthrough"]))
        self.act_grammar = proof_sub.addAction("Check Prose, Tense && Craft...", self.run_grammar_check, QKeySequence(sc["grammar_check"]))
        self.act_antigravity = proof_sub.addAction("AI Deep Review...", self.open_antigravity_review, QKeySequence(sc["antigravity_review"]))

        tts_sub = write_menu.addMenu("Read Aloud (TTS)")
        self.act_tts_speak = tts_sub.addAction("Read Selection / From Cursor", self.read_aloud_current)
        self.act_tts_stop = tts_sub.addAction("Stop Reading", self.stop_read_aloud)
        lock_sub = write_menu.addMenu("Privacy && File Lock")
        self.act_encrypt_file = lock_sub.addAction("Encrypt / Lock Current File...", self.encrypt_current_file)
        self.act_decrypt_file = lock_sub.addAction("Remove Encryption from Current File...", self.remove_current_file_encryption)
        self.act_lock_session = lock_sub.addAction("Lock All Unlocked Files Now", self.lock_all_unlocked_files)
        self.act_copy_html = write_menu.addAction("Copy as Clean HTML", self.copy_as_clean_html)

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

        # 4. View (streamlined — display, theme, focus presets and layout presets live in Preferences & Command Palette)
        view_menu = menubar.addMenu("&View")
        self.read_mode_act = QAction("Reading / Preview Mode", self, checkable=True, checked=False)
        self.read_mode_act.setShortcut(QKeySequence("Ctrl+Shift+V"))
        self.read_mode_act.triggered.connect(self.toggle_read_mode)
        view_menu.addAction(self.read_mode_act)
        self.corkboard_act = QAction("Corkboard / Synopsis Cards", self, checkable=True, checked=False)
        self.corkboard_act.triggered.connect(self.toggle_corkboard_mode)
        view_menu.addAction(self.corkboard_act)
        self.continuous_act = QAction("Continuous View (Scrivenings)", self, checkable=True, checked=False)
        self.continuous_act.triggered.connect(self.toggle_continuous_mode)
        view_menu.addAction(self.continuous_act)
        view_menu.addSeparator()
        self.focus_act = QAction("Focus Mode", self, checkable=True, checked=False)
        self.focus_act.setShortcut(QKeySequence(sc["focus_mode"]))
        self.focus_act.triggered.connect(self.toggle_focus_mode)
        view_menu.addAction(self.focus_act)
        self.fullscreen_act = QAction("Fullscreen Window", self, checkable=True, checked=False)
        self.fullscreen_act.setShortcut(QKeySequence(sc["fullscreen"]))
        self.fullscreen_act.triggered.connect(self.toggle_fullscreen)
        view_menu.addAction(self.fullscreen_act)
        view_menu.addSeparator()
        self.toggle_left_act = QAction("Toggle Chapters Sidebar", self, checkable=True, checked=self._show_left_pane)
        self.toggle_left_act.setShortcut(QKeySequence(sc["toggle_left"]))
        self.toggle_left_act.triggered.connect(self.toggle_left_pane)
        view_menu.addAction(self.toggle_left_act)
        self.toggle_notes_act = QAction("Toggle Notes Pane", self, checkable=True, checked=self._show_notes_pane)
        self.toggle_notes_act.setShortcut(QKeySequence(sc["toggle_notes"]))
        self.toggle_notes_act.triggered.connect(self.toggle_notes_pane)
        view_menu.addAction(self.toggle_notes_act)
        self.split_view_act = QAction("Side-by-Side Reference View", self, checkable=True, checked=False)
        self.split_view_act.setShortcut(QKeySequence(sc["split_view"]))
        self.split_view_act.triggered.connect(self.toggle_split_view)
        view_menu.addAction(self.split_view_act)
        if not IS_PUBLIC:
            self.act_spotify_bar = QAction("Spotify Mini-Player (Bottom Bar)", self, checkable=True, checked=self.show_spotify_bar)
            self.act_spotify_bar.triggered.connect(self.toggle_spotify_bar)
            view_menu.addAction(self.act_spotify_bar)
        view_menu.addAction("Restore All Notes Tabs", self._restore_all_tabs)
        view_menu.addSeparator()
        view_menu.addAction("Zoom In", lambda: self.zoom_editor(1), QKeySequence("Ctrl+="))
        view_menu.addAction("Zoom Out", lambda: self.zoom_editor(-1), QKeySequence("Ctrl+-"))
        view_menu.addAction("Reset Zoom", self.reset_editor_zoom, QKeySequence("Ctrl+0"))
        view_menu.addSeparator()
        self.act_refresh = view_menu.addAction("Full App Refresh", self.refresh_app, QKeySequence(sc["refresh_app"]))
        self.act_refresh.setShortcutContext(Qt.ApplicationShortcut)

        # 5. Help
        help_menu = menubar.addMenu("&Help")
        self.act_help = help_menu.addAction("User Guide && Keyboard Shortcuts...", self.show_help_window, QKeySequence(sc["help"]))
        self.act_whats_changed = help_menu.addAction("What's Changed...", self.show_whats_changed_dialog)
        self.act_report_bug = help_menu.addAction("Report a Bug / Log Issue...", self.open_bug_report_dialog)
        help_menu.addSeparator()
        self.act_check_updates = help_menu.addAction("Check for Updates...", self.check_for_updates_manual)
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
            "insert_lookup": self.act_insert_lookup,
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
        self.tree_filter_edit.returnPressed.connect(self._open_first_visible_tree_item)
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

        self.sprint_complete_banner = SprintCompleteBanner(self)
        self.sprint_complete_banner.triage_clicked.connect(self.open_parking_lot_triage)
        self.sprint_complete_banner.keep_going_clicked.connect(self._keep_going_after_micro_start)
        self.sprint_complete_banner.dismiss_clicked.connect(self._dismiss_sprint_banner)
        center_layout.addWidget(self.sprint_complete_banner)

        self.reentry_banner = ReEntryBannerWidget(self)
        self.reentry_banner.jump_clicked.connect(self._jump_to_reentry_cursor)
        self.reentry_banner.edit_clicked.connect(self.prompt_next_step_breadcrumb)
        self.reentry_banner.hemingway_clicked.connect(self._stop_mid_sentence_breadcrumb)
        self.reentry_banner.dismiss_clicked.connect(lambda: self.reentry_banner.setVisible(False))
        center_layout.addWidget(self.reentry_banner)

        # Compact view & panel switcher bar above the editor (all reachable at 1000px & 1366px)
        self.view_bar = QFrame()
        self.view_bar.setObjectName("ViewSwitcherBar")
        self.view_bar.setFixedHeight(30)
        vb_lay = QHBoxLayout(self.view_bar)
        vb_lay.setContentsMargins(4, 2, 4, 2)
        vb_lay.setSpacing(3)
        self.read_mode_btn = QPushButton("Read")
        self.read_mode_btn.setCheckable(True)
        self.read_mode_btn.setToolTip("Toggle Reading / Preview Mode (Ctrl+Shift+V)")
        self.read_mode_btn.setFocusPolicy(Qt.NoFocus)
        self.read_mode_btn.toggled.connect(self.toggle_read_mode)
        self.corkboard_btn = QPushButton("Corkboard")
        self.corkboard_btn.setCheckable(True)
        self.corkboard_btn.setToolTip("Toggle Corkboard / Synopsis Cards view")
        self.corkboard_btn.setFocusPolicy(Qt.NoFocus)
        self.corkboard_btn.toggled.connect(self.toggle_corkboard_mode)
        self.continuous_btn = QPushButton("Continuous")
        self.continuous_btn.setCheckable(True)
        self.continuous_btn.setToolTip("Toggle editable Continuous Multi-File View (Scrivenings)")
        self.continuous_btn.setFocusPolicy(Qt.NoFocus)
        self.continuous_btn.toggled.connect(self.toggle_continuous_mode)
        self.split_btn = QPushButton("Split")
        self.split_btn.setCheckable(True)
        self.split_btn.setToolTip("Toggle side-by-side reference view (Ctrl+\\)")
        self.split_btn.setFocusPolicy(Qt.NoFocus)
        self.split_btn.clicked.connect(lambda: self.split_view_act.trigger())
        self.left_pane_btn = QPushButton("Chapters")
        self.left_pane_btn.setCheckable(True)
        self.left_pane_btn.setChecked(self._show_left_pane)
        self.left_pane_btn.setToolTip("Show / Hide left sidebar (Ctrl+Shift+S)")
        self.left_pane_btn.setFocusPolicy(Qt.NoFocus)
        self.left_pane_btn.toggled.connect(self.toggle_left_pane)
        self.notes_pane_btn = QPushButton("Notes")
        self.notes_pane_btn.setCheckable(True)
        self.notes_pane_btn.setChecked(self._show_notes_pane)
        self.notes_pane_btn.setToolTip("Show / Hide Worldbuilding & Notes pane (Ctrl+Shift+N)")
        self.notes_pane_btn.setFocusPolicy(Qt.NoFocus)
        self.notes_pane_btn.toggled.connect(self.toggle_notes_pane)
        self.timeline_pane_btn = QPushButton("Timeline")
        self.timeline_pane_btn.setCheckable(True)
        self.timeline_pane_btn.setChecked(self._show_timeline_dock)
        self.timeline_pane_btn.setToolTip("Show / Hide Story Timeline (Ctrl+Shift+T)")
        self.timeline_pane_btn.setFocusPolicy(Qt.NoFocus)
        self.timeline_pane_btn.toggled.connect(self._on_timeline_btn_toggled)
        vb_lay.addWidget(self.read_mode_btn)
        vb_lay.addWidget(self.corkboard_btn)
        vb_lay.addWidget(self.continuous_btn)
        vb_lay.addWidget(self.split_btn)
        vb_lay.addStretch(1)
        vb_lay.addWidget(self.left_pane_btn)
        vb_lay.addWidget(self.notes_pane_btn)
        vb_lay.addWidget(self.timeline_pane_btn)
        center_layout.addWidget(self.view_bar)

        self.format_bar = _HorizontalScrollArea(base_height=34, bar_extra=6)
        self.format_bar.setObjectName("FormatBarScroll")
        fmt_inner = QWidget()
        fmt_inner.setObjectName("FormatBarInner")
        fmt_lay = QHBoxLayout(fmt_inner)
        fmt_lay.setContentsMargins(4, 3, 4, 3)
        fmt_lay.setSpacing(2)
        self.undo_btn = QPushButton("↶")
        self.undo_btn.setFixedSize(26, 24)
        self.undo_btn.setFocusPolicy(Qt.NoFocus)
        self.undo_btn.setToolTip("Undo (Ctrl+Z)")
        self.undo_btn.setStyleSheet("padding: 0px;")
        self.undo_btn.clicked.connect(lambda: self.editor.undo() if hasattr(self, "editor") else None)
        self.redo_btn = QPushButton("↷")
        self.redo_btn.setFixedSize(26, 24)
        self.redo_btn.setFocusPolicy(Qt.NoFocus)
        self.redo_btn.setToolTip("Redo (Ctrl+Shift+Z)")
        self.redo_btn.setStyleSheet("padding: 0px;")
        self.redo_btn.clicked.connect(lambda: self.editor.redo() if hasattr(self, "editor") else None)
        fmt_lay.addWidget(self.undo_btn)
        fmt_lay.addWidget(self.redo_btn)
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
            ib.setFixedSize(26, 26)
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
        self.styles_cfg_btn = QPushButton("Aa Styles")
        self.styles_cfg_btn.setToolTip("Customize Title, Subtitle and Main Text fonts and sizes")
        self.styles_cfg_btn.setFocusPolicy(Qt.NoFocus)
        self.styles_cfg_btn.clicked.connect(self.configure_typography)
        fmt_lay.addWidget(self.styles_cfg_btn)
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
        self._doc_find_matches = []
        self._doc_find_idx = -1
        self._find_extra_selections = []
        self.find_bar = QWidget()
        self.find_bar.setVisible(False)
        fb_lay = QHBoxLayout(self.find_bar)
        fb_lay.setContentsMargins(6, 3, 6, 3)
        fb_lay.setSpacing(4)
        fb_lay.addWidget(QLabel("Find:"))
        self.doc_find_edit = QLineEdit()
        self.doc_find_edit.setPlaceholderText("Find in current document...")
        self.doc_find_edit.textChanged.connect(self._on_doc_find_text_changed)
        self.doc_find_edit.installEventFilter(self)
        fb_lay.addWidget(self.doc_find_edit, 2)
        self.doc_find_cnt = QLabel("0/0")
        fb_lay.addWidget(self.doc_find_cnt)
        self.prev_find_btn = QPushButton("↑")
        self.prev_find_btn.setFixedWidth(28)
        self.prev_find_btn.setFocusPolicy(Qt.NoFocus)
        self.prev_find_btn.setToolTip("Previous match (Shift+Enter / Up / Shift+F3)")
        self.prev_find_btn.setStyleSheet("padding: 0px;")
        self.prev_find_btn.clicked.connect(lambda: self.find_in_doc(forward=False))
        self.next_find_btn = QPushButton("↓")
        self.next_find_btn.setFixedWidth(28)
        self.next_find_btn.setFocusPolicy(Qt.NoFocus)
        self.next_find_btn.setToolTip("Next match (Enter / Down / F3)")
        self.next_find_btn.setStyleSheet("padding: 0px;")
        self.next_find_btn.clicked.connect(lambda: self.find_in_doc(forward=True))
        fb_lay.addWidget(self.prev_find_btn)
        fb_lay.addWidget(self.next_find_btn)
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
        self.editor = MarkdownImageTextEdit()
        self.editor.set_inline_images_enabled(self.show_inline_images)
        self.editor.set_image_paste_handlers(
            paste_image_cb=self._insert_image_from_qimage,
            paste_file_cb=self._insert_image_from_path,
        )
        self.editor.inline_margins_needed.connect(self._on_inline_image_margins_needed)
        self.editor.setFont(QFont(self.editor_font_family, self.editor_font_size))
        self.editor.setMaximumWidth(self.editor_max_width)
        self.editor.setMinimumWidth(min(220, self.editor_max_width))
        self.editor.setPlaceholderText("Start writing here...")
        self.editor.textChanged.connect(self.on_editor_changed)
        self.editor.cursorPositionChanged.connect(self._sync_format_bar)
        self.editor.cursorPositionChanged.connect(self._apply_typewriter_scroll)
        self.editor.cursorPositionChanged.connect(self._apply_paragraph_dimming)
        self.editor.cursorPositionChanged.connect(self._on_delayed_spell_cursor_changed)
        self.editor.selectionChanged.connect(self._update_selection_word_count)
        self.editor.installEventFilter(self)
        self.editor.viewport().installEventFilter(self)
        self.highlighter = SpellHighlighter(
            self.editor.document(),
            text_styles=self.text_styles,
            muted_color=THEMES[self.current_theme]["muted"],
            bg_color=THEMES[self.current_theme]["bg_main"],
        )
        self.highlighter.delayed_mode = self.delayed_spellcheck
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
        self.wiki_breadcrumb_lbl.setTextFormat(Qt.RichText)
        self.wiki_breadcrumb_lbl.setOpenExternalLinks(False)
        self.wiki_breadcrumb_lbl.linkActivated.connect(self._on_wiki_breadcrumb_clicked)
        self.wiki_breadcrumb_lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.wiki_outline_btn = QPushButton("Outline ▾")
        self.wiki_outline_btn.setFocusPolicy(Qt.NoFocus)
        self.wiki_outline_btn.setToolTip("Jump to headings inside this wiki page")
        self.wiki_outline_btn.clicked.connect(self._show_wiki_outline_menu)
        self.wiki_search_btn = QPushButton("Search Vault")
        self.wiki_search_btn.clicked.connect(self.open_project_search)
        self.gm_player_view_btn = QPushButton("Player View")
        self.gm_player_view_btn.setCheckable(True)
        self.gm_player_view_btn.setToolTip("Hide [[GM: ...]] / [[SECRET: ...]] blocks while viewing or screen-sharing")
        self.gm_player_view_btn.setVisible(False)
        self.gm_player_view_btn.toggled.connect(self.toggle_player_view)
        self.gm_copy_handout_btn = QPushButton("Copy Handout")
        self.gm_copy_handout_btn.setToolTip("Copy note (or selection) to clipboard with [[GM: ...]] secrets stripped")
        self.gm_copy_handout_btn.setVisible(False)
        self.gm_copy_handout_btn.clicked.connect(self.copy_as_player_handout)
        self.wiki_edit_btn = QPushButton("Edit Page")
        self.wiki_edit_btn.clicked.connect(lambda: self.toggle_read_mode(False))
        self._wiki_back_sc = QShortcut(QKeySequence("Alt+Left"), self)
        self._wiki_back_sc.activated.connect(lambda: self._wiki_go_back() if (self.app_mode in ("wiki", "campaign") and self._read_mode) else None)
        self._wiki_fwd_sc = QShortcut(QKeySequence("Alt+Right"), self)
        self._wiki_fwd_sc.activated.connect(lambda: self._wiki_go_forward() if (self.app_mode in ("wiki", "campaign") and self._read_mode) else None)
        wnb_lay.addWidget(self.wiki_back_btn)
        wnb_lay.addWidget(self.wiki_fwd_btn)
        wnb_lay.addWidget(self.wiki_home_btn)
        wnb_lay.addWidget(self.wiki_breadcrumb_lbl, 1)
        wnb_lay.addWidget(self.gm_player_view_btn)
        wnb_lay.addWidget(self.gm_copy_handout_btn)
        wnb_lay.addWidget(self.wiki_outline_btn)
        wnb_lay.addWidget(self.wiki_search_btn)
        wnb_lay.addWidget(self.wiki_edit_btn)
        pp_lay.addWidget(self.wiki_nav_bar)
        self.preview_browser = QTextBrowser()
        self.preview_browser.setOpenLinks(False)
        self.preview_browser.setOpenExternalLinks(False)
        self.preview_browser.setMinimumWidth(min(220, self.editor_max_width))
        self.preview_browser.setMaximumWidth(self.editor_max_width)
        self.preview_browser.anchorClicked.connect(self._on_preview_anchor_clicked)
        self.preview_browser.highlighted.connect(self._on_preview_link_hovered)
        self.preview_browser.installEventFilter(self)
        self.preview_browser.viewport().installEventFilter(self)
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
            on_order_changed=self.reload_tree,
            on_create_first=self.create_new_chapter,
        )
        self.continuous_widget = ContinuousViewWidget(
            self,
            on_open_solo=self._open_solo_from_continuous,
            on_close=lambda: self.toggle_continuous_mode(False),
            on_section_focused=self._on_continuous_section_focused,
            on_section_saved=self._on_continuous_section_saved,
            on_create_first=self.create_new_chapter,
            on_external_conflict=self._on_continuous_external_conflict,
        )
        # Non-intrusive external file-change conflict banner
        self.ext_change_bar = QFrame()
        self.ext_change_bar.setVisible(False)
        ecb_lay = QHBoxLayout(self.ext_change_bar)
        ecb_lay.setContentsMargins(8, 4, 8, 4)
        ecb_lay.setSpacing(6)
        ecb_lbl = QLabel("<b>Changed on disk</b> — This file was modified outside Quire.")
        ecb_lay.addWidget(ecb_lbl, 1)
        ecb_reload = QPushButton("Reload from Disk")
        ecb_reload.clicked.connect(self._reload_external_file_change)
        ecb_keep = QPushButton("Keep My Edits")
        ecb_keep.clicked.connect(self._keep_local_over_external_change)
        ecb_close = QPushButton("×")
        ecb_close.setFixedWidth(24)
        ecb_close.setStyleSheet("padding: 0px;")
        ecb_close.clicked.connect(lambda: self.ext_change_bar.setVisible(False))
        ecb_lay.addWidget(ecb_reload)
        ecb_lay.addWidget(ecb_keep)
        ecb_lay.addWidget(ecb_close)
        center_layout.addWidget(self.ext_change_bar)
        self.center_stack = QStackedWidget()
        self.center_stack.setMinimumWidth(0)
        self.center_stack.addWidget(self.editor_splitter)
        self.center_stack.addWidget(self.corkboard_widget)
        self.center_stack.addWidget(self.continuous_widget)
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
        self.stats_label.setCursor(Qt.PointingHandCursor)
        self.stats_label.installEventFilter(self)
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
        self.bottom_bar_scroll.setWidget(bar_inner)
        main_layout.addWidget(self.bottom_bar_scroll)

    def apply_theme(self, theme_name, save_pref=True):
        if theme_name not in THEMES:
            return
        self.current_theme = theme_name
        for tn, tact in getattr(self, "_theme_actions", {}).items():
            tact.blockSignals(True)
            tact.setChecked(tn == theme_name)
            tact.blockSignals(False)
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
        if hasattr(self, "reentry_banner"):
            self.reentry_banner.apply_theme(t)
        if hasattr(self, "sprint_complete_banner"):
            self.sprint_complete_banner.apply_theme(t)
        if hasattr(self, "view_bar"):
            self.view_bar.setStyleSheet(
                f"QFrame#ViewSwitcherBar {{ background-color: {t['bg_panel']}; border: 1px solid {t['border']}; border-radius: 4px; }} "
                f"QFrame#ViewSwitcherBar QPushButton {{ background: transparent; color: {t['muted']}; border: 1px solid transparent; padding: 2px 7px; border-radius: 3px; font-size: 11px; font-weight: bold; }} "
                f"QFrame#ViewSwitcherBar QPushButton:hover {{ background: {t['btn_hover']}; color: {t['text']}; }} "
                f"QFrame#ViewSwitcherBar QPushButton:checked {{ background: {t['btn_hover']}; color: {t['accent']}; border: 1px solid {t['accent']}; }}"
            )
        self.format_bar.setStyleSheet(
            f"QScrollArea#FormatBarScroll {{ background-color: {t['bg_panel']}; border: 1px solid {t['border']}; border-radius: 4px; }} "
            f"QScrollArea#FormatBarScroll > QWidget > QWidget {{ background: transparent; border: none; }} "
            f"QWidget#FormatBarInner {{ background: transparent; border: none; }} "
            f"QWidget#FormatBarInner QPushButton {{ padding: 2px 6px; }} "
            f"QScrollArea#FormatBarScroll QScrollBar:horizontal {{ background: transparent; height: 5px; margin: 0px 4px 1px 4px; border: none; }} "
            f"QScrollArea#FormatBarScroll QScrollBar::handle:horizontal {{ background: {t['border']}; min-width: 28px; border-radius: 2px; }} "
            f"QScrollArea#FormatBarScroll QScrollBar::handle:horizontal:hover {{ background: {t['accent']}; }} "
            f"QScrollArea#FormatBarScroll QScrollBar::add-line:horizontal, QScrollArea#FormatBarScroll QScrollBar::sub-line:horizontal {{ width: 0px; background: none; border: none; }} "
            f"QScrollArea#FormatBarScroll QScrollBar::add-page:horizontal, QScrollArea#FormatBarScroll QScrollBar::sub-page:horizontal {{ background: transparent; }}"
        )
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
        self.styles_cfg_btn.setStyleSheet(f"QPushButton {{ background: transparent; color: {t['muted']}; padding: 2px 7px; border-radius: 4px; font-weight: normal; font-size: 11px; }} QPushButton:hover {{ background: {t['btn_hover']}; color: {t['text']}; }}")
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
        if getattr(self, "_continuous_mode", False) and hasattr(self, "continuous_widget"):
            self.continuous_widget.apply_theme(t)
        if hasattr(self, "editor") and hasattr(self.editor, "set_inline_image_theme"):
            self.editor.set_inline_image_theme(t["border"], t["bg_panel"], t["muted"])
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
            self.save_dot_lbl.setToolTip("Unsaved changes")
            self.save_dot_lbl.setStyleSheet(f"color: {t['accent']}; font-size: 11px; font-weight: bold; padding: 0 4px;")
        else:
            ok_col = t["stages"].get("Done", "#a6e3a1")
            self.save_dot_lbl.setText("● Saved")
            self.save_dot_lbl.setToolTip(f"Saved at {self.last_saved_str}" if self.last_saved_str else "All changes saved")
            self.save_dot_lbl.setStyleSheet(f"color: {ok_col}; font-size: 11px; padding: 0 4px;")

    def _sync_welcome_state(self):
        has_proj = self.tracker is not None
        if hasattr(self, "welcome_box"):
            self.welcome_box.setVisible(not has_proj)
            self.chapter_banner.setVisible(has_proj)
            if hasattr(self, "stage_pill_btn"):
                self.stage_pill_btn.setVisible(has_proj and bool(self.current_rel_path))
                self.outline_btn.setVisible(has_proj and not (getattr(self, "_read_mode", False) and self.app_mode == "wiki"))
            if hasattr(self, "view_bar"):
                self.view_bar.setVisible(has_proj)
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
        self.left_hdr.setText("EXPLORE" if getattr(self, "_read_mode", False) else cfg["sidebar_header"])
        if hasattr(self, "tree_filter_edit"):
            _filter_noun = {
                "book": "chapters",
                "uni": "assignments",
                "wiki": "pages",
                "journal": "entries",
                "campaign": "campaign notes",
                "screenplay": "scenes",
                "short_story": "stories",
                "research": "sections",
                "poetry": "poems",
                "blog": "posts",
                "narrative": "scenes",
            }.get(self.app_mode, "items")
            self.tree_filter_edit.setPlaceholderText(f"Filter {_filter_noun}...")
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
            self.wiki_nav_bar.setVisible(self._read_mode and self.app_mode in ("wiki", "campaign"))
            self._update_wiki_nav_ui()
        if self._show_timeline_dock or self._timeline_widget is not None:
            self._apply_panel_layout(save=False)
        if hasattr(self, "editor"):
            self._sync_all_block_alignments()
        self._update_window_title()


    def switch_mode(self, new_mode):
        if new_mode not in MODES:
            return
        self.save_current_chapter(leaving=True)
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
        if not self._switching_tab and 0 <= self._active_tab_idx < len(self.workspace_sessions):
            self._capture_active_tab_state()
            self._refresh_workspace_tab_ui()
            self._persist_workspace_tabs()
        self._maybe_show_mode_tip(new_mode)

    def _maybe_show_mode_tip(self, mode_id):
        if mode_id in self.seen_mode_tips:
            return
        tips = {
            "wiki": "Tip: Press Ctrl+Shift+V to browse Wiki Mode, or click [[Links]] to jump & create pages.",
            "uni": "Tip: Use Ctrl+E for academic formatting and Ctrl+G to set assignment caps & due dates.",
            "campaign": "Tip: Press Ctrl+Shift+G for the GM Toolkit (dice, combat, clocks & random tables).",
            "journal": "Tip: Press Ctrl+G to set a streak threshold and track daily writing streaks.",
        }
        msg = tips.get(mode_id)
        self.seen_mode_tips.add(mode_id)
        save_cfg({"seen_mode_tips": sorted(self.seen_mode_tips)})
        if msg:
            self.show_toast(msg, duration_ms=5200)

    def choose_project_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Project Folder")
        if folder:
            self.open_project(folder)

    def _leave_project_views(self):
        """Close Continuous View and Corkboard so they never show a previous project."""
        if getattr(self, "_continuous_mode", False) and hasattr(self, "continuous_widget"):
            self.continuous_widget.close_project()
            self._continuous_mode = False
            self._sync_continuous_checks(False)
            self.center_stack.setCurrentWidget(self.editor_splitter)
        if getattr(self, "_corkboard_mode", False):
            self.toggle_corkboard_mode(False)
        self._session_passphrases = {}
        self._loaded_text = None
        self._current_file_mtime = None
        if hasattr(self, "ext_change_bar"):
            self.ext_change_bar.setVisible(False)

    def open_project(self, folder):
        self.save_current_chapter(leaving=True)
        self.save_notes()
        self._leave_project_views()
        self._session_passphrases = self._passphrases_by_root.setdefault(os.path.realpath(folder), {})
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
        if self.tracker.recovered_log_copy:
            self.show_toast(
                f"The word log was unreadable. A copy was kept as {os.path.basename(self.tracker.recovered_log_copy)}",
                duration_ms=9000,
            )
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
        try:
            valid_rels = []
            for dp, dns, fns in os.walk(folder):
                dns[:] = [d for d in dns if not d.startswith(".")]
                for fn in fns:
                    if fn.lower().endswith(".md") and not fn.startswith("."):
                        valid_rels.append(os.path.relpath(os.path.join(dp, fn), folder))
            prune_local_cursor_state(folder, valid_rels)
        except Exception:
            pass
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
        self._update_typewriter_margins()
        if self.typewriter_mode:
            QTimer.singleShot(0, self._apply_typewriter_scroll)
        self.show_toast("Typewriter Scrolling ON" if self.typewriter_mode else "Typewriter Scrolling OFF")

    def _update_typewriter_margins(self):
        if not hasattr(self, "editor"):
            return
        vp_h = self.editor.viewport().height()
        pad = max(0, vp_h // 2) if (self.typewriter_mode and vp_h > 0) else 0
        doc = self.editor.document()
        rf = doc.rootFrame()
        fmt = rf.frameFormat()
        if int(round(fmt.topMargin())) == pad and int(round(fmt.bottomMargin())) == pad:
            return
        prev_loading = self._loading
        self._loading = True
        try:
            fmt.setTopMargin(pad)
            fmt.setBottomMargin(pad)
            rf.setFrameFormat(fmt)
        finally:
            self._loading = prev_loading

    def _apply_typewriter_scroll(self):
        if not self.typewriter_mode or self._loading:
            return
        self._update_typewriter_margins()
        sb = self.editor.verticalScrollBar()
        vp_h = self.editor.viewport().height()
        if vp_h <= 0:
            return
        cy = self.editor.cursorRect().center().y()
        target = sb.value() + (cy - vp_h // 2)
        sb.setValue(max(sb.minimum(), min(sb.maximum(), target)))

    def toggle_calm_focus_bar(self, checked):
        self.calm_focus_bar = bool(checked)
        save_cfg({"calm_focus_bar": self.calm_focus_bar})
        self.refresh_bottom_bar()

    def toggle_delayed_spellcheck(self, checked):
        self.delayed_spellcheck = bool(checked)
        save_cfg({"delayed_spellcheck": self.delayed_spellcheck})
        if hasattr(self, "highlighter"):
            self.highlighter.delayed_mode = self.delayed_spellcheck
            self.highlighter.active_block_num = (
                self.editor.textCursor().blockNumber() if self.delayed_spellcheck else -1
            )
            prev_loading = self._loading
            self._loading = True
            try:
                self.highlighter.rehighlightBlock(self.editor.textCursor().block())
            finally:
                self._loading = prev_loading
        self.show_toast("Delayed Spellcheck ON" if self.delayed_spellcheck else "Delayed Spellcheck OFF")

    def toggle_prompt_breadcrumb_on_close(self, checked):
        self.prompt_breadcrumb_on_close = bool(checked)
        save_cfg({"prompt_breadcrumb_on_close": self.prompt_breadcrumb_on_close})

    def _on_delayed_spell_cursor_changed(self):
        if not self.delayed_spellcheck or self._loading or not hasattr(self, "highlighter"):
            return
        new_num = self.editor.textCursor().blockNumber()
        old_num = self._last_spell_block_num
        if new_num != old_num:
            self._last_spell_block_num = new_num
            self.highlighter.active_block_num = new_num
            if old_num >= 0:
                old_blk = self.editor.document().findBlockByNumber(old_num)
                if old_blk.isValid():
                    prev_loading = self._loading
                    self._loading = True
                    try:
                        self.highlighter.rehighlightBlock(old_blk)
                    finally:
                        self._loading = prev_loading
        self._delayed_spell_timer.start()

    def _flush_delayed_spell_block(self):
        if not self.delayed_spellcheck or not hasattr(self, "highlighter"):
            return
        cur_blk = self.editor.textCursor().block()
        if not cur_blk.isValid():
            return
        self.highlighter.active_block_num = -1
        prev_loading = self._loading
        self._loading = True
        try:
            self.highlighter.rehighlightBlock(cur_blk)
        finally:
            self._loading = prev_loading

    def toggle_dim_paragraphs(self, checked):
        self.dim_paragraphs = bool(checked)
        save_cfg({"dim_paragraphs": self.dim_paragraphs})
        self._apply_paragraph_dimming()
        self.show_toast("Focus Paragraph Dimming ON" if self.dim_paragraphs else "Focus Paragraph Dimming OFF")

    def toggle_inline_images(self, checked):
        self.show_inline_images = bool(checked)
        if hasattr(self, "act_show_inline_images"):
            self.act_show_inline_images.blockSignals(True)
            self.act_show_inline_images.setChecked(self.show_inline_images)
            self.act_show_inline_images.blockSignals(False)
        save_cfg({"show_inline_images": self.show_inline_images})
        if hasattr(self, "editor") and hasattr(self.editor, "set_inline_images_enabled"):
            self.editor.set_inline_images_enabled(self.show_inline_images)
        self._sync_all_block_alignments()
        if hasattr(self, "continuous_widget"):
            self.continuous_widget.set_inline_images_enabled(self.show_inline_images)
        self.show_toast("Inline Image Previews ON" if self.show_inline_images else "Inline Image Previews OFF")

    def _on_inline_image_margins_needed(self):
        if hasattr(self, "editor") and "![" in self.editor.toPlainText():
            self._sync_all_block_alignments()

    def _apply_paragraph_dimming(self):
        if not hasattr(self, "editor"):
            return
        find_sels = list(getattr(self, "_find_extra_selections", []))
        if not self.dim_paragraphs or self._loading:
            self.editor.setExtraSelections(find_sels)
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
        self.editor.setExtraSelections(sels + find_sels)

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
        menu = QMenu(self.stage_pill_btn)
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
        menu = QMenu(self.outline_btn)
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

    def set_editor_max_width(self, width_px):
        w = max(520, min(1400, int(width_px)))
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
        save_cfg({"editor_max_width": w})
        self.show_toast(f"Reading width: {w}px")

    def zoom_editor(self, delta):
        self._editor_zoom_delta = max(-6, min(20, self._editor_zoom_delta + int(delta)))
        new_sz = max(8, min(36, self.editor_font_size + self._editor_zoom_delta))
        self.editor.setFont(QFont(self.editor_font_family, new_sz))
        scaled = {
            k: {**v, "size": max(8, min(56, int(v["size"]) + self._editor_zoom_delta))}
            for k, v in self.text_styles.items()
        }
        self.highlighter.set_text_styles(scaled, muted_color=THEMES[self.current_theme]["muted"], bg_color=THEMES[self.current_theme]["bg_main"])
        pct = int(round((new_sz / max(1, self.editor_font_size)) * 100))
        self.show_toast(f"Zoom: {pct}% ({new_sz} pt)")

    def reset_editor_zoom(self):
        self._editor_zoom_delta = 0
        self.editor.setFont(QFont(self.editor_font_family, self.editor_font_size))
        self.highlighter.set_text_styles(self.text_styles, muted_color=THEMES[self.current_theme]["muted"], bg_color=THEMES[self.current_theme]["bg_main"])
        self.show_toast(f"Zoom: 100% ({self.editor_font_size} pt)")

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
        self._loaded_text = None
        self._current_file_mtime = None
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
        # An unlocked file must stay locked on disk under its new name
        if old_rel in self._session_passphrases:
            self._session_passphrases[new_rel] = self._session_passphrases.pop(old_rel)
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
        if rel_p == self.current_rel_path or self._continuous_mode:
            self.save_current_chapter()
            self.save_chapter_note()
        os.rename(old_full, new_full)
        self._migrate_sidecar_paths(rel_p, new_rel)
        self.tracker.rename_file_metadata(rel_p, new_rel)
        try:
            old_cur = get_local_cursor_pos(self.tracker.root_folder, rel_p)
            if old_cur:
                save_local_cursor_pos(self.tracker.root_folder, new_rel, old_cur["line"], old_cur["col"], old_cur["scroll"])
            old_bc = get_file_breadcrumb(self.tracker.root_folder, rel_p)
            if old_bc and (old_bc.get("next_step") or old_bc.get("when_where")):
                save_file_breadcrumb(self.tracker.root_folder, new_rel, old_bc.get("next_step", ""), old_bc.get("when_where", ""))
        except Exception:
            pass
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

    def _active_find_target(self):
        if getattr(self, "_read_mode", False) and hasattr(self, "preview_browser"):
            return self.preview_browser
        return self.editor

    def _collect_doc_find_matches(self, target, needle, limit=2000):
        if not needle or target is None:
            return []
        doc = target.document()
        matches = []
        pos = 0
        while len(matches) < limit:
            cur = doc.find(needle, pos)
            if cur.isNull():
                break
            start = cur.selectionStart()
            end = cur.selectionEnd()
            if end <= start:
                pos = max(pos + 1, end + 1)
                continue
            matches.append((start, end))
            pos = end
        return matches

    def _clear_doc_find_highlights(self):
        self._doc_find_matches = []
        self._doc_find_idx = -1
        self._find_extra_selections = []
        if hasattr(self, "preview_browser"):
            self.preview_browser.setExtraSelections([])
        self._apply_paragraph_dimming()

    def _apply_doc_find_highlights(self, target):
        t = THEMES.get(self.current_theme, {})
        acc = QColor(t.get("accent", "#89b4fa"))
        inactive_bg = QColor(acc)
        inactive_bg.setAlpha(65)
        active_bg = QColor(acc)
        active_bg.setAlpha(175)
        active_fg = QColor(t.get("bg_bar", t.get("bg_main", "#11111b")))

        doc = target.document()
        sels = []
        for idx, (start, end) in enumerate(self._doc_find_matches):
            cur = QTextCursor(doc)
            cur.setPosition(start)
            cur.setPosition(end, QTextCursor.KeepAnchor)
            es = QTextEdit.ExtraSelection()
            es.cursor = cur
            fmt = QTextCharFormat()
            if idx == self._doc_find_idx:
                fmt.setBackground(active_bg)
                fmt.setForeground(active_fg)
            else:
                fmt.setBackground(inactive_bg)
            es.format = fmt
            sels.append(es)

        if target is self.editor:
            self._find_extra_selections = sels
            self._apply_paragraph_dimming()
        else:
            target.setExtraSelections(sels)

    def _center_cursor_in_widget(self, target):
        target.ensureCursorVisible()
        sb = target.verticalScrollBar()
        vp = target.viewport()
        if sb is None or vp is None or vp.height() <= 0:
            return
        cy = target.cursorRect().center().y()
        desired = sb.value() + (cy - vp.height() // 2)
        sb.setValue(max(sb.minimum(), min(sb.maximum(), desired)))

    def _jump_to_doc_find_index(self, target, idx):
        n = len(self._doc_find_matches)
        if n == 0:
            self._doc_find_idx = -1
            self.doc_find_cnt.setText("0 / 0")
            self._apply_doc_find_highlights(target)
            return False
        self._doc_find_idx = idx % n
        start, end = self._doc_find_matches[self._doc_find_idx]
        cur = QTextCursor(target.document())
        cur.setPosition(start)
        cur.setPosition(end, QTextCursor.KeepAnchor)
        target.setTextCursor(cur)
        self._center_cursor_in_widget(target)
        self.doc_find_cnt.setText(f"{self._doc_find_idx + 1} / {n}")
        self._apply_doc_find_highlights(target)
        return True

    def _on_doc_find_text_changed(self):
        needle = self.doc_find_edit.text()
        if not needle:
            self._clear_doc_find_highlights()
            self.doc_find_cnt.setText("0/0")
            return
        target = self._active_find_target()
        matches = self._collect_doc_find_matches(target, needle)
        self._doc_find_matches = matches
        if not matches:
            self._doc_find_idx = -1
            self._find_extra_selections = []
            if target is self.editor:
                self._apply_paragraph_dimming()
            else:
                target.setExtraSelections([])
            self.doc_find_cnt.setText("0 / 0")
            return
        cur_pos = target.textCursor().selectionStart()
        first_idx = 0
        for i, (start, _end) in enumerate(matches):
            if start >= cur_pos:
                first_idx = i
                break
        self._jump_to_doc_find_index(target, first_idx)

    def open_find_bar(self):
        if getattr(self, "_continuous_mode", False) and hasattr(self, "continuous_widget"):
            self.continuous_widget.open_find()
            return
        self.find_bar.setVisible(True)
        target = self._active_find_target()
        sel = target.textCursor().selectedText()
        if sel and "\u2029" not in sel:
            self.doc_find_edit.blockSignals(True)
            self.doc_find_edit.setText(sel)
            self.doc_find_edit.blockSignals(False)
        self.doc_find_edit.setFocus()
        self.doc_find_edit.selectAll()
        self._on_doc_find_text_changed()

    def close_find_bar(self):
        self.find_bar.setVisible(False)
        self._clear_doc_find_highlights()
        self._active_find_target().setFocus()

    def _update_doc_find_count(self):
        needle = self.doc_find_edit.text()
        if not needle:
            self.doc_find_cnt.setText("0/0")
            return
        target = self._active_find_target()
        matches = self._collect_doc_find_matches(target, needle)
        self._doc_find_matches = matches
        n = len(matches)
        if n == 0:
            self._doc_find_idx = -1
            self.doc_find_cnt.setText("0 / 0")
        elif 0 <= self._doc_find_idx < n:
            self.doc_find_cnt.setText(f"{self._doc_find_idx + 1} / {n}")
        else:
            self.doc_find_cnt.setText(f"{n} match(es)")

    def find_in_doc(self, forward=True):
        needle = self.doc_find_edit.text()
        if not needle:
            return False
        target = self._active_find_target()
        matches = self._collect_doc_find_matches(target, needle)
        self._doc_find_matches = matches
        n = len(matches)
        if n == 0:
            self._clear_doc_find_highlights()
            self.doc_find_cnt.setText("0 / 0")
            return False

        cur = target.textCursor()
        sel_start, sel_end = cur.selectionStart(), cur.selectionEnd()
        if 0 <= self._doc_find_idx < n and (sel_start, sel_end) == matches[self._doc_find_idx]:
            next_idx = (self._doc_find_idx + 1) % n if forward else (self._doc_find_idx - 1) % n
        elif forward:
            next_idx = 0
            for i, (m_start, _m_end) in enumerate(matches):
                if m_start >= sel_end:
                    next_idx = i
                    break
        else:
            next_idx = n - 1
            for i in range(n - 1, -1, -1):
                if matches[i][1] <= sel_start:
                    next_idx = i
                    break
        return self._jump_to_doc_find_index(target, next_idx)

    def replace_in_doc_one(self):
        if getattr(self, "_read_mode", False):
            return
        needle = self.doc_find_edit.text()
        if not needle:
            return
        cur = self.editor.textCursor()
        if cur.hasSelection() and cur.selectedText().lower() == needle.lower():
            cur.insertText(self.doc_repl_edit.text())
        self.find_in_doc(forward=True)

    def replace_in_doc_all(self):
        if getattr(self, "_read_mode", False):
            return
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
        self._clear_doc_find_highlights()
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
            on_insert_text=self._insert_text_from_ttrpg_tools,
        )
        self._campaign_tools_dlg.show()

    def _insert_text_from_ttrpg_tools(self, text):
        if not text:
            return
        cur = self.editor.textCursor()
        cur.insertText(text)
        self.editor.setTextCursor(cur)
        self.show_toast("Inserted roll result into note")

    def toggle_player_view(self, checked):
        self._player_view_mode = bool(checked)
        if hasattr(self, "gm_player_view_btn"):
            self.gm_player_view_btn.blockSignals(True)
            self.gm_player_view_btn.setChecked(self._player_view_mode)
            self.gm_player_view_btn.setText("Player View: ON" if self._player_view_mode else "Player View")
            self.gm_player_view_btn.blockSignals(False)
        if self._read_mode:
            self._refresh_read_preview()

    def copy_as_player_handout(self):
        cur = self.editor.textCursor()
        raw = cur.selectedText().replace("\u2029", "\n") if cur.hasSelection() else self.editor.toPlainText()
        if not raw.strip():
            self.show_toast("Nothing to copy as player handout.")
            return ""
        cleaned = strip_gm_blocks(raw).strip()
        QApplication.clipboard().setText(cleaned)
        self.show_toast("Copied player handout (GM secrets stripped)")
        return cleaned

    def send_statblock_to_combat(self):
        if not self.tracker:
            self.show_toast("Open a campaign folder first.")
            return None
        cur = self.editor.textCursor()
        raw = cur.selectedText().replace("\u2029", "\n") if cur.hasSelection() else self.editor.toPlainText()
        if not raw.strip():
            self.show_toast("Open a statblock note or select text first.")
            return None
        self.open_campaign_tools()
        entry = self._campaign_tools_dlg.add_combatant_from_statblock(raw)
        if entry:
            self.show_toast(f"Added {entry['name']} (AC {entry['ac']}, HP {entry['hp']}) to Combat Tracker")
        return entry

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
        if self._continuous_mode:
            self.save_current_chapter()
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
        # Check micro-start word target or post-sprint bonus words
        ch_w = count_words(self.editor.toPlainText(), exclude_references=(self.app_mode in ("uni", "research")), exclude_cover=(self.app_mode in ("uni", "research")))
        if self._sprint_pending_finish:
            if ch_w > self._sprint_start_doc_words:
                self._sprint_bonus_words = max(0, ch_w - self._sprint_finish_words)
            cur_text = cur_ed.block().text()
            pos_in_blk = cur_ed.positionInBlock()
            if 0 < pos_in_blk <= len(cur_text) and cur_text[pos_in_blk - 1] in ".!?":
                self._present_sprint_complete_banner()
        elif self._sprint_banner_active and hasattr(self, "sprint_complete_banner") and self.sprint_complete_banner.isVisible():
            self._sprint_bonus_words = max(0, ch_w - self._sprint_finish_words)
            self._update_sprint_banner_text()
        if self.tracker.sprint_active and self._micro_start_target_words > 0:
            gained = max(0, ch_w - self._sprint_start_doc_words)
            if gained >= self._micro_start_target_words:
                self._complete_micro_start_words(gained)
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
        if self.tracker and self.current_rel_path:
            cur = self.editor.textCursor()
            save_local_cursor_pos(
                self.tracker.root_folder,
                self.current_rel_path,
                cur.blockNumber() + 1,
                cur.positionInBlock(),
                self.editor.verticalScrollBar().value(),
            )

    def _count_doc_words(self, text):
        academic = self.app_mode in ("uni", "research")
        return count_words(text, exclude_references=academic, exclude_cover=academic)

    def _stamp_loaded(self, text):
        """Remember what is on disk, so only real edits are ever written back."""
        self._loaded_text = text
        try:
            self._current_file_mtime = os.stat(self.current_full_path).st_mtime_ns
        except (OSError, TypeError):
            self._current_file_mtime = None

    def _read_current_from_disk(self):
        """Return the open file's text from disk (unlocked if possible), or None."""
        try:
            raw = read_text_file(self.current_full_path)
        except OSError:
            return None
        if not is_encrypted_text(raw):
            return raw
        try:
            return decrypt_text(raw, self._session_passphrases.get(self.current_rel_path))
        except ValueError:
            return None

    def _check_external_file_change(self, before_save=False):
        if getattr(self, "_continuous_mode", False) and hasattr(self, "continuous_widget"):
            self.continuous_widget.refresh_external()
            return False
        if not self.tracker or not self.current_full_path or not os.path.isfile(self.current_full_path):
            return False
        if self._current_file_mtime is None:
            return False
        try:
            disk_mtime = os.stat(self.current_full_path).st_mtime_ns
        except OSError:
            return False
        if disk_mtime == self._current_file_mtime:
            return False
        if self._loaded_text is not None and self._read_current_from_disk() == self._loaded_text:
            self._current_file_mtime = disk_mtime  # touched, but the text is the same
            return False
        if not self.is_dirty and not before_save:
            self._reload_external_file_change(silent=True)
            self.show_toast(f"Reloaded externally updated {os.path.basename(self.current_rel_path or '')}")
            return False
        if hasattr(self, "ext_change_bar"):
            self.ext_change_bar.setVisible(True)
        return True

    def _reload_external_file_change(self, silent=False):
        if not self.tracker or not self.current_full_path or not os.path.isfile(self.current_full_path):
            return
        content = self._read_current_from_disk()
        if content is None:
            return
        self._loading = True
        self.editor.setPlainText(content)
        self._loading = False
        self.is_dirty = False
        self._stamp_loaded(self.editor.toPlainText())
        if hasattr(self, "ext_change_bar"):
            self.ext_change_bar.setVisible(False)
        self._update_window_title()
        self._sync_all_block_alignments()
        if self._read_mode:
            self._refresh_read_preview()
        if not silent:
            self.show_toast("Reloaded latest file from disk")

    def _keep_local_over_external_change(self):
        if hasattr(self, "ext_change_bar"):
            self.ext_change_bar.setVisible(False)
        self.save_current_chapter(show_toast_msg=True, force=True)

    def _keep_conflicting_edits(self, text):
        """Save unsaved edits beside a file that also changed on disk."""
        root = self.tracker.root_folder
        stem, ext = os.path.splitext(self.current_rel_path)
        stamp = datetime.datetime.now().strftime("%Y-%m-%d %H-%M-%S")
        copy_rel = f"{stem} (unsaved edits {stamp}){ext}"
        n = 2
        while os.path.exists(os.path.join(root, copy_rel)):
            copy_rel = f"{stem} (unsaved edits {stamp} {n}){ext}"
            n += 1
        pw = self._session_passphrases.get(self.current_rel_path)
        atomic_write_text(os.path.join(root, copy_rel), encrypt_text(text, pw) if pw else text)
        if pw:
            self._session_passphrases[copy_rel] = pw
        # Ignored, so the duplicate doesn't count towards totals or exports
        if not self.tracker.is_ignored(copy_rel):
            self.tracker.toggle_ignore(copy_rel)
        self.show_toast(f"File changed on disk. Your edits were kept in {os.path.basename(copy_rel)}", duration_ms=9000)
        return copy_rel

    def save_current_chapter(self, show_toast_msg=False, force=False, leaving=False):
        """Save the open chapter if its text changed. Return True when nothing is left unsaved.

        If the file also changed on disk, the save waits for the user's choice. With
        `leaving`, the editor is about to be replaced, so the edits go to a copy instead.
        """
        if getattr(self, "_continuous_mode", False) and hasattr(self, "continuous_widget"):
            saved = self.continuous_widget.save_all()
            if show_toast_msg:
                self.show_toast(f"Saved {len(saved)} section(s)" if saved else "All sections saved")
            return True
        if not self.tracker or not self.current_full_path or not self.current_rel_path:
            return True
        text = self.editor.toPlainText()
        unchanged = not force and text == self._loaded_text
        if not unchanged:
            if not force and self._check_external_file_change(before_save=True):
                if not leaving:
                    return False
                self._keep_conflicting_edits(text)
            else:
                pw = self._session_passphrases.get(self.current_rel_path)
                if os.path.isfile(self.current_full_path):
                    prior_text = self._loaded_text if self._loaded_text is not None else read_text_file(self.current_full_path)
                    maybe_create_daily_auto_snapshot(
                        self.tracker.root_folder, self.current_rel_path, prior_text, passphrase=pw,
                    )
                atomic_write_text(self.current_full_path, encrypt_text(text, pw) if pw else text)
                self._stamp_loaded(text)
        self.is_dirty = False
        self._update_window_title()
        self.idle_save_timer.stop()
        if leaving and unchanged:
            return True
        if unchanged:
            self._check_external_file_change()
            text = self.editor.toPlainText()
        elif hasattr(self, "ext_change_bar"):
            self.ext_change_bar.setVisible(False)
        wc = self._count_doc_words(text)
        self.tracker.update_chapter_words(self.current_rel_path, wc)
        self.last_saved_str = datetime.datetime.now().strftime("%H:%M:%S")
        self._update_tree_row_words(self.current_rel_path, wc)
        self.refresh_bottom_bar()
        if show_toast_msg:
            self.show_toast(f"Saved {os.path.basename(self.current_rel_path)}")
        return True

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
            atomic_write_text(fp, self.chapter_note_editor.toPlainText())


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
        self.show_toast("Timer paused" if paused else "Timer resumed")
        self.refresh_bottom_bar()

    def _show_bottom_stats_menu(self):
        if not self.tracker:
            return
        menu = QMenu(self.stats_label)
        for line in getattr(self, "_full_stats_lines", []):
            act = QAction(line, menu)
            act.setEnabled(False)
            menu.addAction(act)
        if getattr(self, "_full_stats_lines", []):
            menu.addSeparator()
        pause_lbl = "Resume Timer" if self.tracker.is_paused else "Pause Timer"
        menu.addAction(pause_lbl, self.toggle_pause)
        bkp_act = menu.addAction("Backup to Cloud Now", lambda: self.run_cloud_backup(False))
        if self.backup_worker is not None and self.backup_worker.isRunning():
            bkp_act.setText("Backing up...")
            bkp_act.setEnabled(False)
        elif self._reconnect_worker is not None and self._reconnect_worker.isRunning():
            bkp_act.setText("Reconnecting...")
            bkp_act.setEnabled(False)
        menu.addSeparator()
        menu.addAction("Detailed Progress Report...", self.show_detailed_stats)
        menu.addAction("Writing History && Streak Heatmap...", self.show_history_window)
        hint = menu.sizeHint()
        pos = self.stats_label.mapToGlobal(self.stats_label.rect().topLeft())
        pos.setY(pos.y() - hint.height() - 2)
        menu.exec(pos)

    def _set_compact_bottom_stats(self, text, detail_lines, color_css):
        self._full_stats_lines = list(detail_lines)
        self.stats_label.setStyleSheet(f"font-weight: bold; color: {color_css}; padding: 4px 8px;")
        self.stats_label.setText(text)
        tip = "\n".join(detail_lines)
        if tip:
            tip += "\n\nClick for more stats, Backup Now and Pause Timer"
        self.stats_label.setToolTip(tip)

    def refresh_bottom_bar(self):
        if not self.tracker:
            return
        ch_words = count_words(self.editor.toPlainText(), exclude_references=(self.app_mode in ("uni", "research")), exclude_cover=(self.app_mode in ("uni", "research"))) if self.current_rel_path else 0
        if self.tracker.tick_sprint():
            self.sprint_btn.setText("Start Sprint")
            self.sprint_bar.setVisible(False)
            self._sprint_pending_finish = True
            self._sprint_finish_mins = int(round(self.tracker.sprint_total_secs / 60.0))
            self._sprint_finish_words = ch_words
            self._sprint_bonus_words = 0
            self._micro_start_target_words = 0
            if self.tracker.seconds_since_last_keystroke() >= 3.0:
                self._present_sprint_complete_banner()
        elif self._sprint_pending_finish and self.tracker.seconds_since_last_keystroke() >= 3.0:
            self._present_sprint_complete_banner()
        s = self.tracker.get_summary_stats(self.current_rel_path, ch_words)
        tag = "  [PAUSED]" if self.tracker.is_paused else ("  [IDLE]" if self.tracker.is_idle_paused() else "")
        pace = f"  |  {s['pace_wph']:,} wph" if s["pace_wph"] > 0 else ""
        t_goal_m = s["daily_time_goal_mins"]
        time_str = f"  |  Time: {format_duration(s['today_secs'])}/{t_goal_m}m" if t_goal_m > 0 else f"  |  Time: {format_duration(s['today_secs'])}"
        t = THEMES[self.current_theme]
        is_light_theme = QColor(t["bg_main"]).lightness() > 128
        amber_col = "#b45309" if is_light_theme else "#f9e2af"
        if self.tracker.sprint_active:
            rem = int(max(0, self.tracker.sprint_remaining_secs))
            tot = int(max(1, self.tracker.sprint_total_secs))
            mm, ss = divmod(rem, 60)
            self.sprint_bar.setMaximum(tot)
            # Calm visual drain bar: shrinks from full -> empty, soft amber in final 20%
            self.sprint_bar.setValue(rem)
            bar_chunk = amber_col if (rem / float(tot)) <= 0.20 else t["accent"]
            self.sprint_bar.setStyleSheet(
                f"QProgressBar {{ background-color: {t['bg_bar']}; border: 1px solid {t['border']}; border-radius: 5px; "
                f"text-align: center; color: {t['text']}; font-size: 11px; font-weight: bold; }} "
                f"QProgressBar::chunk {{ background-color: {bar_chunk}; border-radius: 4px; }}"
            )
            if self._micro_start_target_words > 0:
                gained = max(0, ch_words - self._sprint_start_doc_words)
                self.sprint_bar.setFormat(f"WARM-UP:  {gained:,}/{self._micro_start_target_words:,}w   •   {mm:02d}:{ss:02d} left")
            else:
                self.sprint_bar.setFormat(f"SPRINT:  {mm:02d}:{ss:02d} remaining   •   +{self.tracker.sprint_words:,} words written")
            self.sprint_bar.setVisible(True)
        else:
            self.sprint_bar.setVisible(False)
        self._update_save_dot()
        calm_hide_nums = bool(self.focus_mode and self.calm_focus_bar)
        self.stats_label.setVisible(not calm_hide_nums)
        if hasattr(self, "daily_goal_bar"):
            dg = s["daily_goal"]
            show_dg = dg > 0 and (calm_hide_nums or self.width() >= 900)
            self.daily_goal_bar.setVisible(show_dg)
            if show_dg:
                self.daily_goal_bar.setMaximum(dg)
                self.daily_goal_bar.setValue(min(dg, s["today_words"]))
                pct = int(round(100.0 * s["today_words"] / max(1, dg)))
                self.daily_goal_bar.setToolTip(
                    f"Daily goal: {s['today_words']:,} / {dg:,} words ({pct}%)\n{self.stats_label.text()}"
                    if calm_hide_nums else
                    f"Daily goal: {s['today_words']:,} / {dg:,} words ({pct}%)"
                )
        if self.spotify_bar is not None and self.spotify_bar._last_state:
            st_sp = self.spotify_bar._last_state
            has_media = not (st_sp.get("status") == "Stopped" and not st_sp.get("title"))
            self.spotify_bar.setVisible(self.show_spotify_bar and has_media and (self.focus_mode or self.width() >= 960))
        tag = "  [PAUSED]" if self.tracker.is_paused else ("  [IDLE]" if self.tracker.is_idle_paused() else "")
        paused_short = "  [PAUSED]" if self.tracker.is_paused else ""
        t_goal_m = s["daily_time_goal_mins"]
        time_lbl = f"Time: {format_duration(s['today_secs'])}/{t_goal_m}m" if t_goal_m > 0 else f"Time: {format_duration(s['today_secs'])}"
        saved_line = f"Last saved: {self.last_saved_str}" if self.last_saved_str else "All changes saved"
        common_details = [
            f"Today: {s['today_words']:,}" + (f" / {s['daily_goal']:,} words" if s["daily_goal"] > 0 else " words"),
            f"This week: {s['week_words']:,}" + (f" / {s['weekly_goal']:,} words" if s["weekly_goal"] > 0 else " words"),
            f"Project total: {s['book_total']:,}" + (f" / {s['book_goal']:,} words" if s["book_goal"] > 0 else " words"),
            f"This file: {ch_words:,} words",
            time_lbl + (f"  •  {s['pace_wph']:,} wph" if s["pace_wph"] > 0 else "") + tag,
            saved_line,
        ]
        fdp = s.get("finish_date_pace")
        if fdp:
            if fdp["words_remaining"] == 0:
                common_details.insert(3, f"Finish goal ({fdp['finish_date']}): Goal reached")
            elif fdp["writing_days_left"] <= 0:
                common_details.insert(3, f"Finish goal ({fdp['finish_date']}): {fdp['words_remaining']:,}w left (date passed)")
            else:
                common_details.insert(3, f"Finish goal ({fdp['finish_date']}): {fdp['words_per_writing_day']:,}w/writing day ({fdp['writing_days_left']} left)")
        today_short = (
            f"Today: {s['today_words']:,}/{s['daily_goal']:,}w{paused_short} ▾"
            if s["daily_goal"] > 0
            else f"Today: {s['today_words']:,}w{paused_short} ▾"
        )
        if self.app_mode == "uni":
            if self.current_rel_path and self.tracker.is_lecture_note(self.current_rel_path):
                cap_str = f"Lecture Note: {ch_words:,}w"
                self._set_compact_bottom_stats(f"{cap_str}  |  {today_short}", [cap_str, *common_details], t["text"])
            else:
                cap = self.tracker.get_word_cap(self.current_rel_path) if self.current_rel_path else 0
                due = self.tracker.get_due_countdown(self.current_rel_path) if self.current_rel_path else ""
                pace_info = self.tracker.get_due_pace(self.current_rel_path, ch_words) if self.current_rel_path else None
                unchecked = len(self._get_current_unchecked_chunks())
                sess_info = self.tracker.get_sessions_left(self.current_rel_path, ch_words, unchecked_chunks=unchecked) if self.current_rel_path else {"label": ""}
                sess_part = f" • {sess_info['label']}" if sess_info.get("label") else ""
                pace_due = f" • {pace_info['words_per_day']:,}w/d needed" if (pace_info and pace_info["words_per_day"] > 0) else ""
                due_part = f" ({due}{pace_due}{sess_part})" if due else (f" ({sess_info['label']})" if sess_info.get("label") else "")
                if cap > 0 and self.current_rel_path:
                    low_ok, high_ok = int(round(cap * 0.90)), int(round(cap * 1.10))
                    if ch_words > high_ok:
                        over_pct = int(round(((ch_words - cap) / float(max(1, cap))) * 100))
                        cap_str = f"Essay: {ch_words:,}/{cap:,}w (+{over_pct}% over cap — trim when editing){due_part}"
                        cap_col = amber_col
                    elif ch_words > cap:
                        cap_str = f"Essay: {ch_words:,}/{cap:,}w [Safe: {low_ok:,}–{high_ok:,}]{due_part}"
                        cap_col = t["accent"]
                    elif ch_words >= low_ok:
                        cap_str = f"Essay: {ch_words:,}/{cap:,}w [In ±10% Safe Zone]{due_part}"
                        cap_col = "#a6e3a1"
                    else:
                        cap_str = f"Essay: {ch_words:,}/{cap:,}w [Safe: {low_ok:,}–{high_ok:,}]{due_part}"
                        cap_col = t["text"]
                else:
                    cap_str = f"Essay: {ch_words:,}w{due_part}"
                    cap_col = t["text"]
                self._set_compact_bottom_stats(f"{cap_str}  |  {today_short}", [cap_str, *common_details], cap_col)
        elif self.app_mode == "research":
            cap = self.tracker.get_word_cap(self.current_rel_path) if self.current_rel_path else 0
            due = self.tracker.get_due_countdown(self.current_rel_path) if self.current_rel_path else ""
            pace_info = self.tracker.get_due_pace(self.current_rel_path, ch_words) if self.current_rel_path else None
            unchecked = len(self._get_current_unchecked_chunks())
            sess_info = self.tracker.get_sessions_left(self.current_rel_path, ch_words, unchecked_chunks=unchecked) if self.current_rel_path else {"label": ""}
            sess_part = f" • {sess_info['label']}" if sess_info.get("label") else ""
            pace_due = f" • {pace_info['words_per_day']:,}w/d needed" if (pace_info and pace_info["words_per_day"] > 0) else ""
            due_part = f" ({due}{pace_due}{sess_part})" if due else (f" ({sess_info['label']})" if sess_info.get("label") else "")
            if (cap > 0 or due) and self.current_rel_path:
                if cap > 0:
                    low_ok, high_ok = int(round(cap * 0.90)), int(round(cap * 1.10))
                    if ch_words > high_ok:
                        over_pct = int(round(((ch_words - cap) / float(max(1, cap))) * 100))
                        sec_str = f"Section: {ch_words:,}/{cap:,}w (+{over_pct}% over cap — trim when editing){due_part}"
                        sec_col = amber_col
                    elif ch_words > cap:
                        sec_str = f"Section: {ch_words:,}/{cap:,}w [Safe: {low_ok:,}–{high_ok:,}]{due_part}"
                        sec_col = t["accent"]
                    elif ch_words >= low_ok:
                        sec_str = f"Section: {ch_words:,}/{cap:,}w [In ±10% Safe Zone]{due_part}"
                        sec_col = "#a6e3a1"
                    else:
                        sec_str = f"Section: {ch_words:,}/{cap:,}w [Safe: {low_ok:,}–{high_ok:,}]{due_part}"
                        sec_col = t["text"]
                else:
                    sec_str = f"Section: {ch_words:,}w{due_part}"
                    sec_col = t["text"]
                self._set_compact_bottom_stats(f"{sec_str}  |  {today_short}", [sec_str, *common_details], sec_col)
            else:
                self._set_compact_bottom_stats(today_short, common_details, t["text"])
        elif self.app_mode == "short_story":
            cap = self.tracker.get_word_cap(self.current_rel_path) if self.current_rel_path else 0
            if cap > 0 and self.current_rel_path:
                lo, hi = int(round(cap * 0.90)), int(round(cap * 1.10))
                col = amber_col if ch_words > hi else (t["accent"] if ch_words > cap else ("#a6e3a1" if ch_words >= lo else t["text"]))
                if ch_words > hi:
                    over_pct = int(round(((ch_words - cap) / float(max(1, cap))) * 100))
                    st_txt = f"Story: {ch_words:,}/{cap:,}w (+{over_pct}% over cap — trim when editing)"
                else:
                    st_txt = f"Story: {ch_words:,}/{cap:,}w [Safe: {lo:,}–{hi:,}]"
                self._set_compact_bottom_stats(f"{st_txt}  |  {today_short}", [st_txt, *common_details], col)
            else:
                self._set_compact_bottom_stats(today_short, common_details, t["text"])
        elif self.app_mode == "campaign":
            details = [f"Session: {ch_words:,}w  •  Campaign: {s['book_total']:,}w", *common_details]
            self._set_compact_bottom_stats(today_short, details, t["text"])
        elif self.app_mode == "journal":
            st = self._get_app_streak_stats()
            month_days = st.get("days_written_this_month", 0)
            details = [f"Streak: {st['current_streak']}d ({month_days}d this month)", *common_details]
            self._set_compact_bottom_stats(today_short, details, t["text"])
        elif self.app_mode == "screenplay":
            sc_mins = round(ch_words / 220.0, 1)
            tot_mins = int(round(s["book_total"] / 220.0))
            details = [f"Scene: ~{sc_mins:.1f} min  •  Script: ~{tot_mins} min", *common_details]
            self._set_compact_bottom_stats(today_short, details, t["text"])
        elif self.app_mode == "poetry":
            raw_txt = self.editor.toPlainText() if self.current_rel_path else ""
            lines_c = sum(1 for ln in raw_txt.splitlines() if ln.strip())
            stanzas = len([b for b in re.split(r"\n\s*\n", raw_txt.strip()) if b.strip()]) if raw_txt.strip() else 0
            syls = estimate_syllables(raw_txt)
            details = [f"Lines: {lines_c}  •  Stanzas: {stanzas}  •  ~{syls} syl", *common_details]
            self._set_compact_bottom_stats(today_short, details, t["text"])
        elif self.app_mode == "blog":
            raw_txt = self.editor.toPlainText() if self.current_rel_path else ""
            rt = format_reading_time(ch_words) or "< 1 min read"
            grade = flesch_kincaid_grade(raw_txt)
            details = [f"Post: {rt}  •  Grade {grade:.1f}", *common_details]
            self._set_compact_bottom_stats(today_short, details, t["text"])
        elif self.app_mode == "wiki":
            bl = count_backlinks(self.tracker.root_folder, self.current_rel_path) if self.current_rel_path else 0
            pages = len(self.tracker.data.get("file_totals", {}))
            details = [f"Backlinks: {bl}  •  Vault: {pages} pages", *common_details]
            self._set_compact_bottom_stats(today_short, details, t["text"])
        elif self.app_mode == "narrative":
            ns = count_narrative_stats(self.editor.toPlainText() if self.current_rel_path else "")
            details = [f"Choices: {ns['choices']}  •  Dialogue: {ns['dialogue_lines']} lines", *common_details]
            self._set_compact_bottom_stats(today_short, details, t["text"])
        else:
            self._set_compact_bottom_stats(today_short, common_details, t["text"])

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
            ms_meta = {"author": dlg.ms_author_edit.text().strip(), "contact": dlg.ms_contact_edit.text().strip(), "short_title": dlg.ms_short_title_edit.text().strip()}
            save_cfg({"massey_meta": meta, "manuscript_meta": ms_meta})
            try:
                export_custom(
                    self.tracker.root_folder, dlg.path_edit.text().strip(),
                    scope=dlg.scope_combo.currentData(), arc_name=dlg.arc_combo.currentText(),
                    chapter_rel=self.current_rel_path or "", page_size_name=dlg.page_combo.currentText(),
                    page_breaks=dlg.breaks_chk.isChecked(), include_headings=dlg.headings_chk.isChecked(),
                    academic_style=dlg.academic_chk.isChecked(),
                    references_text=self.note_editors["general"].toPlainText() if self.app_mode in ("uni", "research") else "",
                    massey_meta=meta, text_styles=self.text_styles,
                    book_paragraph_style=self.book_paragraph_style,
                    strip_gm=dlg.handout_chk.isChecked(),
                    epub_cover_path=dlg.epub_cover_edit.text().strip() or None,
                    reference_doc_path=dlg.ref_doc_edit.text().strip() or None,
                    manuscript_style=dlg.manuscript_chk.isChecked(),
                    manuscript_meta=ms_meta,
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
            return self.tracker.get_streak_stats(
                min_words=self.streak_min_words, extra_folders=extra, grace_days_per_week=self.streak_grace_days
            )
        return get_app_wide_streak_stats(
            extra, min_words=self.streak_min_words, grace_days_per_week=self.streak_grace_days
        )

    def edit_goals(self):
        if not self.tracker:
            return
        ch_w = count_words(self.editor.toPlainText(), exclude_references=(self.app_mode in ("uni", "research")), exclude_cover=(self.app_mode in ("uni", "research"))) if self.current_rel_path else 0
        s = self.tracker.get_summary_stats(self.current_rel_path, ch_w)
        dlg = GoalsDialog(
            self,
            daily_goal=self.tracker.data.get("daily_goal", 500),
            weekly_goal=self.tracker.data.get("weekly_goal", 2500),
            book_goal=self.tracker.data.get("book_goal", 100000),
            writing_days=self.tracker.data.get("writing_days_per_week", 5),
            streak_min_words=self.streak_min_words,
            grace_days_per_week=self.streak_grace_days,
            finish_date=self.tracker.data.get("finish_date", ""),
            current_book_words=s["book_total"],
        )
        if dlg.exec() == QDialog.Accepted:
            d, w, b, wd, smin = dlg.get_values()
            self.streak_min_words = max(1, int(smin))
            self.streak_grace_days = dlg.get_grace_days()
            save_cfg({"streak_min_words": self.streak_min_words, "streak_grace_days": self.streak_grace_days})
            self.tracker.set_goals(d, w, b, writing_days=wd, finish_date=dlg.get_finish_date())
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
            self._micro_start_target_words = 0
            self._micro_start_mode = ""
            self._sprint_pending_finish = False
            self.refresh_bottom_bar()
            return
        dlg = StartSprintDialog(last_minutes=self._last_sprint_mins, chime_default=self._sprint_chime_enabled, parent=self)
        if dlg.exec() == QDialog.Accepted:
            sel = dlg.selection()
            self._sprint_chime_enabled = bool(sel["chime"])
            self._last_sprint_mins = int(sel["minutes"])
            self._micro_start_mode = sel["mode"]
            self._micro_start_target_words = int(sel["target_words"])
            self._sprint_parked_count = 0
            self._sprint_pending_finish = False
            self._sprint_banner_active = False
            self._sprint_bonus_words = 0
            ch_w = count_words(self.editor.toPlainText(), exclude_references=(self.app_mode in ("uni", "research")), exclude_cover=(self.app_mode in ("uni", "research"))) if self.current_rel_path else 0
            self._sprint_start_doc_words = ch_w
            save_cfg({"sprint_chime_enabled": self._sprint_chime_enabled, "last_sprint_mins": self._last_sprint_mins})
            self.tracker.start_sprint(sel["minutes"])
            self.sprint_btn.setText("Stop Sprint")
            if hasattr(self, "sprint_complete_banner"):
                self.sprint_complete_banner.setVisible(False)
            self.refresh_bottom_bar()

    def _complete_micro_start_words(self, gained):
        target = self._micro_start_target_words
        self.tracker.stop_sprint()
        self.sprint_btn.setText("Start Sprint")
        self.sprint_bar.setVisible(False)
        self._micro_start_target_words = 0
        self._sprint_finish_words = count_words(self.editor.toPlainText(), exclude_references=(self.app_mode in ("uni", "research")), exclude_cover=(self.app_mode in ("uni", "research"))) if self.current_rel_path else 0
        self._sprint_bonus_words = 0
        self._sprint_banner_active = True
        if self._sprint_chime_enabled:
            QApplication.beep()
        if hasattr(self, "sprint_complete_banner"):
            self.sprint_complete_banner.show_summary(
                f"Warm-up complete — {target}w reached ({gained:,}w written)!",
                bonus_words=0,
                parked_count=self._sprint_parked_count,
                show_keep_going=True,
            )

    def _present_sprint_complete_banner(self):
        self._sprint_pending_finish = False
        self._sprint_banner_active = True
        if self._sprint_chime_enabled:
            QApplication.beep()
        self._update_sprint_banner_text()

    def _update_sprint_banner_text(self):
        if not hasattr(self, "sprint_complete_banner"):
            return
        if self._micro_start_mode == "micro_time":
            headline = f"Warm-up complete — 2 minutes done (+{self.tracker.sprint_words:,}w written)"
            show_keep = True
        else:
            headline = f"Sprint complete ({self._sprint_finish_mins} min) — +{self.tracker.sprint_words:,}w written"
            show_keep = False
        self.sprint_complete_banner.show_summary(
            headline,
            bonus_words=self._sprint_bonus_words,
            parked_count=self._sprint_parked_count,
            show_keep_going=show_keep,
        )

    def _keep_going_after_micro_start(self):
        if not self.tracker:
            return
        if hasattr(self, "sprint_complete_banner"):
            self.sprint_complete_banner.setVisible(False)
        self._sprint_banner_active = False
        self._micro_start_mode = "timed"
        self._micro_start_target_words = 0
        self.tracker.start_sprint(self._last_sprint_mins)
        self.sprint_btn.setText("Stop Sprint")
        self.refresh_bottom_bar()

    def _dismiss_sprint_banner(self):
        self._sprint_banner_active = False
        self._sprint_pending_finish = False
        self._sprint_bonus_words = 0
        if hasattr(self, "sprint_complete_banner"):
            self.sprint_complete_banner.setVisible(False)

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
        ch_w = count_words(self.editor.toPlainText(), exclude_references=(self.app_mode in ("uni", "research")), exclude_cover=(self.app_mode in ("uni", "research"))) if self.current_rel_path else 0
        s = self.tracker.get_summary_stats(self.current_rel_path, ch_w)
        st = self._get_app_streak_stats()
        rt = format_reading_time(ch_w)
        rt_line = f"\nCurrent Document: {ch_w:,} words ({rt})" if (self.current_rel_path and rt) else ""
        hint_line = f"\n{st['fresh_start_hint']}" if st.get("fresh_start_hint") else ""
        msg = (
            f"Book: {s['book_total']:,}/{s['book_goal']:,} ({s['book_pct']:.1f}%){rt_line}\n"
            f"Today: {s['today_words']:,}w ({format_duration(s['today_secs'])}) | Week: {s['week_words']:,}w | Month: {s['month_words']:,}w\n"
            f"Days written this month: {st.get('days_written_this_month', 0)}\n"
            f"Schedule: {s['writing_days_per_week']} days/week ({s['target_words_per_writing_day']:,}w/writing day)\n"
            f"App-Wide Streak: {st['current_streak']}d current  |  {st['longest_streak']}d longest  |  {st['active_days']} active day(s) (≥{st['min_words']:,}w/day across {st.get('project_count', 1)} project(s)){hint_line}\n"
            f"Est. Finish (actual): {s['est_date_actual'] or 'N/A'}  |  Est. Finish (goal): {s['est_date_goal'] or 'N/A'}"
        )
        fdp = s.get("finish_date_pace")
        if fdp:
            if fdp["words_remaining"] == 0:
                msg += f"\nFinish-Date Goal ({fdp['finish_date']}): Project goal reached"
            elif fdp["writing_days_left"] <= 0:
                msg += f"\nFinish-Date Goal ({fdp['finish_date']}): Date passed ({fdp['words_remaining']:,}w remaining)"
            else:
                msg += (
                    f"\nFinish-Date Goal ({fdp['finish_date']}): "
                    f"{fdp['words_per_writing_day']:,}w/writing day "
                    f"({fdp['writing_days_left']} writing day(s) left, {fdp['words_remaining']:,}w left)"
                )
        if self.app_mode in ("uni", "research") and self.current_rel_path:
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
            f"Days This Month: {st.get('days_written_this_month', 0)}   •   "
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

    def _effective_backup_remote(self, project_folder=None):
        folder = project_folder or (self.tracker.root_folder if self.tracker else "")
        override = self.project_backup_remotes.get(os.path.abspath(folder), "") if folder else ""
        return resolve_project_backup_target(
            self.backup_remote,
            folder,
            per_project_subfolder=self.backup_per_project_subfolder,
            override_remote=override,
        )

    def preview_cloud_backup_dry_run(self, remote_override=None):
        if not self.tracker:
            QMessageBox.information(self, "Preview Cloud Backup", "Open a project folder first.")
            return
        target = (remote_override or "").strip() or self._effective_backup_remote()
        if not target:
            QMessageBox.information(self, "Preview Cloud Backup", "Configure an rclone remote path first in Preferences.")
            return
        if not shutil.which("rclone"):
            QMessageBox.warning(self, "rclone Not Found", "rclone is not installed.")
            return
        self.show_toast(f"Running dry-run preview for {target}...")
        self._dry_run_worker = RcloneDryRunWorker(self.tracker.root_folder, target)

        def _on_ok(summary):
            dlg = QDialog(self)
            dlg.setWindowTitle(f"Cloud Backup Preview — {target}")
            dlg.resize(620, 420)
            dl = QVBoxLayout(dlg)
            dl.addWidget(QLabel(f"Dry-run comparison against <b>{target}</b> (nothing was uploaded):"))
            out = QTextEdit()
            out.setReadOnly(True)
            out.setFont(QFont("Monospace", 9))
            out.setPlainText(summary)
            dl.addWidget(out, 1)
            close_b = QPushButton("Close")
            close_b.clicked.connect(dlg.accept)
            dl.addWidget(close_b, 0, Qt.AlignRight)
            dlg.exec()

        def _on_fail(err):
            QMessageBox.warning(self, "Dry-Run Failed", err)

        self._dry_run_worker.finished_ok.connect(_on_ok)
        self._dry_run_worker.failed.connect(_on_fail)
        self._dry_run_worker.start()

    def _reconnect_cloud_remote(self, remote_target, retry_backup=False):
        remote_name = extract_rclone_remote_name(remote_target)
        if not remote_name:
            QMessageBox.information(
                self, "Cloud Backup",
                "Enter an rclone remote first (for example: gdrive:Quire/Backup).",
            )
            return
        if not shutil.which("rclone"):
            QMessageBox.warning(self, "rclone Not Found", "rclone is not installed.")
            return
        self.stats_label.setText(f"Reconnecting {remote_name} in your browser...")
        self._reconnect_worker = RcloneReconnectWorker(remote_name)

        def _on_ok(rname):
            self.refresh_bottom_bar()
            self.show_toast(f"Reconnected {rname}", duration_ms=4000)
            if retry_backup:
                self.run_cloud_backup(silent=False)

        def _on_fail(err):
            self.refresh_bottom_bar()
            QMessageBox.warning(
                self,
                "Reconnect Failed",
                f"Could not reconnect {remote_name}.\n\n"
                f"You can also run this in a terminal:\n  rclone config reconnect {remote_name}\n\n"
                f"Details:\n{err}",
            )

        self._reconnect_worker.finished_ok.connect(_on_ok)
        self._reconnect_worker.failed.connect(_on_fail)
        self._reconnect_worker.start()

    def configure_cloud_backup(self):
        dest, ok = QInputDialog.getText(self, "Cloud Backup", "rclone destination:", text=self.backup_remote or PROFILE["cloud_placeholder"].removeprefix("e.g. "))
        if ok:
            self.backup_remote = dest.strip()
            ans = QMessageBox.question(self, "Auto-Backup", "Backup automatically on exit?", QMessageBox.Yes | QMessageBox.No)
            self.backup_on_exit = (ans == QMessageBox.Yes)
            save_cfg({"backup_remote": self.backup_remote, "backup_on_exit": self.backup_on_exit})

    def _apply_backup_results(self, worker):
        """Merge what a backup found in the cloud into the current word log and dictionary."""
        worker.applied = True
        try:
            if self.tracker and self.tracker.root_folder == os.path.abspath(worker.local_folder):
                target = self.tracker
            else:  # another project was opened while the backup ran
                target = ProjectTracker(worker.local_folder)
            merged = worker.merge_into(target.data)
            if merged != target.data:
                target.data = merged
                target.save()
            worker.remember_sync()
            merge_custom_words(worker.remote_words)
        except OSError as err:
            self.show_toast(f"Couldn't save the synced word log: {err}", duration_ms=7000)

    def _finish_background_work(self):
        """Let backups finish (within limits) before the window and its threads go away."""
        deadline = time.monotonic() + 30
        def _left_ms():
            return max(0, int((deadline - time.monotonic()) * 1000))
        for worker in (self._reconnect_worker, self._dry_run_worker):
            if worker is not None and worker.isRunning():
                worker.finish_or_cancel(0)
        worker = self.backup_worker
        if worker is not None and not worker.applied:
            worker.finish_or_cancel(_left_ms())
            self._apply_backup_results(worker)
        if self.tracker:
            exit_target = self._effective_backup_remote()
            if self.backup_on_exit and exit_target and shutil.which("rclone"):
                worker = CloudBackupWorker(self.tracker.root_folder, exit_target, wordlog=self.tracker.data)
                worker.start()
                worker.finish_or_cancel(_left_ms())
                self._apply_backup_results(worker)
        if self._update_worker is not None and self._update_worker.isRunning():
            self._update_worker.wait(7000)  # its network timeout is 6 seconds

    def run_cloud_backup(self, silent=False):
        if not self.tracker or (self.backup_worker is not None and self.backup_worker.isRunning()):
            return
        target = self._effective_backup_remote()
        if not target:
            self.configure_cloud_backup()
            target = self._effective_backup_remote()
            if not target:
                return
        self.save_current_chapter()
        self.save_notes()
        self.stats_label.setText("Backing up to cloud & syncing dictionary...")
        self.tracker.flush_time()
        worker = self.backup_worker = CloudBackupWorker(self.tracker.root_folder, target, wordlog=self.tracker.data)
        def _on_bkp_conflict(newer_list):
            if not newer_list or self._closing:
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
            if self._closing:
                return  # closeEvent merges the results itself
            self._apply_backup_results(worker)
            if self.tracker:
                self.reload_tree()
            self.refresh_bottom_bar()
            self.highlighter.rehighlight()
            if not silent:
                self.show_toast(msg, duration_ms=4500)
        def _on_bkp_fail(err):
            if self._closing:
                return
            self._apply_backup_results(worker)
            self.refresh_bottom_bar()
            rname = extract_rclone_remote_name(target)
            if is_rclone_auth_error(err) and rname:
                msg = QMessageBox(
                    QMessageBox.Warning,
                    "Cloud Login Expired",
                    f"Your cloud login for '{rname}' has expired.\n\n"
                    f"Click 'Reconnect Now' to sign back in via your browser and retry the backup.",
                    parent=self,
                )
                msg.setDetailedText(err)
                reconnect_btn = msg.addButton("Reconnect Now", QMessageBox.AcceptRole)
                msg.addButton(QMessageBox.Cancel)
                msg.exec()
                if msg.clickedButton() is reconnect_btn:
                    self._reconnect_cloud_remote(target, retry_backup=True)
            else:
                QMessageBox.warning(self, "Backup Error", err)
        self.backup_worker.conflict_warning.connect(_on_bkp_conflict)
        self.backup_worker.finished_ok.connect(_on_bkp_ok)
        self.backup_worker.failed.connect(_on_bkp_fail)
        self.backup_worker.start()

    def _ordered_project_chapters(self):
        if not self.tracker:
            return []
        root = self.tracker.root_folder
        items = []
        for dp, dns, fns in os.walk(root):
            dns[:] = sorted([d for d in dns if not d.startswith(".")])
            for fn in sorted(fns):
                if not fn.lower().endswith(".md") or fn.startswith(".") or fn == "worldbuilding_notes.md":
                    continue
                fp = os.path.join(dp, fn)
                if not os.path.isfile(fp):
                    continue
                rel = os.path.relpath(fp, root)
                if self.tracker.is_lecture_note(rel):
                    continue
                items.append(rel)
        return self.tracker.get_ordered_chapters(items)

    def split_current_chapter_at_cursor(self, new_title=None):
        """Split the open chapter at the cursor after taking a snapshot. Keeps locked files locked."""
        if not self.tracker or not self.current_rel_path or not self.current_full_path:
            QMessageBox.information(self, "Split Chapter", "Open a chapter first.")
            return None
        if getattr(self, "_corkboard_mode", False) or getattr(self, "_continuous_mode", False):
            QMessageBox.information(self, "Split Chapter", "Switch to the single-file editor to split at the cursor.")
            return None
        root = self.tracker.root_folder
        rel_p = self.current_rel_path
        full_text = self.editor.toPlainText()
        pos = self.editor.textCursor().position()
        before_text = full_text[:pos].rstrip()
        after_text = full_text[pos:].lstrip("\n")
        if not before_text.strip() or not after_text.strip():
            QMessageBox.information(self, "Split Chapter", "Place the cursor inside the chapter text to split it.")
            return None
        old_stem = os.path.splitext(os.path.basename(rel_p))[0]
        if new_title is None:
            raw_name, ok = QInputDialog.getText(
                self, "Split Chapter", "Name for the new second chapter:", text=f"{old_stem} (Part 2)",
            )
            if not ok or not raw_name.strip():
                return None
        else:
            raw_name = str(new_title)
        clean_name = raw_name.strip().replace("\\", "/").lstrip("/")
        fn = clean_name if clean_name.lower().endswith(".md") else f"{clean_name}.md"
        parent_dir = os.path.dirname(rel_p)
        base_dir = os.path.join(root, parent_dir) if parent_dir else root
        try:
            new_full = safe_subpath(root, base_dir, fn)
        except ValueError as err:
            QMessageBox.warning(self, "Invalid Name", str(err))
            return None
        if os.path.exists(new_full):
            QMessageBox.warning(self, "Split Chapter", f"'{fn}' already exists in this folder.")
            return None
        new_rel = os.path.relpath(new_full, root)

        pw = self._session_passphrases.get(rel_p)
        create_chapter_snapshot(root, rel_p, full_text, label="before_split", passphrase=pw)
        os.makedirs(os.path.dirname(new_full), exist_ok=True)
        atomic_write_text(self.current_full_path, encrypt_text(before_text, pw) if pw else before_text)
        atomic_write_text(new_full, encrypt_text(after_text, pw) if pw else after_text)
        if pw:
            self._session_passphrases[new_rel] = pw

        # Copy chapter note sidecar if present
        old_note = self._chapter_note_path(rel_p)
        new_note = self._chapter_note_path(new_rel)
        if old_note and new_note and os.path.isfile(old_note) and not os.path.exists(new_note):
            try:
                atomic_write_text(new_note, read_text_file(old_note))
            except OSError:
                pass

        # Preserve order and metadata without inflating today's word count
        ordered = self._ordered_project_chapters()
        cur_order = [p for p in self.tracker.data.get("chapter_order", []) if p in ordered or os.path.isfile(os.path.join(root, p))]
        if rel_p not in cur_order:
            cur_order = list(ordered)
        if rel_p in cur_order:
            idx = cur_order.index(rel_p)
            if new_rel in cur_order:
                cur_order.remove(new_rel)
            cur_order.insert(idx + 1, new_rel)
        else:
            cur_order.append(new_rel)
        self.tracker.data["chapter_order"] = cur_order
        if rel_p in self.tracker.data.get("file_statuses", {}):
            self.tracker.data["file_statuses"][new_rel] = self.tracker.data["file_statuses"][rel_p]
        if self.tracker.is_ignored(rel_p) and new_rel not in self.tracker.data.setdefault("ignored_files", []):
            self.tracker.data["ignored_files"].append(new_rel)
        if self.tracker.is_lecture_note(rel_p) and new_rel not in self.tracker.data.setdefault("lecture_notes", []):
            self.tracker.data["lecture_notes"].append(new_rel)
        totals = self.tracker.data.setdefault("file_totals", {})
        totals[rel_p] = self._count_doc_words(before_text)
        totals[new_rel] = self._count_doc_words(after_text)
        self.tracker.save()

        self._loading = True
        self.editor.setPlainText(before_text)
        self._loading = False
        self.is_dirty = False
        self._stamp_loaded(before_text)
        self._sync_all_block_alignments()
        self.reload_tree()
        self.update_banner()
        self.refresh_bottom_bar()
        self.show_toast(f"Split into {os.path.basename(new_rel)} (snapshot saved)")
        return new_rel

    def merge_current_chapter_with_next(self, confirm=True):
        """Merge the open chapter with the next chapter in order after snapshotting both."""
        if not self.tracker or not self.current_rel_path or not self.current_full_path:
            QMessageBox.information(self, "Merge Chapters", "Open a chapter first.")
            return False
        if getattr(self, "_corkboard_mode", False) or getattr(self, "_continuous_mode", False):
            QMessageBox.information(self, "Merge Chapters", "Switch to the single-file editor to merge chapters.")
            return False
        if not self.save_current_chapter():
            return False
        root = self.tracker.root_folder
        rel_p = self.current_rel_path
        ordered = self._ordered_project_chapters()
        if rel_p not in ordered or ordered.index(rel_p) >= len(ordered) - 1:
            QMessageBox.information(self, "Merge Chapters", "There is no next chapter to merge with.")
            return False
        next_rel = ordered[ordered.index(rel_p) + 1]
        next_full = os.path.join(root, next_rel)
        if not os.path.isfile(next_full):
            return False
        cur_text = self.editor.toPlainText()
        next_raw = read_text_file(next_full)
        pw1 = self._session_passphrases.get(rel_p)
        if is_encrypted_text(next_raw):
            next_text = self._unlock_text(next_rel, next_raw)
            if next_text is None:
                return False
            pw2 = self._session_passphrases.get(next_rel)
        else:
            next_text = next_raw
            pw2 = None
        if confirm:
            ans = QMessageBox.question(
                self,
                "Merge Chapters",
                f"Merge '{rel_p}' with '{next_rel}'?\n\n"
                "Snapshots of both chapters will be saved first, and the second chapter will move to Trash.",
                QMessageBox.Yes | QMessageBox.No,
            )
            if ans != QMessageBox.Yes:
                return False

        create_chapter_snapshot(root, rel_p, cur_text, label="before_merge", passphrase=pw1)
        create_chapter_snapshot(root, next_rel, next_text, label="before_merge", passphrase=pw2)
        merged_pw = pw1 or pw2
        if cur_text.strip() and next_text.strip():
            merged_text = cur_text.rstrip() + "\n\n" + next_text.lstrip("\n")
        else:
            merged_text = cur_text if cur_text.strip() else next_text
        atomic_write_text(self.current_full_path, encrypt_text(merged_text, merged_pw) if merged_pw else merged_text)
        if merged_pw:
            self._session_passphrases[rel_p] = merged_pw

        # Carry over chapter notes and synopsis
        self.save_chapter_note()
        cur_note_p = self._chapter_note_path(rel_p)
        nxt_note_p = self._chapter_note_path(next_rel)
        if cur_note_p and nxt_note_p and os.path.isfile(nxt_note_p):
            nxt_note = read_text_file(nxt_note_p).strip()
            if nxt_note:
                cur_note = read_text_file(cur_note_p).strip() if os.path.isfile(cur_note_p) else ""
                combined_note = (
                    f"{cur_note}\n\n--- Notes from {os.path.basename(next_rel)} ---\n\n{nxt_note}"
                    if cur_note else nxt_note
                )
                atomic_write_text(cur_note_p, combined_note)
        syn_map = self.tracker.data.get("synopses", {})
        if isinstance(syn_map, dict) and next_rel in syn_map:
            ns = str(syn_map.get(next_rel, "") or "").strip()
            cs = str(syn_map.get(rel_p, "") or "").strip()
            if ns and ns != cs:
                syn_map[rel_p] = f"{cs}\n{ns}" if cs else ns

        self.tracker.data.setdefault("file_totals", {})[rel_p] = self._count_doc_words(merged_text)
        for key in ("file_totals", "file_statuses", "synopses", "word_caps", "due_dates"):
            d = self.tracker.data.get(key)
            if isinstance(d, dict):
                d.pop(next_rel, None)
        for key in ("chapter_order", "ignored_files", "lecture_notes"):
            lst = self.tracker.data.get(key)
            if isinstance(lst, list) and next_rel in lst:
                lst.remove(next_rel)
        self.tracker.save()
        move_to_project_trash(root, next_rel)
        self._session_passphrases.pop(next_rel, None)

        self._loading = True
        self.editor.setPlainText(merged_text)
        self._loading = False
        self.is_dirty = False
        self._stamp_loaded(merged_text)
        self._sync_all_block_alignments()
        self._load_chapter_note()
        self.reload_tree()
        self.update_banner()
        self.refresh_bottom_bar()
        self.show_toast(f"Merged with {os.path.basename(next_rel)} (snapshots saved, second moved to Trash)")
        return True

    def open_find_replace(self):
        if self.tracker:
            self.save_current_chapter()
            FindReplaceDialog(self, self.tracker.root_folder, self._after_project_replace).exec()

    def _after_project_replace(self):
        self._check_external_file_change()
        self.reload_tree()

    def open_snapshots_dialog(self):
        if self.tracker and self.current_rel_path:
            self.open_snapshots_for_rel(self.current_rel_path)

    def open_snapshots_for_rel(self, rel_p):
        full_p = os.path.join(self.tracker.root_folder, rel_p)
        self.save_current_chapter()
        in_editor = rel_p == self.current_rel_path and not self._continuous_mode
        if in_editor:
            cur_txt = self.editor.toPlainText()
        else:
            cur_txt = read_text_file(full_p)
            if is_encrypted_text(cur_txt):
                cur_txt = self._unlock_text(rel_p, cur_txt)
                if cur_txt is None:
                    return
        pw = self._session_passphrases.get(rel_p)

        def _rest(txt):
            atomic_write_text(full_p, encrypt_text(txt, pw) if pw else txt)
            if in_editor:
                self._loading = True
                self.editor.setPlainText(txt)
                self._loading = False
                self.is_dirty = False
                self._stamp_loaded(self.editor.toPlainText())
                self.ext_change_bar.setVisible(False)
                self._sync_all_block_alignments()
                self._sync_format_bar()
                self._update_window_title()
            elif self._continuous_mode:
                self.continuous_widget.refresh_external()
            self.reload_tree()
        SnapshotDialog(self, self.tracker.root_folder, rel_p, cur_txt, _rest, passphrase=pw).exec()

    def _unlock_text(self, rel_p, raw):
        """Decrypt a locked file's text, asking for the passphrase if needed. None if not unlocked."""
        pw = self._session_passphrases.get(rel_p)
        if not pw:
            pw, ok = QInputDialog.getText(
                self, "Unlock Encrypted File",
                f"Enter passphrase to unlock '{os.path.basename(rel_p)}':",
                QLineEdit.Password,
            )
            if not ok or not pw:
                return None
        try:
            content = decrypt_text(raw, pw)
        except ValueError as err:
            self._session_passphrases.pop(rel_p, None)
            QMessageBox.warning(self, "Unlock Failed", str(err))
            return None
        self._session_passphrases[rel_p] = pw
        return content

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_responsive_panels()
        if getattr(self, "typewriter_mode", False):
            self._update_typewriter_margins()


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
        if apa_ref and self.app_mode in ("uni", "research"):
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
        # Wiki-link quick open if cursor sits on [[Target]]
        col = cur.positionInBlock()
        for m in re.finditer(r"\[\[([^\[\]:\n]+)\]\]", blk_text):
            if m.start() <= col <= m.end():
                tgt = m.group(1).strip()
                first = menu.actions()[0] if menu.actions() else None
                wl_act = QAction(f"Open [[{tgt}]]", menu)
                wl_act.triggered.connect(lambda checked=False, t=tgt: self._open_wiki_link(t))
                menu.insertAction(first, wl_act)
                break
        cb_txt = QApplication.clipboard().text()
        if cb_txt:
            menu.addSeparator()
            paste_plain = QAction("Paste as Plain Text", menu)
            paste_plain.triggered.connect(lambda checked=False, pt=cb_txt: self.editor.textCursor().insertText(pt))
            menu.addAction(paste_plain)
        ins_menu = menu.addMenu("Insert")
        ins_menu.addAction(
            "Callout Box (> [!NOTE])",
            lambda: self.editor.textCursor().insertText("\n> [!NOTE] Note Title\n> Details here.\n"),
        )
        ins_menu.addAction(
            "Mermaid Flowchart Template",
            lambda: self.editor.textCursor().insertText(
                "\n```mermaid\nflowchart TD\n    A([Start]) --> B{Decision?}\n    B -->|Yes| C[Done]\n    B -->|No| A\n```\n"
            ),
        )
        ins_menu.addAction("Markdown Table...", self.open_table_builder)
        ins_menu.addAction("Image File...", self.insert_local_image)
        ins_menu.addAction("Footnote ([^1])", self.insert_footnote)
        menu.exec(self.editor.mapToGlobal(pos))

    def toggle_spellcheck(self, checked):
        self.spellcheck_enabled = bool(checked)
        self.highlighter.enabled = self.spellcheck_enabled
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
            academic_mode=(self.app_mode in ("uni", "research")),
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
            is_uni=(self.app_mode in ("uni", "research")),
            on_save_note_callback=_append_note,
            arcs=arcs,
            default_scope=default_scope,
            default_arc=default_arc,
        ).exec()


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
        was_continuous = self._continuous_mode
        self.save_current_chapter(leaving=True)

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
                if was_continuous:
                    self.toggle_continuous_mode(True, folder=self.continuous_widget.folder_cb.currentData())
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

    def _open_chapter_rel(self, rel_p, restore_line=0, restore_scroll=0, restore_col=0):
        if not self.tracker:
            return
        full_p = os.path.join(self.tracker.root_folder, rel_p)
        if not os.path.isfile(full_p):
            return
        if self._continuous_mode:
            # The single editor is stale while Continuous View is showing
            self.continuous_widget.save_all()
            self.save_chapter_note()
            self._continuous_mode = False
            self._sync_continuous_checks(False)
            self.center_stack.setCurrentWidget(self.editor_splitter)
            self.current_rel_path = None
            self.current_full_path = None
        prev_rel = self.current_rel_path
        if prev_rel and prev_rel != rel_p:
            cur_prev = self.editor.textCursor()
            save_local_cursor_pos(
                self.tracker.root_folder,
                prev_rel,
                cur_prev.blockNumber() + 1,
                cur_prev.positionInBlock(),
                self.editor.verticalScrollBar().value(),
            )
            if self.prompt_breadcrumb_on_close and self.isVisible():
                self._prompt_breadcrumb_for_rel(prev_rel, self.editor.toPlainText(), cur_prev.blockNumber() + 1)
        self.save_current_chapter(leaving=True)
        self.save_chapter_note()
        # Read and unlock before touching any state, so a cancelled unlock leaves
        # the previous chapter open instead of pairing its text with this file
        content = read_text_file(full_p)
        if is_encrypted_text(content):
            content = self._unlock_text(rel_p, content)
            if content is None:
                if not self.current_rel_path:
                    self._clear_active_editor()
                self._select_tree_rel(self.current_rel_path)
                return
            self.tracker.data["file_totals"][rel_p] = self._count_doc_words(content)
        self.current_rel_path = rel_p
        self.current_full_path = full_p
        if hasattr(self, "ext_change_bar"):
            self.ext_change_bar.setVisible(False)
        rel_norm = rel_p.replace("\\", "/")
        if rel_norm in self._recent_opened_rels:
            self._recent_opened_rels.remove(rel_norm)
        self._recent_opened_rels.insert(0, rel_norm)
        if len(self._recent_opened_rels) > 30:
            self._recent_opened_rels = self._recent_opened_rels[:30]
        self.editor.set_image_context(base_dir=os.path.dirname(full_p), root_folder=self.tracker.root_folder)
        self._loading = True
        self.editor.setPlainText(content)
        self._loading = False
        self.is_dirty = False
        self._stamp_loaded(self.editor.toPlainText())
        self._sync_all_block_alignments()
        self._update_typewriter_margins()
        self._sync_format_bar()
        self._refresh_doc_outline()
        if self._read_mode:
            self._refresh_read_preview()
        self._load_chapter_note()
        if self.app_mode == "uni":
            self._load_uni_assignment_notes()
        self.update_banner()
        self.refresh_bottom_bar()
        self._select_tree_rel(rel_p)
        # Fall back to per-file local cursor memory when caller didn't request an explicit jump
        saved_cur = None
        if restore_line <= 0 and restore_scroll <= 0:
            saved_cur = get_local_cursor_pos(self.tracker.root_folder, rel_p)
            if saved_cur:
                restore_line = saved_cur["line"]
                restore_col = saved_cur["col"]
                restore_scroll = saved_cur["scroll"]
        if restore_line > 0 or restore_scroll > 0:
            def _restore(rl=restore_line, rc=restore_col, rs=restore_scroll):
                doc = self.editor.document()
                if rl > 0:
                    clamped_line = max(0, min(max(0, doc.blockCount() - 1), rl - 1))
                    blk = doc.findBlockByNumber(clamped_line)
                    if blk.isValid():
                        cur = QTextCursor(blk)
                        if rc > 0:
                            clamped_col = max(0, min(len(blk.text()), rc))
                            if clamped_col > 0:
                                cur.movePosition(QTextCursor.Right, QTextCursor.MoveAnchor, clamped_col)
                        self.editor.setTextCursor(cur)
                        if self.typewriter_mode:
                            self._apply_typewriter_scroll()
                        else:
                            self.editor.ensureCursorVisible()
                        self.editor.setFocus()
                if rs > 0 and not self.typewriter_mode:
                    sb = self.editor.verticalScrollBar()
                    sb.setValue(max(sb.minimum(), min(sb.maximum(), rs)))
            QTimer.singleShot(0, _restore)
        self._refresh_reentry_banner(rel_p, content, saved_line=max(1, restore_line))
        if not self._switching_tab and 0 <= self._active_tab_idx < len(self.workspace_sessions):
            self._capture_active_tab_state()
            self._refresh_workspace_tab_ui(self._active_tab_idx)
            self._persist_workspace_tabs()

    def _select_tree_rel(self, rel_p):
        root_it = self.tree.invisibleRootItem()
        stack = [root_it.child(i) for i in range(root_it.childCount())]
        while stack:
            it = stack.pop()
            if rel_p and it.data(0, Qt.UserRole) == rel_p:
                self.tree.setCurrentItem(it)
                return
            stack.extend(it.child(j) for j in range(it.childCount()))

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
        is_academic = self.app_mode in ("uni", "research")
        scope = "chapter" if (self.app_mode == "uni" and self.current_rel_path) else "book"
        md_text = compile_export_markdown(
            self.tracker.root_folder,
            scope=scope,
            chapter_rel=self.current_rel_path or "",
            academic_style=is_academic,
            references_text=self.note_editors["general"].toPlainText() if is_academic else "",
            massey_meta=load_cfg().get("massey_meta", {}),
        )
        preview_print(self, md_text, "A4 (Standard)" if is_academic else "A5 (Paperback)", is_academic, text_styles=self.text_styles, book_paragraph_style=self.book_paragraph_style)

    def open_print_dialog(self):
        if not self.tracker:
            return
        self.save_current_chapter()
        is_academic = self.app_mode in ("uni", "research")
        scope = "chapter" if (self.app_mode == "uni" and self.current_rel_path) else "book"
        md_text = compile_export_markdown(
            self.tracker.root_folder,
            scope=scope,
            chapter_rel=self.current_rel_path or "",
            academic_style=is_academic,
            references_text=self.note_editors["general"].toPlainText() if is_academic else "",
            massey_meta=load_cfg().get("massey_meta", {}),
        )
        print_document(self, md_text, "A4 (Standard)" if is_academic else "A5 (Paperback)", is_academic, text_styles=self.text_styles, book_paragraph_style=self.book_paragraph_style)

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
            recent_rank = {r: i for i, r in enumerate(self._recent_opened_rels)}
            file_items = []
            for dp, dns, fns in os.walk(root):
                dns[:] = sorted([d for d in dns if not d.startswith(".")])
                for fn in sorted(fns):
                    if fn.lower().endswith(".md") and not fn.startswith(".") and fn != "worldbuilding_notes.md":
                        rel = os.path.relpath(os.path.join(dp, fn), root)
                        rel_norm = rel.replace("\\", "/")
                        if self.app_mode == "uni":
                            kind = "Lecture" if self.tracker.is_lecture_note(rel) else "Assignment"
                        else:
                            kind = get_mode_cfg(self.app_mode)["palette_kind"]
                        rank = recent_rank.get(rel_norm, 9999)
                        file_items.append((rank, rel, kind, lambda r=rel: self._open_chapter_rel(r)))
            file_items.sort(key=lambda x: (x[0], x[1].lower()))
            for _rank, rel, kind, cb in file_items:
                items.append((rel, kind, cb))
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
            ("Insert [[LOOKUP: ...]] Marker", "Command", self.insert_lookup_marker),
            ("Resolve [[LOOKUP:]] Markers...", "Command", self.open_resolve_lookups_dialog),
            ("Parking Lot (Quick Capture)...", "Command", self.open_parking_lot_capture),
            ("Triage Parking Lot...", "Command", self.open_parking_lot_triage),
            ("Set Next-Step Breadcrumb...", "Command", self.prompt_next_step_breadcrumb),
            ("Generate Essay Micro-Chunks", "Command", self.generate_uni_essay_chunks),
            ("Undo", "Command", lambda: self.editor.undo() if hasattr(self, "editor") else None),
            ("Redo", "Command", lambda: self.editor.redo() if hasattr(self, "editor") else None),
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
            ("Toggle Continuous Multi-File View (Scrivenings)", "Command", lambda: self.continuous_act.trigger()),
            ("Toggle Inline Image Previews", "Command", lambda: self.toggle_inline_images(not self.show_inline_images)),
            ("Insert Markdown Table...", "Command", self.insert_markdown_table),
            ("Insert Image File...", "Command", self.insert_local_image),
            ("Insert Footnote ([^1])", "Command", self.insert_footnote),
            ("Check for Updates...", "Command", self.check_for_updates_manual),
            ("What's Changed (Release Notes)...", "Command", self.show_whats_changed_dialog),
            *(
                [("Sardinia 1347 Interactive Story Map...", "Command", self.open_sardinia_map)]
                if not IS_PUBLIC
                else []
            ),
            *(
                [(f"Panel Layout: {lbl}", "Command", lambda pk=k: self.apply_panel_layout_preset(pk)) for k, lbl, _l in PANEL_LAYOUT_PRESETS]
            ),
            *(
                [(f"Reading Width: {lbl}", "Command", lambda px=w_px: self.set_editor_max_width(px)) for lbl, w_px in (("Narrow (640px)", 640), ("Standard (760px)", 760), ("Wide (920px)", 920), ("Full (1120px)", 1120))]
            ),
            *(
                [(f"Theme: {tn}", "Command", lambda n=tn: self.apply_theme(n)) for tn in THEMES]
            ),
            *(
                [("Toggle Sardinia Map in Companion Window", "Command", lambda: self.toggle_sardinia_map_companion(not self._map_in_companion))]
                if _HAS_SARDINIA_MAP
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
            ("Split Chapter at Cursor...", "Command", self.split_current_chapter_at_cursor),
            ("Merge with Next Chapter...", "Command", self.merge_current_chapter_with_next),
            ("Toggle Typewriter Scrolling", "Command", lambda: self.toggle_typewriter_mode(not self.typewriter_mode)),
            ("Toggle Dim Inactive Paragraphs", "Command", lambda: self.toggle_dim_paragraphs(not self.dim_paragraphs)),
            ("Toggle Calm Focus Bar", "Command", lambda: self.toggle_calm_focus_bar(not self.calm_focus_bar)),
            ("Toggle Delayed Spellcheck", "Command", lambda: self.toggle_delayed_spellcheck(not self.delayed_spellcheck)),
            ("Toggle Prompt Next Step on Switch / Close", "Command", lambda: self.toggle_prompt_breadcrumb_on_close(not self.prompt_breadcrumb_on_close)),
            ("Toggle Live Spellcheck Underlines", "Command", lambda: self.toggle_spellcheck(not self.spellcheck_enabled)),
            ("Toggle Smart Punctuation", "Command", lambda: self.toggle_smart_punctuation(not self.smart_punctuation)),
            ("Toggle Auto-Fix Apostrophes & Capitalisation", "Command", lambda: self.toggle_auto_minor_correct(not self.auto_minor_correct)),
            ("Toggle Auto-Check for Updates on Launch", "Command", lambda: self.toggle_auto_check_updates(not self.auto_check_updates)),
            ("Pause / Resume Activity Timer", "Command", self.toggle_pause),
            ("Zoom In Editor", "Command", lambda: self.zoom_editor(1)),
            ("Zoom Out Editor", "Command", lambda: self.zoom_editor(-1)),
            ("Reset Editor Zoom", "Command", self.reset_editor_zoom),
            ("Toggle Side-by-Side Reference View", "Command", lambda: self.split_view_act.trigger()),
            *(
                [
                    ("GM Toolkit (Dice, Combat, Party, Clocks)...", "Command", self.open_campaign_tools),
                    ("Copy as Player Handout", "Command", self.copy_as_player_handout),
                    ("Send Statblock to Combat Tracker", "Command", self.send_statblock_to_combat),
                ]
                if self.app_mode == "campaign"
                else []
            ),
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
            ("Configure Focus Mode Presets...", "Command", self.open_focus_presets_dialog),
            *[
                (f"Focus Preset: {p['name']}", "Command", lambda n=p["name"]: self.select_focus_preset(n))
                for p in getattr(self, "focus_presets", [])
            ],
            ("Toggle Fullscreen Window", "Command", lambda: self.fullscreen_act.trigger()),
            ("Full App Refresh (Reload Project, Notes & Theme)", "Command", self.refresh_app),
            ("Preferences (Unified Settings)...", "Command", self.open_preferences),
            ("Report a Bug / Log Issue...", "Command", self.open_bug_report_dialog),
            (f"About {PROFILE['app_name']}...", "Command", self.show_about_dialog),
        ])
        dlg = CommandPaletteDialog(self, items)
        if dlg.exec() == QDialog.Accepted and dlg.chosen_callback:
            dlg.chosen_callback()

    def _rebuild_focus_presets_menu(self):
        if not hasattr(self, "focus_preset_menu"):
            return
        self.focus_preset_menu.clear()
        self._focus_preset_actions = {}
        for p in getattr(self, "focus_presets", []):
            name = p["name"]
            act = QAction(name, self, checkable=True, checked=(name == self.active_focus_preset))
            act.triggered.connect(lambda checked=False, n=name: self.select_focus_preset(n))
            self.focus_preset_menu.addAction(act)
            self._focus_preset_actions[name] = act
        self.focus_preset_menu.addSeparator()
        self.focus_preset_menu.addAction("Configure Focus Presets...", self.open_focus_presets_dialog)

    def open_focus_presets_dialog(self):
        dlg = FocusPresetsDialog(self.focus_presets, self.active_focus_preset, list(THEMES.keys()), parent=self)
        if dlg.exec() == QDialog.Accepted:
            presets, active_name = dlg.get_result()
            self.focus_presets = presets
            self.active_focus_preset = active_name
            save_cfg({"focus_presets": self.focus_presets, "active_focus_preset": self.active_focus_preset})
            self._rebuild_focus_presets_menu()
            if self.focus_mode:
                if self._pre_focus_state is None:
                    self._pre_focus_state = self._capture_pre_focus_state()
                self._apply_focus_preset_live(self._get_active_focus_preset())
                if getattr(self, "spotify_bar", None) is not None:
                    self.spotify_bar.set_compact_mode(True)
                self.refresh_bottom_bar()
                self._sync_pane_expand_bars()
            self.show_toast(f"Focus presets saved ({active_name})")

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
        self.toggle_spellcheck(vals["spellcheck"])
        self.delayed_spellcheck = bool(vals["delayed_spellcheck"])
        if hasattr(self, "highlighter"):
            self.highlighter.delayed_mode = self.delayed_spellcheck
            self.highlighter.active_block_num = (
                self.editor.textCursor().blockNumber() if self.delayed_spellcheck else -1
            )
        self.show_inline_images = bool(vals["show_inline_images"])
        if hasattr(self, "editor") and hasattr(self.editor, "set_inline_images_enabled"):
            self.editor.set_inline_images_enabled(self.show_inline_images)
        self.smart_punctuation = vals["smart_punctuation"]
        self.auto_minor_correct = vals["auto_minor_correct"]
        self.auto_check_updates = vals["auto_check_updates"]
        self.format_bar_items = dict(DEFAULT_FORMAT_BAR_ITEMS)
        self.format_bar_items.update(vals["format_bar_items"])
        self._apply_format_bar_visibility()
        self.set_format_bar_minimized(vals["format_bar_minimized"], save=False)
        self.typewriter_mode = vals["typewriter_mode"]
        self._update_typewriter_margins()
        self.dim_paragraphs = bool(vals["dim_paragraphs"])
        self._apply_paragraph_dimming()
        self.calm_focus_bar = bool(vals["calm_focus_bar"])
        self.prompt_breadcrumb_on_close = bool(vals["prompt_breadcrumb_on_close"])
        if vals.get("active_focus_preset"):
            self.active_focus_preset = vals["active_focus_preset"]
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
        self.backup_per_project_subfolder = bool(vals["backup_per_project_subfolder"])
        if self.tracker:
            abs_root = os.path.abspath(self.tracker.root_folder)
            proj_ov = vals["project_backup_remote"]
            if proj_ov:
                self.project_backup_remotes[abs_root] = proj_ov
            else:
                self.project_backup_remotes.pop(abs_root, None)
        self.panel_layout = dict(vals["panel_layout"])
        self._apply_enabled_modes(vals["enabled_modes"], save=False)
        self.shortcuts.update(vals["shortcuts"])
        for key, act in self._shortcut_actions.items():
            act.setShortcut(QKeySequence(self.shortcuts.get(key, "")))
        self.act_bkp.setText(f"Backup to Cloud Now\t{self.shortcuts.get('backup_now', '')}")
        self.apply_theme(vals["theme"], save_pref=False)
        self._apply_panel_layout(save=False)
        self._sync_all_block_alignments()
        self.refresh_bottom_bar()
        save_cfg({
            "theme": self.current_theme,
            "book_paragraph_style": self.book_paragraph_style,
            "editor_max_width": self.editor_max_width,
            "show_inline_images": self.show_inline_images,
            "delayed_spellcheck": self.delayed_spellcheck,
            "smart_punctuation": self.smart_punctuation,
            "auto_minor_correct": self.auto_minor_correct,
            "auto_check_updates": self.auto_check_updates,
            "format_bar_minimized": self.format_bar_minimized,
            "format_bar_items": self.format_bar_items,
            "typewriter_mode": self.typewriter_mode,
            "dim_paragraphs": self.dim_paragraphs,
            "calm_focus_bar": self.calm_focus_bar,
            "prompt_breadcrumb_on_close": self.prompt_breadcrumb_on_close,
            "active_focus_preset": self.active_focus_preset,
            "autosave_idle_seconds": self.autosave_idle_seconds,
            "autosave_interval_seconds": self.autosave_interval_seconds,
            "idle_timeout_seconds": self.idle_timeout_seconds,
            "backup_remote": self.backup_remote,
            "backup_on_exit": self.backup_on_exit,
            "backup_per_project_subfolder": self.backup_per_project_subfolder,
            "project_backup_remotes": self.project_backup_remotes,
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

    def _on_wiki_breadcrumb_clicked(self, href):
        if not href or not href.startswith("wikifolder:"):
            return
        from urllib.parse import unquote
        folder = unquote(href[len("wikifolder:"):])
        idx_rel = os.path.join(folder, "index.md")
        if self.tracker and os.path.isfile(os.path.join(self.tracker.root_folder, idx_rel)):
            self._navigate_wiki_page(idx_rel, push_history=True)
            return
        if hasattr(self, "tree_filter_edit"):
            self.tree_filter_edit.setText(os.path.basename(folder))
            self.toggle_left_pane(True)
            self.show_toast(f"Filtered explorer to {folder}")

    def _update_wiki_nav_ui(self):
        if not hasattr(self, "wiki_nav_bar"):
            return
        is_browse = bool(self._read_mode and self.app_mode in ("wiki", "campaign"))
        self.wiki_nav_bar.setVisible(is_browse)
        if not is_browse:
            return
        is_camp = self.app_mode == "campaign"
        if hasattr(self, "wiki_home_btn"):
            self.wiki_home_btn.setVisible(not is_camp)
        if hasattr(self, "gm_player_view_btn"):
            self.gm_player_view_btn.setVisible(is_camp)
        if hasattr(self, "gm_copy_handout_btn"):
            self.gm_copy_handout_btn.setVisible(is_camp)
        self.wiki_back_btn.setEnabled(bool(self._wiki_nav_back))
        self.wiki_fwd_btn.setEnabled(bool(self._wiki_nav_fwd))
        if self.current_rel_path:
            import html as _html
            from urllib.parse import quote
            norm = self.current_rel_path.replace("\\", "/")
            parts = norm.split("/")
            parts[-1] = os.path.splitext(parts[-1])[0]
            crumb = " › ".join(parts)
            stage = self.tracker.get_status(self.current_rel_path) if self.tracker else ""
            t = THEMES.get(self.current_theme, {})
            acc = t.get("accent", "#89b4fa")
            if len(parts) > 1:
                parent_dir = os.path.dirname(norm)
                prefix = _html.escape(" › ".join(parts[:-1]))
                leaf = _html.escape(parts[-1])
                stage_html = f"  [{_html.escape(stage)}]" if stage else ""
                rich = (
                    f"<a href='wikifolder:{quote(parent_dir)}' style='color:{acc}; text-decoration:none;'>"
                    f"{prefix}</a> › {leaf}{stage_html}"
                )
                self.wiki_breadcrumb_lbl.setText(rich)
            else:
                self.wiki_breadcrumb_lbl.setText(f"{crumb}  [{stage}]" if stage else crumb)
            self.wiki_breadcrumb_lbl.setToolTip(self.current_rel_path)
        else:
            self.wiki_breadcrumb_lbl.setText("Select a page to browse")
            self.wiki_breadcrumb_lbl.setToolTip("")

    def _open_first_visible_tree_item(self):
        if not hasattr(self, "tree"):
            return False
        def _walk(item):
            if item.isHidden():
                return None
            rel = item.data(0, Qt.UserRole)
            if rel and item.childCount() == 0:
                return rel
            for i in range(item.childCount()):
                hit = _walk(item.child(i))
                if hit:
                    return hit
            return None
        root = self.tree.invisibleRootItem()
        for i in range(root.childCount()):
            rel = _walk(root.child(i))
            if rel:
                if self.app_mode == "wiki" and self._read_mode:
                    return self._navigate_wiki_page(rel, push_history=True)
                self._open_chapter_rel(rel)
                return True
        return False

    def _show_wiki_outline_menu(self):
        menu = QMenu(self.wiki_outline_btn)
        headings = []
        raw_lines = self.editor.toPlainText().splitlines() if hasattr(self, "editor") else []
        in_code = False
        for line in raw_lines:
            if line.strip().startswith("```"):
                in_code = not in_code
                continue
            if in_code:
                continue
            style, _align, inner, _pre, _suf = parse_block(line)
            if style in ("title", "subtitle", "heading3"):
                lvl = 1 if style == "title" else (2 if style == "subtitle" else 3)
                lbl = strip_inline_markers(inner).strip() or "(Untitled)"
                headings.append((lvl, f"hd-{len(headings)}", lbl[:52]))
        if not headings:
            a = menu.addAction("(No headings in this page)")
            a.setEnabled(False)
        else:
            for lvl, anchor, lbl in headings:
                indent = "" if lvl == 1 else ("  " if lvl == 2 else "    ")
                menu.addAction(f"{indent}{lbl}", lambda checked=False, an=anchor: self.preview_browser.scrollToAnchor(an))
        menu.exec(self.wiki_outline_btn.mapToGlobal(self.wiki_outline_btn.rect().bottomLeft()))

    def _get_wiki_vault_index(self, root):
        """Return (known_pages_set, backlinks_by_target_lower) using mtime/size cache."""
        known_pages = set()
        backlinks_map = {}
        if not root or not os.path.isdir(root):
            return known_pages, backlinks_map
        seen_paths = set()
        wiki_link_re = re.compile(r"\[\[([^\[\]:\n]+)\]\]")
        for dp, dns, fns in os.walk(root):
            dns[:] = sorted([d for d in dns if not d.startswith(".")])
            for fn in sorted(fns):
                if not fn.lower().endswith(".md") or fn.startswith(".") or fn == "worldbuilding_notes.md":
                    continue
                fp = os.path.join(dp, fn)
                seen_paths.add(fp)
                rel = os.path.relpath(fp, root)
                rel_norm = rel.replace("\\", "/").lower()
                stem = os.path.splitext(fn)[0]
                stem_low = stem.lower()
                known_pages.add(rel_norm)
                known_pages.add(rel_norm.removesuffix(".md"))
                known_pages.add(stem_low)
                try:
                    st = os.stat(fp)
                    sig = (st.st_mtime_ns, st.st_size)
                except OSError:
                    continue
                cached = self._wiki_file_cache.get(fp)
                if cached and cached[0] == sig:
                    targets = cached[1]
                else:
                    try:
                        with open(fp, "r", encoding="utf-8", errors="replace") as f:
                            txt = f.read()
                        targets = sorted({
                            m.group(1).strip().replace("\\", "/").lower().removesuffix(".md").rsplit("/", 1)[-1]
                            for m in wiki_link_re.finditer(txt)
                            if m.group(1).strip()
                        })
                    except Exception:
                        targets = []
                    self._wiki_file_cache[fp] = (sig, targets)
                for tgt in targets:
                    backlinks_map.setdefault(tgt, []).append((rel, stem))
        # Prune deleted files
        stale = [p for p in self._wiki_file_cache if p not in seen_paths]
        for p in stale:
            self._wiki_file_cache.pop(p, None)
        return known_pages, backlinks_map

    def _on_preview_link_hovered(self, url):
        sb = self.statusBar() if hasattr(self, "statusBar") else None
        if sb is None:
            return
        raw = url.toString() if hasattr(url, "toString") else str(url or "")
        if not raw:
            sb.clearMessage()
            return
        from urllib.parse import unquote
        if raw.startswith("dice:"):
            from urllib.parse import unquote
            expr = unquote(raw[len("dice:"):])
            try:
                res = roll_dice(expr)
            except ValueError as err:
                self.show_toast(str(err))
                return
            line = f"{res['expr']}  =>  {res['total']}   ({res['detail']})"
            if self.tracker:
                cdata = load_campaign_tools(self.tracker.root_folder)
                log = cdata.setdefault("roll_log", [])
                log.insert(0, line)
                del log[50:]
                save_campaign_tools(self.tracker.root_folder, cdata)
                if self._campaign_tools_dlg is not None and self._campaign_tools_dlg.root_folder == self.tracker.root_folder:
                    self._campaign_tools_dlg.reload_from_disk()
            self.show_toast(f"Rolled {line}")
            return
        if raw.startswith("togglechk:"):
            sb.showMessage("Click to toggle checklist item", 3000)
        elif raw.startswith("#fn-"):
            fid = raw[len("#fn-"):]
            m = re.search(r"^\[\^" + re.escape(fid) + r"\]:\s*(.+)$", self.editor.toPlainText(), re.MULTILINE)
            if m:
                sb.showMessage(f"Footnote [{fid}]: {m.group(1).strip()}", 5000)
            else:
                sb.showMessage(f"Jump to footnote [{fid}]", 3000)
        elif raw.startswith("wikilink:"):
            tgt = unquote(raw[len("wikilink:"):])
            hit = self._resolve_wiki_page_rel(tgt) if self.tracker else None
            if hit:
                sb.showMessage(f"Open wiki page: {hit}", 3000)
            else:
                sb.showMessage(f"Click to create missing page: {tgt}", 3000)
        elif raw.startswith("wikipage:"):
            sb.showMessage(f"Open page: {unquote(raw[len('wikipage:'):])}", 3000)
        elif raw.startswith("wikitag:"):
            sb.showMessage(f"Browse tag: #{unquote(raw[len('wikitag:'):])}", 3000)

    def _navigate_wiki_page(self, rel_p, push_history=True, restore_scroll=False):
        if not self.tracker or not rel_p:
            return False
        full_p = os.path.join(self.tracker.root_folder, rel_p)
        if not os.path.isfile(full_p):
            self.show_toast(f"Page not found: {rel_p}")
            return False
        prev_rel = self.current_rel_path
        if prev_rel and hasattr(self, "preview_browser") and self._read_mode:
            self._wiki_scroll_memory[prev_rel] = self.preview_browser.verticalScrollBar().value()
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
                target_y = self._wiki_scroll_memory.get(rel_p, 0) if restore_scroll else 0
                self.preview_browser.verticalScrollBar().setValue(target_y)
                if restore_scroll and target_y > 0:
                    QTimer.singleShot(0, lambda y=target_y: self.preview_browser.verticalScrollBar().setValue(y))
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
                self._navigate_wiki_page(prev_rel, push_history=False, restore_scroll=True)
                return
        self._update_wiki_nav_ui()

    def _wiki_go_forward(self):
        while self._wiki_nav_fwd:
            nxt_rel = self._wiki_nav_fwd.pop()
            if self.tracker and os.path.isfile(os.path.join(self.tracker.root_folder, nxt_rel)):
                if self.current_rel_path:
                    self._wiki_nav_back.append(self.current_rel_path)
                self._navigate_wiki_page(nxt_rel, push_history=False, restore_scroll=True)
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
        known_pages = None
        backlinks_map = {}
        is_nav_mode = self.app_mode in ("wiki", "campaign")
        if is_nav_mode and self.tracker:
            known_pages, backlinks_map = self._get_wiki_vault_index(root)
        if self.app_mode == "campaign" and getattr(self, "_player_view_mode", False):
            raw_text = strip_gm_blocks(raw_text)
        html_doc = render_markdown_preview_html(
            raw_text,
            root_folder=base_dir or root,
            theme=t,
            existing_pages=known_pages,
            include_toc=is_nav_mode,
            enable_dice_links=(self.app_mode == "campaign"),
        )
        if is_nav_mode and self.tracker and self.current_rel_path:
            import html as _html
            from urllib.parse import quote
            tags = sorted({m.group(1).lower() for m in re.finditer(r"(?:^|\s)#([A-Za-z][A-Za-z0-9_-]{1,32})", raw_text)})
            stem = os.path.splitext(os.path.basename(self.current_rel_path))[0]
            cur_norm = self.current_rel_path.replace("\\", "/").lower()
            backlinks = [
                (rel, lbl)
                for rel, lbl in backlinks_map.get(stem.lower(), [])
                if rel.replace("\\", "/").lower() != cur_norm
            ]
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
        if self.app_mode in ("wiki", "campaign"):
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
        if raw.startswith("dice:"):
            from urllib.parse import unquote
            expr = unquote(raw[len("dice:"):])
            try:
                res = roll_dice(expr)
            except ValueError as err:
                self.show_toast(str(err))
                return
            line = f"{res['expr']}  =>  {res['total']}   ({res['detail']})"
            if self.tracker:
                cdata = load_campaign_tools(self.tracker.root_folder)
                log = cdata.setdefault("roll_log", [])
                log.insert(0, line)
                del log[50:]
                save_campaign_tools(self.tracker.root_folder, cdata)
                if self._campaign_tools_dlg is not None and self._campaign_tools_dlg.root_folder == self.tracker.root_folder:
                    self._campaign_tools_dlg.reload_from_disk()
            self.show_toast(f"Rolled {line}")
            return
        if raw.startswith("togglechk:"):
            try:
                line_idx = int(raw[len("togglechk:"):])
            except ValueError:
                return
            lines = self.editor.toPlainText().splitlines()
            if 0 <= line_idx < len(lines):
                ln = lines[line_idx]
                m = re.match(r"^(\s*[-*+]\s+\[)( |x|X)(\]\s+.*)$", ln)
                if m:
                    new_mark = " " if m.group(2).lower() == "x" else "x"
                    lines[line_idx] = f"{m.group(1)}{new_mark}{m.group(3)}"
                    sb = self.preview_browser.verticalScrollBar()
                    scroll_pos = sb.value()
                    self._loading = True
                    self.editor.setPlainText("\n".join(lines))
                    self._loading = False
                    self.is_dirty = True
                    self.save_current_chapter()
                    self._refresh_read_preview()
                    sb.setValue(scroll_pos)
            return
        if raw.startswith("wikipage:"):
            from urllib.parse import unquote
            rel = unquote(raw[len("wikipage:"):])
            self._navigate_wiki_page(rel, push_history=True)
        elif raw.startswith("wikitag:"):
            self.open_backlinks_tags_dialog()
        elif raw.startswith("wikilink:"):
            from urllib.parse import unquote
            target = unquote(raw[len("wikilink:"):])
            if self.app_mode in ("wiki", "campaign") and self._read_mode:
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
        if checked and getattr(self, "_continuous_mode", False):
            self.toggle_continuous_mode(False)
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

    def _sync_continuous_checks(self, enabled):
        if hasattr(self, "continuous_btn"):
            self.continuous_btn.blockSignals(True)
            self.continuous_btn.setChecked(bool(enabled))
            self.continuous_btn.blockSignals(False)
        if hasattr(self, "continuous_act"):
            self.continuous_act.blockSignals(True)
            self.continuous_act.setChecked(bool(enabled))
            self.continuous_act.blockSignals(False)

    def toggle_continuous_mode(self, checked, folder=None):
        want_on = bool(checked)
        if want_on and self._corkboard_mode:
            self.toggle_corkboard_mode(False)
        if want_on and self.tracker:
            self.save_current_chapter(leaving=True)
            self.save_chapter_note()
            self._continuous_mode = True
            self._sync_continuous_checks(True)
            init_folder = folder
            if init_folder is None:
                init_folder = os.path.dirname(self.current_rel_path).replace("\\", "/") if self.current_rel_path else ""
                if init_folder == ".":
                    init_folder = ""
            ed_font = self.editor.font() if hasattr(self, "editor") else None
            self.continuous_widget.load_project(
                self.tracker,
                theme=THEMES[self.current_theme],
                app_mode=self.app_mode,
                folder=init_folder,
                editor_font=ed_font,
                spellcheck_enabled=bool(getattr(self, "spellcheck_enabled", True)),
                session_passphrases=self._session_passphrases,
                inline_images_enabled=self.show_inline_images,
            )
            self.center_stack.setCurrentWidget(self.continuous_widget)
            if self.current_rel_path:
                target = self.current_rel_path
                QTimer.singleShot(0, lambda rp=target: self._continuous_mode and self.continuous_widget.scroll_to_rel(rp))
        else:
            prev_rel = self.current_rel_path
            if getattr(self, "_continuous_mode", False) and hasattr(self, "continuous_widget"):
                self.continuous_widget.save_all()
            self._continuous_mode = False
            self._sync_continuous_checks(False)
            self.center_stack.setCurrentWidget(self.editor_splitter)
            if prev_rel and self.tracker:
                self.save_chapter_note()
                # Clear current_rel_path so _open_chapter_rel won't overwrite fresh disk edits with stale single-editor text
                self.current_rel_path = None
                self.current_full_path = None
                self._open_chapter_rel(prev_rel)

    def _open_solo_from_continuous(self, rel_p):
        if getattr(self, "_continuous_mode", False) and hasattr(self, "continuous_widget"):
            self.continuous_widget.save_all()
        self.save_chapter_note()
        self._continuous_mode = False
        self._sync_continuous_checks(False)
        self.center_stack.setCurrentWidget(self.editor_splitter)
        self.current_rel_path = None
        self.current_full_path = None
        self._open_chapter_rel(rel_p)

    def _on_continuous_section_focused(self, rel_p):
        if not self.tracker or not rel_p:
            return
        if rel_p != self.current_rel_path:
            self.save_chapter_note()
            self.current_rel_path = rel_p
            self.current_full_path = os.path.join(self.tracker.root_folder, rel_p)
            self._load_chapter_note()
            if self.app_mode == "uni":
                self._load_uni_assignment_notes()
            self.update_banner()
            self.refresh_bottom_bar()

    def _on_continuous_external_conflict(self, rel_p):
        self.show_toast(
            f"{os.path.basename(rel_p)} also changed outside Quire. That version was kept as a snapshot.",
            duration_ms=9000,
        )

    def _on_continuous_section_saved(self, rel_p, wc):
        self.last_saved_str = datetime.datetime.now().strftime("%H:%M:%S")
        self._update_tree_row_words(rel_p, wc)
        self.refresh_bottom_bar()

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

    def show_whats_changed_dialog(self):
        WhatsChangedDialog(self, self.build_info.get("version", "0.0.0")).exec()


    def _on_fmt_min_btn_clicked(self):
        if self.format_bar_minimized:
            self.set_format_bar_minimized(False)
        else:
            self.set_format_bar_minimized(True)


    def eventFilter(self, obj, event):
        if obj is getattr(self, "stats_label", None) and event.type() == QEvent.MouseButtonRelease:
            if event.button() == Qt.LeftButton:
                self._show_bottom_stats_menu()
                return True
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
        if hasattr(self, "preview_browser") and obj in (self.preview_browser, self.preview_browser.viewport()) and event.type() == QEvent.MouseButtonRelease:
            if self.app_mode in ("wiki", "campaign") and self._read_mode:
                if event.button() == Qt.BackButton:
                    self._wiki_go_back()
                    return True
                if event.button() == Qt.ForwardButton:
                    self._wiki_go_forward()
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
        if event.type() == QEvent.KeyPress and getattr(self, "find_bar", None) and self.find_bar.isVisible():
            if obj is self.doc_find_edit:
                if event.key() in (Qt.Key_Return, Qt.Key_Enter):
                    self.find_in_doc(forward=not bool(event.modifiers() & Qt.ShiftModifier))
                    return True
                if event.key() == Qt.Key_Down:
                    self.find_in_doc(forward=True)
                    return True
                if event.key() == Qt.Key_Up:
                    self.find_in_doc(forward=False)
                    return True
            if event.key() == Qt.Key_F3:
                self.find_in_doc(forward=not bool(event.modifiers() & Qt.ShiftModifier))
                return True
            if event.key() == Qt.Key_Escape and obj in (self.doc_find_edit, self.doc_repl_edit):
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
        elif event.type() == QEvent.ActivationChange and self.isActiveWindow():
            self._check_external_file_change(before_save=False)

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
            "panel_layout": self.panel_layout,
            "show_timeline_dock": self._show_timeline_dock,
            "show_left_pane": self._show_left_pane,
            "show_notes_pane": (
                self._read_mode_saved_notes_visible
                if self._read_mode_saved_notes_visible is not None
                else self._show_notes_pane
            ),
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
            QMessageBox.information(self, "Chapter Length Balance", "Open a project folder first.")
            return
        theme = THEMES.get(self.current_theme, {})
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
        theme = THEMES.get(self.current_theme, {})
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
            if sys.platform == "darwin":
                hint = "Built-in macOS 'say' command was not found."
            elif sys.platform.startswith("win"):
                hint = "PowerShell with System.Speech is required on Windows for Read Aloud."
            else:
                hint = "Install a local Linux TTS tool (spd-say / speech-dispatcher or espeak-ng) to use Read Aloud."
            QMessageBox.information(self, "Read Aloud Unavailable", hint)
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
        if self._continuous_mode:
            self.toggle_continuous_mode(False)
        if not self.current_rel_path or self._check_external_file_change(before_save=True):
            self.show_toast("Not encrypted: choose which version to keep first")
            return
        prev_pw = self._session_passphrases.get(self.current_rel_path)
        self._session_passphrases[self.current_rel_path] = pw1
        try:
            self.save_current_chapter(show_toast_msg=True, force=True)
        except OSError as err:
            if prev_pw:
                self._session_passphrases[self.current_rel_path] = prev_pw
            else:
                self._session_passphrases.pop(self.current_rel_path, None)
            QMessageBox.warning(self, "Encryption Failed", str(err))
            return
        # Offer to remove older plaintext snapshots so no unencrypted copy stays on disk
        safe_name = self.current_rel_path.replace("/", "__").replace(chr(92), "__")
        snap_dir = os.path.join(self.tracker.root_folder, ".snapshots", safe_name)
        if os.path.isdir(snap_dir):
            snaps = [
                fn for fn in os.listdir(snap_dir)
                if fn.lower().endswith(".md") and not is_encrypted_text(read_text_file(os.path.join(snap_dir, fn)))
            ]
            if snaps:
                ans = QMessageBox.question(
                    self, "Delete Plaintext Snapshots?",
                    f"Found {len(snaps)} older unencrypted snapshot(s) for '{os.path.basename(self.current_rel_path)}'.\n\nDelete them so no plaintext copy remains in .snapshots/?",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes,
                )
                if ans == QMessageBox.Yes:
                    for fn in snaps:
                        os.remove(os.path.join(snap_dir, fn))
        self.show_toast(f"Encrypted {os.path.basename(self.current_rel_path)}")

    def remove_current_file_encryption(self):
        if not self.tracker or not self.current_rel_path:
            return
        if self.current_rel_path not in self._session_passphrases:
            QMessageBox.information(self, "Not Encrypted", "Current file is not locked/encrypted in this session.")
            return
        if self._continuous_mode:
            self.toggle_continuous_mode(False)
        if self._check_external_file_change(before_save=True):
            self.show_toast("Still encrypted: choose which version to keep first")
            return
        self._session_passphrases.pop(self.current_rel_path, None)
        self.save_current_chapter(show_toast_msg=True, force=True)
        self.show_toast(f"Removed encryption from {os.path.basename(self.current_rel_path)}")

    def lock_all_unlocked_files(self):
        if not any(self._passphrases_by_root.values()) and not self._session_passphrases:
            return
        self.save_current_chapter(leaving=True)
        if self.current_rel_path in self._session_passphrases:
            self._clear_active_editor()
        self._forget_passphrases()
        if self._continuous_mode:
            self.continuous_widget.reload()
        self.show_toast("Locked all encrypted files")

    def _forget_passphrases(self):
        for entries in self._passphrases_by_root.values():
            entries.clear()
        self._session_passphrases.clear()

    def open_git_checkpoints_dialog(self):
        if not self.tracker:
            return
        self.save_current_chapter()
        def _after_restore(rel_p):
            if rel_p == self.current_rel_path:
                if self._continuous_mode:
                    self.continuous_widget.refresh_external()
                else:
                    self._open_chapter_rel(rel_p)
            self.reload_tree()
        dlg = GitCheckpointsDialog(self, self.tracker.root_folder, current_rel=self.current_rel_path, on_changed=_after_restore)
        dlg.exec()

    def closeEvent(self, event):
        if hasattr(self, "_tts") and self._tts is not None:
            self._tts.stop()
        try:
            self.save_current_chapter(leaving=True)
            self.save_notes()
        except OSError as err:
            QMessageBox.warning(self, "Couldn't Save", f"Quire stayed open because saving failed:\n\n{err}")
            event.ignore()
            return
        if self.tracker and self.current_rel_path and self.prompt_breadcrumb_on_close and self.isVisible():
            self._prompt_breadcrumb_for_rel(
                self.current_rel_path, self.editor.toPlainText(), self.editor.textCursor().blockNumber() + 1,
            )
        if self.spotify_bar is not None:
            self.spotify_bar.shutdown()
        self._closing = True
        self._save_window_state()
        self.hide()
        QApplication.processEvents()
        if self.tracker and self.current_rel_path:
            cur_exit = self.editor.textCursor()
            save_local_cursor_pos(
                self.tracker.root_folder,
                self.current_rel_path,
                cur_exit.blockNumber() + 1,
                cur_exit.positionInBlock(),
                self.editor.verticalScrollBar().value(),
            )
        # Only after the final save, which needs them to keep locked files locked
        self._forget_passphrases()
        self._save_last_session()
        if self._ipc_server is not None:
            self._ipc_server.stop()
        self._capture_active_tab_state()
        self._persist_workspace_tabs()
        if self.tracker:
            self.tracker.flush_time()
        self._finish_background_work()
        if self._companion_win is not None:
            self._companion_win._closing_for_app_exit = True
            self._save_companion_geometry()
            self._companion_win.close()
        if self._sardinia_map_dlg is not None:
            self._sardinia_map_dlg.close()
        event.accept()

    def _get_current_unchecked_chunks(self):
        if not self.tracker or not self.current_rel_path:
            return []
        notes_txt = ""
        if self.app_mode == "uni" and "general" in self.note_editors:
            notes_txt = self.note_editors["general"].toPlainText()
        elif hasattr(self, "chapter_note_editor"):
            notes_txt = self.chapter_note_editor.toPlainText()
        return parse_unchecked_chunks(notes_txt)

    def _refresh_reentry_banner(self, rel_p, content, saved_line=1):
        if not hasattr(self, "reentry_banner") or not self.tracker or not rel_p:
            return
        bc = get_file_breadcrumb(self.tracker.root_folder, rel_p)
        unchecked = self._get_current_unchecked_chunks()
        next_step = (bc.get("next_step", "") if bc else "") or (unchecked[0] if unchecked else "")
        when_where = bc.get("when_where", "") if bc else ""
        if not next_step and saved_line <= 1:
            self.reentry_banner.setVisible(False)
            return
        ctx_lines, speaker, _sug = extract_reentry_context(content, saved_line)
        self.reentry_banner.set_content(next_step, context_lines=ctx_lines, speaker=speaker, when_where=when_where)

    def _jump_to_reentry_cursor(self):
        if not self.tracker or not self.current_rel_path:
            return
        cur_info = get_local_cursor_pos(self.tracker.root_folder, self.current_rel_path)
        doc = self.editor.document()
        if cur_info:
            b_idx = max(0, min(max(0, doc.blockCount() - 1), cur_info["line"] - 1))
            blk = doc.findBlockByNumber(b_idx)
            if blk.isValid():
                cur = QTextCursor(blk)
                c_off = max(0, min(len(blk.text()), cur_info["col"]))
                if c_off > 0:
                    cur.movePosition(QTextCursor.Right, QTextCursor.MoveAnchor, c_off)
                self.editor.setTextCursor(cur)
        else:
            cur = self.editor.textCursor()
            cur.movePosition(QTextCursor.End)
            self.editor.setTextCursor(cur)
        if self.typewriter_mode:
            self._apply_typewriter_scroll()
        else:
            self.editor.ensureCursorVisible()
        self.editor.setFocus()
        self.reentry_banner.setVisible(False)

    def _prompt_breadcrumb_for_rel(self, rel_p, content, line_num):
        if not self.tracker or not rel_p:
            return False
        existing = get_file_breadcrumb(self.tracker.root_folder, rel_p) or {}
        _ctx, _spk, suggestion = extract_reentry_context(content, line_num)
        dlg = QuickBreadcrumbDialog(
            initial_next=existing.get("next_step") or suggestion,
            initial_when=existing.get("when_where", ""),
            parent=self,
        )
        if dlg.exec() == QDialog.Accepted:
            ns, ww = dlg.values()
            save_file_breadcrumb(self.tracker.root_folder, rel_p, ns, ww)
            if rel_p == self.current_rel_path:
                self._refresh_reentry_banner(rel_p, content, saved_line=line_num)
            return True
        return False

    def prompt_next_step_breadcrumb(self):
        if not self.tracker or not self.current_rel_path:
            QMessageBox.information(self, "Next Tiny Step", "Open a document first.")
            return
        cur = self.editor.textCursor()
        if self._prompt_breadcrumb_for_rel(self.current_rel_path, self.editor.toPlainText(), cur.blockNumber() + 1):
            self.show_toast("Next step saved")

    def _stop_mid_sentence_breadcrumb(self):
        if not self.tracker or not self.current_rel_path:
            return
        cur = self.editor.textCursor()
        line_num = cur.blockNumber() + 1
        save_local_cursor_pos(
            self.tracker.root_folder,
            self.current_rel_path,
            line_num,
            cur.positionInBlock(),
            self.editor.verticalScrollBar().value(),
        )
        if self._prompt_breadcrumb_for_rel(self.current_rel_path, self.editor.toPlainText(), line_num):
            self.show_toast("Mid-sentence bookmark saved")

    def open_parking_lot_capture(self):
        if not self.tracker:
            QMessageBox.information(self, "Parking Lot", "Open a project folder first.")
            return
        dlg = ParkingLotDialog(self)
        if dlg.exec() == QDialog.Accepted and dlg.get_text():
            if append_parking_lot_item(self.tracker.root_folder, dlg.get_text()):
                if self.tracker.sprint_active or self._sprint_pending_finish or self._sprint_banner_active:
                    self._sprint_parked_count += 1
                    if self._sprint_banner_active:
                        self._update_sprint_banner_text()
                self.show_toast("Parked for later")
        self.editor.setFocus()

    def open_parking_lot_triage(self):
        if not self.tracker:
            QMessageBox.information(self, "Parking Lot", "Open a project folder first.")
            return
        ParkingLotTriageDialog(self.tracker.root_folder, self).exec()

    def insert_lookup_marker(self):
        if not self.tracker or not self.current_rel_path:
            return
        cur = self.editor.textCursor()
        sel = cur.selectedText()
        if sel:
            cur.insertText(f"[[LOOKUP: {sel}]]")
        else:
            pos = cur.position()
            cur.insertText("[[LOOKUP: ]]")
            cur.setPosition(pos + len("[[LOOKUP: "))
            self.editor.setTextCursor(cur)
        self.editor.setFocus()

    def open_resolve_lookups_dialog(self):
        if not self.tracker:
            QMessageBox.information(self, "Resolve Lookups", "Open a project folder first.")
            return
        overrides = {}
        if self.current_rel_path:
            overrides[self.current_rel_path.replace("\\", "/")] = self.editor.toPlainText()
        entries = scan_lookup_markers(self.tracker.root_folder, override_texts=overrides)
        dlg = ResolveLookupsDialog(entries, self)
        dlg.jump_requested.connect(lambda rel, ln: self._open_chapter_rel(rel, restore_line=ln))
        dlg.resolve_requested.connect(self._remove_lookup_marker)
        dlg.exec()

    def _remove_lookup_marker(self, rel, line_num, raw_marker):
        if not self.tracker:
            return
        norm_cur = (self.current_rel_path or "").replace("\\", "/")
        if rel == norm_cur:
            doc = self.editor.document()
            blk = doc.findBlockByNumber(max(0, line_num - 1))
            if blk.isValid() and raw_marker in blk.text():
                new_txt = blk.text().replace(raw_marker, "", 1).replace("  ", " ")
                cur = QTextCursor(blk)
                cur.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
                cur.insertText(new_txt)
                self.save_current_chapter()
            return
        fp = os.path.join(self.tracker.root_folder, rel)
        if not os.path.isfile(fp):
            return
        with open(fp, "r", encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines(keepends=True)
        idx = line_num - 1
        if 0 <= idx < len(lines) and raw_marker in lines[idx]:
            lines[idx] = lines[idx].replace(raw_marker, "", 1).replace("  ", " ")
            atomic_write_text(fp, "".join(lines))

    def generate_uni_essay_chunks(self):
        if not self.tracker or not self.current_rel_path:
            QMessageBox.information(self, "Essay Micro-Chunks", "Select an essay or section first.")
            return
        cap = self.tracker.get_word_cap(self.current_rel_path) or 1500
        block = generate_essay_chunks(cap)
        if self.app_mode == "uni" and "general" in self.note_editors:
            te = self.note_editors["general"]
            cur_txt = te.toPlainText().rstrip()
            te.setPlainText((cur_txt + "\n\n" + block) if cur_txt else block)
            self.save_notes()
        else:
            te = self.chapter_note_editor
            cur_txt = te.toPlainText().rstrip()
            te.setPlainText((cur_txt + "\n\n" + block) if cur_txt else block)
            self.save_chapter_note()
        self._refresh_reentry_banner(self.current_rel_path, self.editor.toPlainText(), self.editor.textCursor().blockNumber() + 1)
        self.refresh_bottom_bar()
        self.show_toast("Essay micro-chunks added to notes")

    def handle_ipc_open_request(self, payload):
        if not isinstance(payload, dict):
            return
        folder = str(payload.get("folder", "") or "")
        open_p = str(payload.get("open", "") or "")
        line_n = int(payload.get("line", 0) or 0)
        if folder and os.path.isdir(folder):
            if not self.tracker or os.path.realpath(self.tracker.root_folder) != os.path.realpath(folder):
                self.open_project(folder)
        if open_p:
            if os.path.isabs(open_p) and self.tracker:
                try:
                    rel = os.path.relpath(open_p, self.tracker.root_folder)
                except ValueError:
                    rel = open_p
            else:
                rel = open_p
            self._open_chapter_rel(rel, restore_line=max(0, line_n))
        self.showNormal()
        self.raise_()
        self.activateWindow()

if __name__ == "__main__":
    if "--smoke-test" in sys.argv[1:]:
        import checker as _checker
        import continuous_view as _continuous_view
        import corkboard_view as _corkboard_view
        import dialogs as _dialogs
        import editor_helpers as _editor_helpers
        import exporter as _exporter
        import feature_pack as _feature_pack
        import flowchart_svg as _flowchart_svg
        import focus_tools as _focus_tools
        import help_guide as _help_guide
        import inline_images as _inline_images
        import panel_layout as _panel_layout
        import workspace_tabs as _workspace_tabs
        import modes as _modes
        import project_tree as _project_tree
        import updater as _updater
        if not IS_PUBLIC:
            import spotify_bar as _spotify_bar
        _app = QApplication(sys.argv[:1])
        print("Quire smoke test OK")
        sys.exit(0)
    # Parse optional `--open <path> --line <N>` and initial folder
    cli_folder = None
    cli_open = ""
    cli_line = 0
    _args = sys.argv[1:]
    _i = 0
    while _i < len(_args):
        _a = _args[_i]
        if _a == "--open" and _i + 1 < len(_args):
            cli_open = _args[_i + 1]
            _i += 2
            continue
        if _a == "--line" and _i + 1 < len(_args):
            try:
                cli_line = max(0, int(_args[_i + 1]))
            except ValueError:
                cli_line = 0
            _i += 2
            continue
        if not _a.startswith("-") and cli_folder is None:
            cli_folder = _a
        _i += 1
    install_crash_logger()
    app = QApplication(sys.argv)
    app.setDesktopFileName(PROFILE["desktop_id"])
    # Single-instance guard: forward deep-links to an already-running window
    if send_to_running_instance({"folder": cli_folder or "", "open": cli_open, "line": cli_line}):
        sys.exit(0)
    icon = _load_app_icon()
    if not icon.isNull():
        app.setWindowIcon(icon)
    win = QuireWindow(cli_folder)
    win._ipc_server = SingleInstanceServer(parent=win)
    win._ipc_server.open_requested.connect(win.handle_ipc_open_request)
    win._ipc_server.start()
    if cli_open:
        win.handle_ipc_open_request({"folder": cli_folder or "", "open": cli_open, "line": cli_line})
    if not icon.isNull():
        win.setWindowIcon(icon)
    win.show_with_saved_state()
    sys.exit(app.exec())


ScriptoriumWindow = QuireWindow
