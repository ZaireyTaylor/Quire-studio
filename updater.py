import hashlib
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request

from PySide6.QtCore import QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog, QFrame, QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton,
    QTextBrowser, QVBoxLayout,
)

from edition import IS_PUBLIC, PROFILE
from formatting import render_markdown_preview_html
from themes import THEMES


def parse_semver(ver_str):
    nums = [int(x) for x in re.findall(r"\d+", str(ver_str or ""))]
    return tuple(nums[:4]) if nums else (0,)


def is_newer_version(latest, current):
    lt = parse_semver(latest)
    ct = parse_semver(current)
    max_len = max(len(lt), len(ct))
    lt_pad = lt + (0,) * (max_len - len(lt))
    ct_pad = ct + (0,) * (max_len - len(ct))
    return lt_pad > ct_pad


def github_latest_release_api_url(repo_url):
    base = (repo_url or "").strip().rstrip("/")
    if base.endswith(".git"):
        base = base[:-4]
    m = re.match(r"^https?://github\.com/([^/]+)/([^/]+)$", base, re.IGNORECASE)
    if not m:
        raise ValueError(f"Unsupported GitHub repository URL: {repo_url}")
    owner, repo = m.group(1), m.group(2)
    return f"https://api.github.com/repos/{owner}/{repo}/releases/latest"


def detect_os_tag(platform_name=None):
    """Return release asset OS tag ('Linux', 'Windows', or 'macOS')."""
    plat = (platform_name if platform_name is not None else sys.platform).lower()
    if plat.startswith("win"):
        return "Windows"
    if plat == "darwin":
        return "macOS"
    return "Linux"


def detect_linux_arch(machine=None):
    """Normalize Linux machine architecture names for release assets."""
    raw = (machine or platform.machine() or "").strip().lower()
    if raw in ("x86_64", "amd64"):
        return "x86_64"
    if raw in ("aarch64", "arm64"):
        return "aarch64"
    return raw or "x86_64"


def detect_platform_arch(machine=None, platform_name=None):
    """Normalize architecture names for the target OS release assets."""
    raw = (machine or platform.machine() or "").strip().lower()
    if raw in ("x86_64", "amd64"):
        return "x86_64"
    if raw in ("aarch64", "arm64"):
        return "aarch64" if detect_os_tag(platform_name) == "Linux" else "arm64"
    return raw or "x86_64"


def expected_asset_name(arch=None, platform_name=None):
    os_tag = detect_os_tag(platform_name)
    resolved_arch = arch or detect_platform_arch(platform_name=platform_name)
    ext = "tar.gz" if os_tag == "Linux" else "zip"
    return f"{PROFILE['binary_name']}-{os_tag}-{resolved_arch}.{ext}"


def fetch_latest_release(repo_url, asset_name=None, timeout=6.0):
    api_url = github_latest_release_api_url(repo_url)
    req = urllib.request.Request(
        api_url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "Quire-Updater",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
    tag = str(data.get("tag_name") or "").strip()
    version = tag.lstrip("vV").strip() or tag
    html_url = str(data.get("html_url") or f"{repo_url.rstrip('/')}/releases").strip()
    body = str(data.get("body") or "").strip()
    published_at = str(data.get("published_at") or "").strip()
    target_asset = asset_name or expected_asset_name()
    download_url = ""
    asset_size = 0
    asset_digest = ""
    for asset in data.get("assets") or []:
        if str(asset.get("name") or "") == target_asset:
            download_url = str(asset.get("browser_download_url") or "")
            asset_size = int(asset.get("size") or 0)
            asset_digest = str(asset.get("digest") or "").strip().lower()
            break
    return {
        "tag_name": tag,
        "version": version,
        "html_url": html_url,
        "body": body,
        "published_at": published_at,
        "asset_name": target_asset,
        "download_url": download_url,
        "asset_size": asset_size,
        "asset_digest": asset_digest,
    }


def _is_within_dir(base_dir, target_path):
    base_abs = os.path.realpath(base_dir)
    target_abs = os.path.realpath(target_path)
    try:
        return os.path.commonpath([base_abs, target_abs]) == base_abs
    except ValueError:
        return False


def safe_extract_tar_gz(archive_path, dest_dir, expected_binary=None):
    """Safely extract a .tar.gz archive, rejecting path traversal and escaping links."""
    os.makedirs(dest_dir, exist_ok=True)
    dest_real = os.path.realpath(dest_dir)
    with tarfile.open(archive_path, "r:gz") as tf:
        members = tf.getmembers()
        for m in members:
            name = m.name
            if not name or os.path.isabs(name):
                raise ValueError(f"Unsafe archive entry (absolute path): {name}")
            norm = os.path.normpath(name)
            if norm == ".." or norm.startswith(".." + os.sep):
                raise ValueError(f"Unsafe archive entry (path traversal): {name}")
            target = os.path.join(dest_real, norm)
            if not _is_within_dir(dest_real, target):
                raise ValueError(f"Unsafe archive entry (escapes target): {name}")
            if m.issym() or m.islnk():
                link_target = m.linkname
                if os.path.isabs(link_target):
                    raise ValueError(f"Unsafe archive link (absolute): {name} -> {link_target}")
                resolved_link = os.path.normpath(os.path.join(os.path.dirname(target), link_target))
                if not _is_within_dir(dest_real, resolved_link):
                    raise ValueError(f"Unsafe archive link (escapes target): {name} -> {link_target}")
        for m in members:
            if m.issym() or m.islnk():
                tf.extract(m, path=dest_real, set_attrs=False)
            else:
                tf.extract(m, path=dest_real)

    exe_name = expected_binary or PROFILE["binary_name"]
    for dp, _dns, fns in os.walk(dest_real):
        if exe_name in fns:
            return dp
    # Fall back to single top-level directory or dest_real
    entries = [os.path.join(dest_real, e) for e in os.listdir(dest_real)]
    dirs = [e for e in entries if os.path.isdir(e)]
    if len(dirs) == 1 and len(entries) == 1:
        return dirs[0]
    return dest_real


def can_self_update(platform_name=None):
    """Return (True, install_dir) only for writable frozen Linux PyInstaller installs."""
    os_tag = detect_os_tag(platform_name)
    if os_tag != "Linux":
        return (
            False,
            f"Automatic in-place updates are Linux-only — click Download {os_tag} Update or Open on GitHub for the latest {os_tag} build.",
        )
    if not getattr(sys, "_MEIPASS", None):
        return (False, "Running from source (.venv) — update via git/source or download a release bundle.")
    install_dir = os.path.dirname(os.path.abspath(sys.executable))
    parent_dir = os.path.dirname(install_dir)
    if not os.access(install_dir, os.W_OK) and not os.access(parent_dir, os.W_OK):
        return (False, f"Install directory is read-only ({install_dir}). Download the archive manually.")
    return (True, install_dir)


def launch_staged_update_helper(extracted_dir, install_dir, exe_name, current_pid):
    """Spawn a detached POSIX shell helper that waits for exit, swaps files, and relaunches."""
    fd, script_path = tempfile.mkstemp(prefix="quire_apply_update_", suffix=".sh")
    os.close(fd)
    bak_dir = f"{install_dir}.bak"
    exe_path = os.path.join(install_dir, exe_name)
    stage_root = os.path.dirname(os.path.abspath(extracted_dir))

    def _shq(s):
        return "'" + str(s).replace("'", "'\"'\"'") + "'"

    script = (
        "#!/bin/sh\n"
        f"PID={int(current_pid)}\n"
        f"SRC={_shq(extracted_dir)}\n"
        f"DST={_shq(install_dir)}\n"
        f"BAK={_shq(bak_dir)}\n"
        f"EXE={_shq(exe_path)}\n"
        f"STAGE={_shq(stage_root)}\n"
        "i=0\n"
        "while kill -0 \"$PID\" 2>/dev/null && [ \"$i\" -lt 100 ]; do\n"
        "  sleep 0.2\n"
        "  i=$((i + 1))\n"
        "done\n"
        "rm -rf \"$BAK\"\n"
        "if mv \"$DST\" \"$BAK\" 2>/dev/null && cp -a \"$SRC\" \"$DST\" 2>/dev/null; then\n"
        "  chmod +x \"$EXE\" 2>/dev/null || true\n"
        "  if [ -x \"$DST/install_menu.sh\" ]; then \"$DST/install_menu.sh\" >/dev/null 2>&1 || true; fi\n"
        "  rm -rf \"$BAK\" \"$STAGE\"\n"
        "  nohup \"$EXE\" >/dev/null 2>&1 &\n"
        "else\n"
        "  if [ ! -d \"$DST\" ] && [ -d \"$BAK\" ]; then mv \"$BAK\" \"$DST\"; fi\n"
        "  cp -af \"$SRC\"/. \"$DST\"/ 2>/dev/null || true\n"
        "  chmod +x \"$EXE\" 2>/dev/null || true\n"
        "  if [ -x \"$DST/install_menu.sh\" ]; then \"$DST/install_menu.sh\" >/dev/null 2>&1 || true; fi\n"
        "  rm -rf \"$STAGE\"\n"
        "  nohup \"$EXE\" >/dev/null 2>&1 &\n"
        "fi\n"
        "rm -f \"$0\"\n"
    )
    with open(script_path, "w", encoding="utf-8") as f:
        f.write(script)
    os.chmod(script_path, os.stat(script_path).st_mode | stat.S_IXUSR)
    subprocess.Popen(["/bin/sh", script_path], start_new_session=True, close_fds=True)
    return script_path


class UpdateCheckWorker(QThread):
    update_available = Signal(dict)
    up_to_date = Signal(str)
    check_failed = Signal(str)

    def __init__(self, repo_url, current_version, asset_name=None, parent=None):
        super().__init__(parent)
        self.repo_url = repo_url
        self.current_version = current_version
        self.asset_name = asset_name

    def run(self):
        try:
            info = fetch_latest_release(self.repo_url, asset_name=self.asset_name)
            if info.get("version") and is_newer_version(info["version"], self.current_version):
                self.update_available.emit(info)
            else:
                self.up_to_date.emit(info.get("version") or self.current_version)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                self.check_failed.emit("No published GitHub Releases found yet.")
            else:
                self.check_failed.emit(f"GitHub returned HTTP {exc.code}.")
        except Exception as exc:
            self.check_failed.emit(str(exc))


def verify_sha256(path, expected_digest):
    """Check a download against GitHub's "sha256:..." digest. Return False if there is none to check."""
    algo, _, want = (expected_digest or "").strip().lower().partition(":")
    if algo != "sha256" or not want:
        return False
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    if h.hexdigest() != want:
        raise ValueError("The downloaded file doesn't match the checksum published on GitHub. Nothing was installed.")
    return True


class UpdateDownloadWorker(QThread):
    progress = Signal(int)
    downloaded = Signal(str)
    failed = Signal(str)

    def __init__(self, download_url, expected_binary=None, parent=None, expected_digest=""):
        super().__init__(parent)
        self.expected_digest = expected_digest
        self.download_url = download_url
        self.expected_binary = expected_binary

    def run(self):
        tmp_dir = tempfile.mkdtemp(prefix="quire_update_")
        archive_path = os.path.join(tmp_dir, "update.tar.gz")
        extract_dir = os.path.join(tmp_dir, "extracted")
        try:
            req = urllib.request.Request(
                self.download_url,
                headers={"User-Agent": "Quire-Updater"},
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                total = int(resp.headers.get("Content-Length") or 0)
                read_bytes = 0
                with open(archive_path, "wb") as out:
                    while True:
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        out.write(chunk)
                        read_bytes += len(chunk)
                        if total > 0:
                            self.progress.emit(min(99, int((read_bytes / total) * 100)))
            self.progress.emit(99)
            verify_sha256(archive_path, self.expected_digest)
            app_dir = safe_extract_tar_gz(archive_path, extract_dir, expected_binary=self.expected_binary)
            try:
                os.remove(archive_path)
            except OSError:
                pass
            self.progress.emit(100)
            self.downloaded.emit(app_dir)
        except Exception as exc:
            shutil.rmtree(tmp_dir, ignore_errors=True)
            self.failed.emit(str(exc))


_PERSONAL_CHANGELOG_KEYWORDS = (
    "spotify", "massey", "sardinia", "zaireyt", "cachyos", "bazzite",
    "gdrive:", "quirepersonal",
)


def _filter_public_changelog_section(lines):
    """Drop bullets (and indented continuations) mentioning personal-only items, and prune empty ### headers."""
    kept = []
    skip_indent = None
    for line in lines:
        stripped = line.lstrip()
        indent = len(line) - len(stripped)
        if skip_indent is not None:
            if stripped == "":
                skip_indent = None
                kept.append(line)
                continue
            if indent > skip_indent:
                continue
            skip_indent = None
        if re.match(r"^[-*]\s+", stripped):
            low = stripped.lower()
            if any(kw in low for kw in _PERSONAL_CHANGELOG_KEYWORDS):
                skip_indent = indent
                continue
        kept.append(line)

    # Prune ### subheadings that ended up with no bullet items beneath them.
    pruned = []
    i = 0
    while i < len(kept):
        line = kept[i]
        if line.lstrip().startswith("### "):
            j = i + 1
            has_content = False
            while j < len(kept) and not kept[j].lstrip().startswith("### ") and not kept[j].lstrip().startswith("## "):
                if kept[j].strip():
                    has_content = True
                    break
                j += 1
            if not has_content:
                i = j
                continue
        pruned.append(line)
        i += 1
    return pruned


def load_changelog_markdown(is_public=None, base_dir=None):
    """Load and clean CHANGELOG.md for in-app display."""
    releases_url = f"{PROFILE['repo_url'].rstrip('/')}/releases"
    fallback = (
        f"# {PROFILE['app_name']} Release Notes\n\n"
        f"No local `CHANGELOG.md` was bundled with this build.\n\n"
        f"View all release notes on GitHub: {releases_url}\n"
    )
    candidates = []
    if base_dir:
        candidates.append(os.path.join(base_dir, "CHANGELOG.md"))
    else:
        meipass = getattr(sys, "_MEIPASS", None)
        here = os.path.dirname(os.path.abspath(__file__))
        if meipass:
            candidates.append(os.path.join(meipass, "CHANGELOG.md"))
        candidates.append(os.path.join(here, "CHANGELOG.md"))

    raw = None
    for path in candidates:
        if os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8", errors="replace") as f:
                    raw = f.read()
                break
            except OSError:
                continue
    if not raw:
        return fallback

    public = IS_PUBLIC if is_public is None else bool(is_public)
    is_frozen = bool(getattr(sys, "_MEIPASS", None))

    # Strip the top internal blockquote line
    cleaned_lines = [
        ln for ln in raw.splitlines()
        if not ln.lstrip().startswith("> Tracks all major and minor changes")
    ]

    # Split into preamble + ## sections
    preamble = []
    sections = []
    cur_header = None
    cur_body = []
    for ln in cleaned_lines:
        if ln.startswith("## "):
            if cur_header is not None:
                sections.append((cur_header, cur_body))
            cur_header = ln
            cur_body = []
        elif cur_header is None:
            preamble.append(ln)
        else:
            cur_body.append(ln)
    if cur_header is not None:
        sections.append((cur_header, cur_body))

    out_lines = list(preamble)
    for hdr, body in sections:
        if "unreleased" in hdr.lower():
            has_bullets = any(re.match(r"^\s*[-*]\s+", ln) for ln in body)
            if not has_bullets or is_frozen:
                continue
        if public:
            body = _filter_public_changelog_section(body)
        if not any(ln.strip() for ln in body):
            continue
        out_lines.append(hdr)
        out_lines.extend(body)

    text = "\n".join(out_lines)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text or fallback


class UpdateDialog(QDialog):
    def __init__(self, parent, current_version, release_info, on_restart_apply=None, platform_name=None):
        super().__init__(parent)
        self.setWindowTitle(f"Update Available — {PROFILE['app_name']}")
        self.resize(660, 500)
        self.release_info = release_info or {}
        self._on_restart_apply = on_restart_apply
        self._dl_worker = None
        self._extracted_dir = None
        self._os_tag = detect_os_tag(platform_name)

        lay = QVBoxLayout(self)
        hdr = QLabel(
            f"<b>{PROFILE['app_name']} v{self.release_info.get('version', '?')} is available!</b> "
            f"(You are running v{current_version})"
        )
        hdr.setStyleSheet("font-size: 13px; padding-bottom: 4px;")
        hdr.setWordWrap(True)
        lay.addWidget(hdr)

        notes_lbl = QLabel("Release notes:")
        lay.addWidget(notes_lbl)
        theme_name = getattr(parent, "current_theme", "")
        theme = THEMES.get(theme_name) or next(iter(THEMES.values()))
        self.notes_view = QTextBrowser()
        self.notes_view.setOpenExternalLinks(True)
        self.notes_view.setFrameShape(QFrame.StyledPanel)
        self.notes_view.document().setDocumentMargin(10)
        self.notes_view.setStyleSheet(
            f"QTextBrowser {{ background-color: {theme.get('bg_editor', '#1e1e2e')}; "
            f"color: {theme.get('text', '#cdd6f4')}; "
            f"border: 1px solid {theme.get('border', '#45475a')}; border-radius: 4px; }}"
        )
        raw_notes = self.release_info.get("body") or "No release notes provided."
        self.notes_view.setHtml(
            render_markdown_preview_html(
                raw_notes,
                theme=theme,
                font_family="Sans-Serif",
                font_size="10pt",
                padding="8px 12px",
            )
        )
        lay.addWidget(self.notes_view, 1)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setVisible(False)
        lay.addWidget(self.progress_bar)

        self.status_lbl = QLabel("")
        self.status_lbl.setWordWrap(True)
        lay.addWidget(self.status_lbl)

        self._can_install, self._install_info = can_self_update(platform_name=platform_name)
        self._has_asset = bool(self.release_info.get("download_url"))
        if self._os_tag != "Linux":
            if self._has_asset:
                self.status_lbl.setText(self._install_info)
            else:
                self.status_lbl.setText(
                    f"Release asset '{self.release_info.get('asset_name', '')}' not attached yet — use Open on GitHub."
                )
        elif not self._can_install:
            self.status_lbl.setText(self._install_info)
        elif not self._has_asset:
            self.status_lbl.setText(
                f"Release asset '{self.release_info.get('asset_name', '')}' not attached yet — use Open on GitHub."
            )

        btn_row = QHBoxLayout()
        if self._os_tag != "Linux":
            self.btn_install = QPushButton(f"Download {self._os_tag} Update")
            self.btn_install.setEnabled(self._has_asset)
        else:
            self.btn_install = QPushButton("Download && Install Update")
            self.btn_install.setEnabled(self._can_install and self._has_asset)
        self.btn_install.clicked.connect(self._start_download)
        self.btn_github = QPushButton("Open on GitHub")
        self.btn_github.clicked.connect(self._open_github)
        self.btn_later = QPushButton("Later")
        self.btn_later.clicked.connect(self.reject)
        btn_row.addWidget(self.btn_install)
        btn_row.addWidget(self.btn_github)
        btn_row.addStretch(1)
        btn_row.addWidget(self.btn_later)
        lay.addLayout(btn_row)

    def _open_github(self):
        url = self.release_info.get("html_url") or f"{PROFILE['repo_url']}/releases"
        QDesktopServices.openUrl(QUrl(url))

    def _start_download(self):
        if self._os_tag != "Linux":
            url = self.release_info.get("download_url")
            if url:
                QDesktopServices.openUrl(QUrl(url))
            return
        if self._extracted_dir:
            self._apply_and_restart()
            return
        url = self.release_info.get("download_url")
        if not url:
            return
        self.btn_install.setEnabled(False)
        self.progress_bar.setValue(0)
        self.progress_bar.setVisible(True)
        self.status_lbl.setText("Downloading update archive...")
        self._dl_worker = UpdateDownloadWorker(
            url, expected_binary=PROFILE["binary_name"], parent=self,
            expected_digest=self.release_info.get("asset_digest", ""),
        )
        self._dl_worker.progress.connect(self.progress_bar.setValue)
        self._dl_worker.downloaded.connect(self._on_downloaded)
        self._dl_worker.failed.connect(self._on_failed)
        self._dl_worker.start()

    def _on_downloaded(self, app_dir):
        self._extracted_dir = app_dir
        if str(self.release_info.get("asset_digest", "")).startswith("sha256:"):
            self.status_lbl.setText("Update downloaded and its checksum matches GitHub's. Restart to finish installing.")
        else:
            self.status_lbl.setText("Update downloaded. GitHub listed no checksum to check it against. Restart to finish installing.")
        self.btn_install.setText("Restart && Apply Update")
        self.btn_install.setEnabled(True)

    def _on_failed(self, err):
        self.progress_bar.setVisible(False)
        self.status_lbl.setText(f"Update download failed: {err}")
        self.btn_install.setEnabled(self._can_install and self._has_asset)

    def _apply_and_restart(self):
        if not self._extracted_dir:
            return
        try:
            launch_staged_update_helper(
                self._extracted_dir,
                self._install_info,
                PROFILE["binary_name"],
                os.getpid(),
            )
            self.accept()
            if self._on_restart_apply is not None:
                self._on_restart_apply()
        except Exception as exc:
            QMessageBox.warning(self, "Update Failed", f"Could not launch updater:\n{exc}")

    def closeEvent(self, event):
        if self._dl_worker is not None and self._dl_worker.isRunning():
            self._dl_worker.wait(500)
        super().closeEvent(event)


class WhatsChangedDialog(QDialog):
    """Offline viewer showing release notes from bundled CHANGELOG.md."""

    def __init__(self, parent, current_version, markdown_text=None):
        super().__init__(parent)
        self.setWindowTitle(f"What's Changed — {PROFILE['app_name']}")
        self.resize(680, 540)

        lay = QVBoxLayout(self)
        hdr = QLabel(f"<b>{PROFILE['app_name']} v{current_version} — What's Changed</b>")
        hdr.setStyleSheet("font-size: 13px; padding-bottom: 4px;")
        hdr.setWordWrap(True)
        lay.addWidget(hdr)

        theme_name = getattr(parent, "current_theme", "")
        theme = THEMES.get(theme_name) or next(iter(THEMES.values()))
        self.notes_view = QTextBrowser()
        self.notes_view.setOpenExternalLinks(True)
        self.notes_view.setFrameShape(QFrame.StyledPanel)
        self.notes_view.document().setDocumentMargin(10)
        self.notes_view.setStyleSheet(
            f"QTextBrowser {{ background-color: {theme.get('bg_editor', '#1e1e2e')}; "
            f"color: {theme.get('text', '#cdd6f4')}; "
            f"border: 1px solid {theme.get('border', '#45475a')}; border-radius: 4px; }}"
        )
        md = markdown_text if markdown_text is not None else load_changelog_markdown()
        self.notes_view.setHtml(
            render_markdown_preview_html(
                md,
                theme=theme,
                font_family="Sans-Serif",
                font_size="10pt",
                padding="8px 12px",
            )
        )
        lay.addWidget(self.notes_view, 1)

        btn_row = QHBoxLayout()
        self.btn_releases = QPushButton("Open Releases on GitHub")
        self.btn_releases.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl(f"{PROFILE['repo_url'].rstrip('/')}/releases"))
        )
        self.btn_close = QPushButton("Close")
        self.btn_close.clicked.connect(self.accept)
        btn_row.addWidget(self.btn_releases)
        btn_row.addStretch(1)
        btn_row.addWidget(self.btn_close)
        lay.addLayout(btn_row)
