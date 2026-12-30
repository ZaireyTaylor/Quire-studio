import datetime
import os
import platform
import re
import sys
import threading
import traceback
from urllib.parse import urlencode

import PySide6
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QPushButton, QTextEdit, QVBoxLayout,
)

from edition import PROFILE, atomic_write_text, get_config_file_path

_CRASH_LOGGER_INSTALLED = False
_ORIG_SYS_EXCEPTHOOK = None
_ORIG_THREAD_EXCEPTHOOK = None

_BUG_CATEGORIES = (
    "Bug / Crash",
    "Spellchecker / Editor",
    "Export / Formatting",
    "UI / Panels / Multi-Monitor",
    "Cloud Sync / Backup",
    "Feature Request / Other",
)


def get_crash_log_path():
    return get_config_file_path(PROFILE["crash_log_filename"])


def get_local_bug_log_path():
    return get_config_file_path(PROFILE["local_bug_log_filename"])


def _sanitize_paths(text):
    if not text:
        return ""
    out = text
    home = os.path.expanduser("~")
    if home and home != "~":
        out = out.replace(home, "~")
        out = out.replace(home.replace("\\", "/"), "~")
        out = out.replace(home.replace("/", "\\"), "~")
    out = re.sub(r"[A-Za-z]:\\Users\\[^\\\s\"']+", "~", out)
    out = re.sub(r"[A-Za-z]:/Users/[^/\s\"']+", "~", out)
    out = re.sub(r"/Users/[^/\s\"']+", "~", out)
    out = re.sub(r"/home/[^/\s\"']+", "~", out)
    return out


def _append_crash_entry(entry_text, log_path=None, max_lines=300):
    target = log_path or get_crash_log_path()
    existing = ""
    if os.path.exists(target):
        try:
            with open(target, "r", encoding="utf-8", errors="replace") as f:
                existing = f.read()
        except OSError:
            existing = ""
    combined = (existing.rstrip("\n") + "\n\n" + _sanitize_paths(entry_text).strip("\n") + "\n").lstrip("\n")
    lines = combined.splitlines()
    if len(lines) > max_lines:
        lines = lines[-max_lines:]
    try:
        atomic_write_text(target, "\n".join(lines) + "\n")
    except OSError:
        pass


def install_crash_logger(log_path=None):
    """Install sys.excepthook and threading.excepthook to record sanitized tracebacks locally."""
    global _CRASH_LOGGER_INSTALLED, _ORIG_SYS_EXCEPTHOOK, _ORIG_THREAD_EXCEPTHOOK
    if _CRASH_LOGGER_INSTALLED and log_path is None:
        return
    if _ORIG_SYS_EXCEPTHOOK is None:
        _ORIG_SYS_EXCEPTHOOK = sys.excepthook
    if _ORIG_THREAD_EXCEPTHOOK is None:
        _ORIG_THREAD_EXCEPTHOOK = threading.excepthook

    target_log = log_path or get_crash_log_path()

    def _sys_hook(exc_type, exc_value, exc_tb):
        ts = datetime.datetime.now().isoformat(timespec="seconds")
        tb = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        _append_crash_entry(f"=== Unhandled Exception ({ts}) ===\n{tb}", log_path=target_log)
        if _ORIG_SYS_EXCEPTHOOK is not None:
            _ORIG_SYS_EXCEPTHOOK(exc_type, exc_value, exc_tb)

    def _thread_hook(args):
        ts = datetime.datetime.now().isoformat(timespec="seconds")
        tname = getattr(args.thread, "name", "thread")
        tb = "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))
        _append_crash_entry(f"=== Thread Exception [{tname}] ({ts}) ===\n{tb}", log_path=target_log)
        if _ORIG_THREAD_EXCEPTHOOK is not None:
            _ORIG_THREAD_EXCEPTHOOK(args)

    sys.excepthook = _sys_hook
    threading.excepthook = _thread_hook
    if log_path is None:
        _CRASH_LOGGER_INSTALLED = True


def read_recent_crash_log(max_lines=60, log_path=None):
    target = log_path or get_crash_log_path()
    if not os.path.exists(target):
        return ""
    try:
        with open(target, "r", encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        return ""
    if not lines:
        return ""
    return _sanitize_paths("\n".join(lines[-max_lines:]))


def _read_os_pretty_name():
    try:
        with open("/etc/os-release", "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                if line.startswith("PRETTY_NAME="):
                    val = line.split("=", 1)[1].strip().strip('"').strip("'")
                    if val:
                        return val
    except OSError:
        pass
    return platform.platform()


def collect_system_diagnostics(build_info=None, active_mode="", theme=""):
    """Collect privacy-safe system diagnostics (no manuscript text or home paths)."""
    bi = build_info or {}
    runtime = "Standalone bundle" if getattr(sys, "_MEIPASS", None) else "Source (.venv)"
    session = os.environ.get("XDG_SESSION_TYPE") or os.environ.get("QT_QPA_PLATFORM") or "unknown"
    desktop = os.environ.get("XDG_CURRENT_DESKTOP") or "unknown"
    return {
        "app_name": PROFILE["app_name"],
        "edition": PROFILE["edition"],
        "version": str(bi.get("version", "unknown")),
        "build_date": str(bi.get("build_date", "unknown")),
        "runtime": runtime,
        "os": _sanitize_paths(_read_os_pretty_name()),
        "desktop": _sanitize_paths(desktop),
        "session": _sanitize_paths(session),
        "python": sys.version.split()[0],
        "pyside6": getattr(PySide6, "__version__", "unknown"),
        "active_mode": str(active_mode or "unknown"),
        "theme": _sanitize_paths(str(theme or "unknown")),
    }


def format_bug_report_markdown(title, category, description, steps, diagnostics, crash_tail="", include_diagnostics=True):
    lines = [
        f"### {title.strip() or 'Untitled Issue'}",
        f"**Category:** {category or 'Bug / Crash'}",
        "",
        "#### What Happened",
        description.strip() or "_(not provided)_",
        "",
        "#### Steps to Reproduce",
        steps.strip() or "_(not provided)_",
    ]
    if include_diagnostics and diagnostics:
        lines.extend([
            "",
            "#### System Information",
            f"- **App:** {diagnostics.get('app_name', '')} v{diagnostics.get('version', 'unknown')} (built {diagnostics.get('build_date', 'unknown')})",
            f"- **Edition:** {diagnostics.get('edition', '')} ({diagnostics.get('runtime', '')})",
            f"- **OS:** {diagnostics.get('os', 'unknown')}",
            f"- **Desktop / Session:** {diagnostics.get('desktop', 'unknown')} / {diagnostics.get('session', 'unknown')}",
            f"- **Python / PySide6:** {diagnostics.get('python', 'unknown')} / {diagnostics.get('pyside6', 'unknown')}",
            f"- **Active Mode / Theme:** {diagnostics.get('active_mode', 'unknown')} / {diagnostics.get('theme', 'unknown')}",
        ])
        if crash_tail and crash_tail.strip():
            lines.extend([
                "",
                "#### Recent Crash Log",
                "```text",
                _sanitize_paths(crash_tail.strip()),
                "```",
            ])
    return _sanitize_paths("\n".join(lines)) + "\n"


def build_github_issue_url(repo_url, title, body, labels=("bug",), max_url_len=6500):
    base = (repo_url or "").strip().rstrip("/")
    if base.endswith(".git"):
        base = base[:-4]
    issue_title = (title or "").strip() or "Bug report"
    label_str = ",".join(labels) if labels else ""

    def _encode(b):
        params = {"title": issue_title, "body": b}
        if label_str:
            params["labels"] = label_str
        return f"{base}/issues/new?{urlencode(params)}"

    url = _encode(body or "")
    if len(url) <= max_url_len:
        return url

    footer = "\n\n...[truncated — full report copied to clipboard]"
    text = body or ""
    lo, hi = 0, len(text)
    best = _encode(footer.lstrip("\n"))
    while lo <= hi:
        mid = (lo + hi) // 2
        candidate = _encode(text[:mid] + footer)
        if len(candidate) <= max_url_len:
            best = candidate
            lo = mid + 1
        else:
            hi = mid - 1
    return best


def append_local_bug_log(report_md, log_path=None):
    target = log_path or get_local_bug_log_path()
    ts = datetime.datetime.now().isoformat(timespec="seconds")
    existing = ""
    if os.path.exists(target):
        try:
            with open(target, "r", encoding="utf-8", errors="replace") as f:
                existing = f.read()
        except OSError:
            existing = ""
    entry = f"---\n_Logged: {ts}_\n\n{report_md.strip()}\n"
    combined = (existing.rstrip("\n") + "\n\n" + entry).lstrip("\n")
    atomic_write_text(target, combined)
    return target


class BugReportDialog(QDialog):
    """Privacy-safe bug reporter that opens pre-filled GitHub Issues or exports/logs locally."""

    def __init__(self, parent=None, build_info=None, active_mode="", theme="", crash_log_path=None):
        super().__init__(parent)
        self.setWindowTitle(f"Report a Bug / Log Issue — {PROFILE['app_name']}")
        self.resize(620, 560)
        self.diagnostics = collect_system_diagnostics(build_info=build_info, active_mode=active_mode, theme=theme)
        self.crash_tail = read_recent_crash_log(max_lines=60, log_path=crash_log_path)

        lay = QVBoxLayout(self)
        intro = QLabel(
            "Report a bug or suggestion using GitHub Issues, copy the report, save a log file, or log it locally.\n"
            "No manuscript text, filenames, or personal notes are ever included."
        )
        intro.setWordWrap(True)
        lay.addWidget(intro)

        form = QFormLayout()
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("Short summary (e.g. Timeline scroll jumps on Wayland)")
        self.category_cb = QComboBox()
        self.category_cb.addItems(_BUG_CATEGORIES)
        form.addRow("Summary:", self.title_edit)
        form.addRow("Category:", self.category_cb)
        lay.addLayout(form)

        lay.addWidget(QLabel("What happened?"))
        self.desc_edit = QTextEdit()
        self.desc_edit.setPlaceholderText("Describe what went wrong or what you expected to happen...")
        self.desc_edit.setMaximumHeight(95)
        lay.addWidget(self.desc_edit)

        lay.addWidget(QLabel("Steps to reproduce (optional):"))
        self.steps_edit = QTextEdit()
        self.steps_edit.setPlaceholderText("1. Open...\n2. Click...\n3. Notice...")
        self.steps_edit.setMaximumHeight(85)
        lay.addWidget(self.steps_edit)

        diag_label = "Include system diagnostics"
        if self.crash_tail:
            diag_label += " + recent crash log"
        diag_label += " (no manuscript text included)"
        self.chk_diag = QCheckBox(diag_label)
        self.chk_diag.setChecked(True)
        lay.addWidget(self.chk_diag)

        lay.addWidget(QLabel("Preview (exact text shared):"))
        self.preview_edit = QTextEdit()
        self.preview_edit.setReadOnly(True)
        self.preview_edit.setFont(QFont("Monospace", 9))
        lay.addWidget(self.preview_edit, 1)

        self.status_lbl = QLabel("")
        self.status_lbl.setWordWrap(True)
        lay.addWidget(self.status_lbl)

        btn_row = QHBoxLayout()
        self.btn_github = QPushButton("Open on GitHub Issues")
        self.btn_github.clicked.connect(self._open_github)
        self.btn_copy = QPushButton("Copy Report")
        self.btn_copy.clicked.connect(self._copy_report)
        self.btn_save = QPushButton("Save Log File...")
        self.btn_save.clicked.connect(self._save_log_file)
        self.btn_local = QPushButton("Log Locally")
        self.btn_local.clicked.connect(self._log_locally)
        self.btn_close = QPushButton("Close")
        self.btn_close.clicked.connect(self.accept)
        btn_row.addWidget(self.btn_github)
        btn_row.addWidget(self.btn_copy)
        btn_row.addWidget(self.btn_save)
        btn_row.addWidget(self.btn_local)
        btn_row.addStretch(1)
        btn_row.addWidget(self.btn_close)
        lay.addLayout(btn_row)

        self.title_edit.textChanged.connect(self._refresh_preview)
        self.category_cb.currentTextChanged.connect(self._refresh_preview)
        self.desc_edit.textChanged.connect(self._refresh_preview)
        self.steps_edit.textChanged.connect(self._refresh_preview)
        self.chk_diag.toggled.connect(self._refresh_preview)
        self._refresh_preview()

    def build_report_markdown(self):
        return format_bug_report_markdown(
            title=self.title_edit.text(),
            category=self.category_cb.currentText(),
            description=self.desc_edit.toPlainText(),
            steps=self.steps_edit.toPlainText(),
            diagnostics=self.diagnostics,
            crash_tail=self.crash_tail,
            include_diagnostics=self.chk_diag.isChecked(),
        )

    def _refresh_preview(self):
        self.preview_edit.setPlainText(self.build_report_markdown())

    def _copy_report(self):
        report = self.build_report_markdown()
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(report)
        self.status_lbl.setText("Copied report to clipboard.")
        return report

    def _open_github(self):
        report = self._copy_report()
        title = self.title_edit.text().strip() or f"[{self.category_cb.currentText()}] Bug report"
        labels = ("enhancement",) if self.category_cb.currentText() == "Feature Request / Other" else ("bug",)
        url = build_github_issue_url(PROFILE["repo_url"], title, report, labels=labels)
        opened = QDesktopServices.openUrl(QUrl(url))
        if opened:
            self.status_lbl.setText("Opened GitHub Issues in browser (full report also copied to clipboard).")
        else:
            self.status_lbl.setText(f"Could not open browser automatically — report copied to clipboard. Open {PROFILE['repo_url']}/issues/new manually.")

    def _save_log_file(self):
        today = datetime.date.today().isoformat()
        default_name = f"quire-bug-report-{today}.md"
        path, _ = QFileDialog.getSaveFileName(self, "Save Bug Report", default_name, "Markdown (*.md);;Text (*.txt);;All Files (*)")
        if not path:
            return
        try:
            atomic_write_text(path, self.build_report_markdown())
            self.status_lbl.setText(f"Saved report to {path}")
        except OSError as exc:
            self.status_lbl.setText(f"Failed to save report: {exc}")

    def _log_locally(self):
        try:
            out = append_local_bug_log(self.build_report_markdown())
            self.status_lbl.setText(f"Logged locally to {out}")
        except OSError as exc:
            self.status_lbl.setText(f"Failed to write local log: {exc}")
