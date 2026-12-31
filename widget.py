import json
import os
import subprocess
import sys
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget
)
from edition import IS_PUBLIC, PROFILE, atomic_write_json, get_config_file_path, migrate_legacy_config_file, subprocess_kwargs
from tracker import ProjectTracker, format_duration
from themes import THEMES

CFG_PATH = get_config_file_path(PROFILE["cfg_filename"])

class StatsWidget(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{PROFILE['app_name']} Stats Widget")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnBottomHint)
        self.setFixedWidth(310)
        self._drag_pos = None
        self._pos_save_timer = QTimer(self)
        self._pos_save_timer.setSingleShot(True)
        self._pos_save_timer.setInterval(400)
        self._pos_save_timer.timeout.connect(self._save_pos)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)

        hdr = QHBoxLayout()
        self.title_lbl = QLabel(PROFILE["widget_header"])
        self.title_lbl.setFont(QFont("Sans", 10, QFont.Bold))
        hdr.addWidget(self.title_lbl)
        hdr.addStretch()

        self.open_btn = QPushButton("Open")
        self.open_btn.setFixedHeight(22)
        self.open_btn.clicked.connect(self.launch_app)
        hdr.addWidget(self.open_btn)

        self.close_btn = QPushButton("×")
        self.close_btn.setFixedSize(22, 22)
        self.close_btn.clicked.connect(self.close)
        hdr.addWidget(self.close_btn)
        layout.addLayout(hdr)

        self.proj_lbl = QLabel("Loading project...")
        self.proj_lbl.setFont(QFont("Sans", 11, QFont.Bold))
        layout.addWidget(self.proj_lbl)

        self.today_lbl = QLabel("Today: 0 / 500 words")
        self.today_bar = QProgressBar()
        self.today_bar.setTextVisible(False)
        self.today_bar.setFixedHeight(7)
        layout.addWidget(self.today_lbl)
        layout.addWidget(self.today_bar)

        self.time_lbl = QLabel("Active Time: 0m / 45m")
        self.time_bar = QProgressBar()
        self.time_bar.setTextVisible(False)
        self.time_bar.setFixedHeight(7)
        layout.addWidget(self.time_lbl)
        layout.addWidget(self.time_bar)

        self.book_lbl = QLabel("Book: 0 / 100,000 (0.0%)")
        self.book_bar = QProgressBar()
        self.book_bar.setTextVisible(False)
        self.book_bar.setFixedHeight(7)
        layout.addWidget(self.book_lbl)
        layout.addWidget(self.book_bar)

        self.meta_lbl = QLabel("Week: 0 / 2,500")
        self.meta_lbl.setFont(QFont("Sans", 9))
        layout.addWidget(self.meta_lbl)

        self._active_breadcrumb = None
        self.cue_btn = None
        if not IS_PUBLIC:
            self.cue_btn = QPushButton("")
            self.cue_btn.setFlat(True)
            self.cue_btn.setCursor(Qt.PointingHandCursor)
            self.cue_btn.setStyleSheet("text-align: left; font-size: 9pt; padding: 2px 4px;")
            self.cue_btn.setVisible(False)
            self.cue_btn.clicked.connect(lambda: self.launch_app(use_breadcrumb=True))
            layout.addWidget(self.cue_btn)

        cfg = self._load_cfg()
        if "widget_x" in cfg and "widget_y" in cfg:
            self.move(int(cfg["widget_x"]), int(cfg["widget_y"]))

        self.refresh_stats()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh_stats)
        self.timer.start(5000)

    def _load_cfg(self):
        migrate_legacy_config_file(CFG_PATH, PROFILE["legacy_cfg_filename"])
        if os.path.exists(CFG_PATH):
            try:
                with open(CFG_PATH, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {}

    def _save_pos(self):
        cfg = self._load_cfg()
        cfg["widget_x"] = self.x()
        cfg["widget_y"] = self.y()
        atomic_write_json(CFG_PATH, cfg, indent=2)

    def apply_theme(self, theme_name):
        t = THEMES.get(theme_name) or next(iter(THEMES.values()))
        bg = t.get("bg_panel", t.get("bg_main", "#1e1e2e"))
        fg = t.get("text", "#cdd6f4")
        acc = t.get("accent", "#89b4fa")
        brd = t.get("border", "#313244")
        css = (
            f"QWidget {{ background-color: {bg}; color: {fg}; border: 1px solid {brd}; border-radius: 10px; }}"
            f"QLabel {{ border: none; }}"
            f"QPushButton {{ background: {acc}; color: {bg}; border: none; border-radius: 5px; padding: 2px 8px; font-weight: bold; }}"
            f"QProgressBar {{ background: {brd}; border: none; border-radius: 3px; }}"
            f"QProgressBar::chunk {{ background: {acc}; border-radius: 3px; }}"
        )
        self.setStyleSheet(css)

    def refresh_stats(self):
        cfg = self._load_cfg()
        self.apply_theme(cfg.get("theme", "Catppuccin Mocha (Dark)"))
        folder = cfg.get("book_folder") or cfg.get("last_folder", "")
        if not folder or not os.path.isdir(folder):
            self.proj_lbl.setText("No active book folder")
            return
        self.proj_lbl.setText(os.path.basename(os.path.abspath(folder)))
        try:
            tr = ProjectTracker(folder)
            s = tr.get_summary_stats()
            dg = max(1, s["daily_goal"])
            self.today_lbl.setText(f"Today: {s['today_words']:,} / {s['daily_goal']:,} words")
            self.today_bar.setValue(min(100, int((s["today_words"] / dg) * 100)))

            tg_secs = max(1, s["daily_time_goal_mins"] * 60)
            self.time_lbl.setText(f"Active Time: {format_duration(s['today_secs'])} / {s['daily_time_goal_mins']}m")
            self.time_bar.setValue(min(100, int((s["today_secs"] / tg_secs) * 100)))

            self.book_lbl.setText(f"Book: {s['book_total']:,} / {s['book_goal']:,} ({s['book_pct']:.1f}%)")
            self.book_bar.setValue(min(100, int(s["book_pct"])))

            est = f"  •  Est: {s['est_date_actual']}" if s.get("est_date_actual") else ""
            self.meta_lbl.setText(f"Week: {s['week_words']:,} / {s['weekly_goal']:,}{est}")
            if self.cue_btn is not None:
                from focus_tools import get_active_project_breadcrumb
                bc = get_active_project_breadcrumb(folder)
                self._active_breadcrumb = {"folder": folder, **bc} if bc else None
                if bc:
                    tip = bc.get("when_where", "")
                    txt = f"Next: {bc['next_step']}"
                    self.cue_btn.setText(txt[:48] + ("…" if len(txt) > 48 else ""))
                    self.cue_btn.setToolTip(f"{txt}\nCue: {tip}" if tip else txt)
                    self.cue_btn.setVisible(True)
                else:
                    self.cue_btn.setVisible(False)
        except Exception as e:
            self.meta_lbl.setText(str(e)[:45])

    def launch_app(self, use_breadcrumb=False):
        base = os.path.dirname(os.path.abspath(sys.argv[0]))
        bin_name = PROFILE["binary_name"] + (".exe" if sys.platform.startswith("win") else "")
        bundled = os.path.join(base, bin_name)
        cmd = [bundled] if os.path.isfile(bundled) else [
            sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "main.py")
        ]
        if use_breadcrumb and self._active_breadcrumb:
            cmd.extend([
                self._active_breadcrumb["folder"],
                "--open", self._active_breadcrumb["rel_path"],
                "--line", str(int(self._active_breadcrumb.get("line", 1) or 1)),
            ])
        subprocess.Popen(cmd, **subprocess_kwargs())

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            wh = self.windowHandle()
            if wh and wh.startSystemMove():
                return
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if self._drag_pos and (event.buttons() & Qt.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_pos)

    def moveEvent(self, event):
        super().moveEvent(event)
        if hasattr(self, "_pos_save_timer"):
            self._pos_save_timer.start()

    def mouseReleaseEvent(self, event):
        self._drag_pos = None
        self._save_pos()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    _base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    _icon_p = os.path.join(_base, "assets", PROFILE["icon_filename"])
    if not os.path.exists(_icon_p):
        _icon_p = os.path.join(_base, "assets", "quire.svg")
    if os.path.exists(_icon_p):
        app.setWindowIcon(QIcon(_icon_p))
    w = StatsWidget()
    w.show()
    sys.exit(app.exec())
