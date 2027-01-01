import copy
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from PySide6.QtCore import QThread, Signal
from edition import (
    PROFILE, atomic_write_json, get_config_file_path, load_json_file, subprocess_kwargs,
)

# The word log is not listed: CloudBackupWorker merges and uploads it separately, and a
# plain copy would overwrite another computer's counts.
RCLONE_FILTER_ARGS = [
    "--filter", "+ /.notes/**",
    "--filter", "- .*/**",
    "--filter", "- .*",
    "--filter", "+ *.[mM][dD]",
    "--filter", "+ /images/**",
    "--filter", "+ *.{png,PNG,jpg,JPG,jpeg,JPEG,gif,GIF,webp,WEBP,bmp,BMP,svg,SVG}",
    "--filter", "- *",
]

_RCLONE_AUTH_ERROR_MARKERS = (
    "invalid_grant",
    "token expired",
    "token has been expired",
    "rclone config reconnect",
    "couldn't fetch token",
    "oauth2: cannot fetch token",
    "expired or revoked",
)


def extract_rclone_remote_name(remote_target):
    """Return 'remote:' prefix from an rclone destination string, or ''."""
    s = (remote_target or "").strip()
    if ":" not in s:
        return ""
    head = s.split(":", 1)[0].strip()
    return f"{head}:" if head else ""


def is_rclone_auth_error(err_text):
    """Return True when rclone stderr/output indicates an expired or revoked OAuth token."""
    low = str(err_text or "").lower()
    return any(marker in low for marker in _RCLONE_AUTH_ERROR_MARKERS)


def resolve_project_backup_target(base_remote, project_folder, per_project_subfolder=True, override_remote=""):
    """Resolve the effective rclone backup destination for a project folder."""
    override = (override_remote or "").strip()
    if override:
        return override
    base = (base_remote or "").strip()
    if not base:
        return ""
    if not per_project_subfolder or not project_folder:
        return base
    folder_name = os.path.basename(os.path.abspath(project_folder)) or "Project"
    trimmed = base.rstrip("/")
    low_trim = trimmed.lower()
    low_name = folder_name.lower()
    if low_trim.endswith(f"/{low_name}") or low_trim.endswith(f":{low_name}"):
        return trimmed
    if trimmed.endswith(":"):
        return f"{trimmed}{folder_name}"
    return f"{trimmed}/{folder_name}"


class _RcloneWorker(QThread):
    """A QThread whose running rclone process can be stopped, so closing never aborts the app."""

    def __init__(self):
        super().__init__()
        self._proc = None
        self._cancelled = False

    def _rclone(self, cmd, timeout, input_text=None):
        if self._cancelled:
            raise RuntimeError("Cancelled")
        proc = subprocess.Popen(
            cmd, stdin=subprocess.PIPE if input_text is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", **subprocess_kwargs(),
        )
        self._proc = proc
        if self._cancelled:
            proc.kill()
        try:
            out, err = proc.communicate(input=input_text, timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            raise
        finally:
            self._proc = None
        if self._cancelled:
            raise RuntimeError("Cancelled")
        return subprocess.CompletedProcess(cmd, proc.returncode, out, err)

    def cancel(self):
        self._cancelled = True
        proc = self._proc
        if proc is not None:
            try:
                proc.kill()
            except OSError:
                pass

    def finish_or_cancel(self, wait_ms):
        """Wait for the worker, then stop it. Return True if it finished by itself."""
        if self.wait(max(0, int(wait_ms))):
            return True
        self.cancel()
        self.wait(5000)
        return False


class RcloneReconnectWorker(_RcloneWorker):
    finished_ok = Signal(str)
    failed = Signal(str)

    def __init__(self, remote_target):
        super().__init__()
        self.remote_name = extract_rclone_remote_name(remote_target)

    def run(self):
        if not shutil.which("rclone"):
            self.failed.emit("rclone is not installed.")
            return
        if not self.remote_name:
            self.failed.emit("Enter a valid rclone remote first (for example: gdrive:Quire/Backup).")
            return
        try:
            res = self._rclone(
                ["rclone", "config", "reconnect", self.remote_name, "--auto-confirm"],
                timeout=180, input_text="y\ny\n",
            )
            if res.returncode == 0:
                self.finished_ok.emit(self.remote_name)
            else:
                detail = (res.stderr or res.stdout or "").strip()
                self.failed.emit(detail or f"Failed to reconnect {self.remote_name}")
        except Exception as e:
            self.failed.emit(str(e))

def merge_dict_words(local_words, remote_words):
    """Merge custom dictionary words case-insensitively, preferring capitalized forms."""
    by_lower = {}
    for w in list(local_words or []) + list(remote_words or []):
        clean = str(w or "").strip()
        if not clean:
            continue
        k = clean.lower()
        existing = by_lower.get(k)
        if existing is None or (existing == existing.lower() and clean != clean.lower()):
            by_lower[k] = clean
    return sorted(by_lower.values(), key=lambda s: s.lower())


def _extract_words(data):
    if isinstance(data, list):
        return [str(w).strip() for w in data if str(w).strip()]
    if isinstance(data, dict):
        for k in ("words", "custom_words"):
            if isinstance(data.get(k), list):
                return [str(w).strip() for w in data[k] if str(w).strip()]
    return []

def _remote_dict_path(remote_target):
    df = PROFILE["dict_filename"]
    rt = remote_target.rstrip("/")
    if ":" in rt:
        remote_name, path_part = rt.split(":", 1)
        path_part = path_part.strip("/")
        if not path_part:
            return f"{remote_name}:{df}"
        if "/" in path_part:
            parent = path_part.rsplit("/", 1)[0]
            return f"{remote_name}:{parent}/{df}"
        return f"{remote_name}:{df}"
    if "/" in rt:
        return f"{rt.rsplit('/', 1)[0]}/{df}"
    return f"{rt}/{df}"

def _remote_wordlog_path(remote_target):
    rt = remote_target.rstrip("/")
    if rt.endswith(":"):
        return f"{rt}.project_wordlog.json"
    return f"{rt}/.project_wordlog.json"

def _wordlog_base_path(project_folder, remote_target):
    """Where this computer remembers the word log as of its last sync with a remote."""
    key = f"{os.path.realpath(project_folder)}\n{remote_target.rstrip('/')}"
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    return get_config_file_path(os.path.join("quire-sync", f"{digest}.json"))


def merge_wordlog_dicts(local_data, remote_data, base_data=None):
    """Merge local and remote .project_wordlog.json dicts without losing history or goals.

    `base_data` is the log as of the last sync. With it, an entry missing from one side is
    known to have been removed there and stays removed; without it, entries are only added.
    """
    base = base_data if isinstance(base_data, dict) else {}
    loc = copy.deepcopy(local_data) if isinstance(local_data, dict) else {}
    rem = remote_data if isinstance(remote_data, dict) else {}
    merged = copy.deepcopy(loc)

    for k, v in rem.items():
        if k not in merged:
            merged[k] = copy.deepcopy(v)

    # Merge daily stats: take max counts/time and earliest non-null goal_hit_seconds
    loc_daily = loc.get("daily", {}) if isinstance(loc.get("daily"), dict) else {}
    rem_daily = rem.get("daily", {}) if isinstance(rem.get("daily"), dict) else {}
    all_dates = set(loc_daily.keys()) | set(rem_daily.keys())
    daily_out = {}
    for dk in sorted(all_dates):
        le = loc_daily.get(dk, {}) if isinstance(loc_daily.get(dk), dict) else {}
        re_ = rem_daily.get(dk, {}) if isinstance(rem_daily.get(dk), dict) else {}
        ent = {}
        for fld in ("words", "backlog_words", "sprints_count", "sprint_words"):
            lv = int(le.get(fld, 0) or 0)
            rv = int(re_.get(fld, 0) or 0)
            if fld in le or fld in re_:
                ent[fld] = max(lv, rv)
        ent["seconds"] = max(float(le.get("seconds", 0.0) or 0.0), float(re_.get("seconds", 0.0) or 0.0))
        gh_vals = [v for v in (le.get("goal_hit_seconds"), re_.get("goal_hit_seconds")) if v is not None]
        if gh_vals:
            ent["goal_hit_seconds"] = min(float(v) for v in gh_vals)
        elif "goal_hit_seconds" in le or "goal_hit_seconds" in re_:
            ent["goal_hit_seconds"] = None
        daily_out[dk] = ent
    merged["daily"] = daily_out

    # Deduplicate sprint_history by (timestamp, date, duration_mins, words)
    seen_sprints = set()
    sprints_out = []
    for src in (loc.get("sprint_history", []), rem.get("sprint_history", [])):
        if not isinstance(src, list):
            continue
        for item in src:
            if not isinstance(item, dict):
                continue
            key = (item.get("timestamp"), item.get("date"), item.get("duration_mins"), item.get("words"))
            if key not in seen_sprints:
                seen_sprints.add(key)
                sprints_out.append(copy.deepcopy(item))
    sprints_out.sort(key=lambda e: str(e.get("timestamp", "")))
    merged["sprint_history"] = sprints_out

    def _as(src, key, kind):
        return src.get(key) if isinstance(src.get(key), kind) else kind()

    for lkey in ("ignored_files", "lecture_notes"):
        ls, rs, bs = (set(_as(src, lkey, list)) for src in (loc, rem, base))
        merged[lkey] = sorted((ls & rs) | (ls - bs) | (rs - bs))

    # Preserve local chapter_order, append remote-only items that weren't removed here
    ord_out = list(_as(loc, "chapter_order", list))
    seen_ord = set(ord_out) | set(_as(base, "chapter_order", list))
    for p in _as(rem, "chapter_order", list):
        if p not in seen_ord:
            seen_ord.add(p)
            ord_out.append(p)
    merged["chapter_order"] = ord_out

    # Per-file metadata: a local change wins, then a remote change, then what both agree on
    for dkey in ("file_totals", "file_statuses", "word_caps", "due_dates", "synopses"):
        if not any(dkey in src for src in (loc, rem)):
            continue
        ld, rd, bd = (_as(src, dkey, dict) for src in (loc, rem, base))
        out = {}
        for fk in list(ld) + [k for k in rd if k not in ld]:
            in_base = fk in bd
            if fk in ld and not (in_base and ld[fk] == bd[fk]):
                out[fk] = copy.deepcopy(ld[fk])
            elif fk in rd and (fk in ld or not in_base):
                out[fk] = copy.deepcopy(rd[fk])
        merged[dkey] = out

    return merged

class CloudBackupWorker(_RcloneWorker):
    """Back up a project. Local files are only read here.

    The word log and dictionary stay editable while this runs, so their remote copies are
    left in `remote_wordlog` / `remote_words` for the GUI thread to merge when it finishes.
    """
    finished_ok = Signal(str)
    failed = Signal(str)
    conflict_warning = Signal(list)

    def __init__(self, local_folder, remote_target, wordlog=None):
        super().__init__()
        self.local_folder = local_folder
        self.remote_target = remote_target
        self._wordlog = copy.deepcopy(wordlog) if wordlog is not None else None
        self._base_path = _wordlog_base_path(local_folder, remote_target)
        self.base_wordlog = load_json_file(self._base_path)
        self.uploaded_wordlog = None
        self.applied = False  # set by the GUI thread once the results are merged
        self.remote_wordlog = None
        self.remote_words = []

    def merge_into(self, live_wordlog):
        """Return the current word log with what the backup found in the cloud merged in."""
        if self.remote_wordlog is None:
            return live_wordlog
        return merge_wordlog_dicts(live_wordlog, self.remote_wordlog, self.base_wordlog)

    def remember_sync(self):
        """Record what is now in the cloud. Call once the merged log is saved locally."""
        if self.uploaded_wordlog is not None:
            os.makedirs(os.path.dirname(self._base_path), exist_ok=True)
            atomic_write_json(self._base_path, self.uploaded_wordlog, indent=2)

    def _check_remote_newer_files(self):
        res = self._rclone(["rclone", "lsjson", "--recursive", self.remote_target], timeout=60)
        if res.returncode != 0 or not res.stdout.strip():
            return []
        entries = json.loads(res.stdout)
        newer = []
        for entry in entries:
            if entry.get("IsDir"):
                continue
            rel = str(entry.get("Path", ""))
            if not rel.lower().endswith(".md"):
                continue
            local_fp = os.path.join(self.local_folder, rel)
            if not os.path.isfile(local_fp):
                continue
            mt = entry.get("ModTime", "")
            if not mt:
                continue
            try:
                remote_ts = datetime.datetime.fromisoformat(mt.replace("Z", "+00:00")).timestamp()
                local_ts = os.path.getmtime(local_fp)
                if remote_ts - local_ts > 5.0:
                    newer.append((rel, mt))
            except Exception:
                continue
        return newer

    def _fetch_json(self, remote_path, tmpdir, what):
        """Download and parse a remote JSON file. None if it doesn't exist yet or is unreadable."""
        tmp_file = os.path.join(tmpdir, "remote.json")
        dl = self._rclone(["rclone", "copyto", remote_path, tmp_file], timeout=60)
        if not os.path.exists(tmp_file):
            if dl.returncode != 0 and "not found" not in (dl.stderr or "").lower():
                raise RuntimeError(dl.stderr.strip() or f"Failed to fetch remote {what}")
            return None
        try:
            with open(tmp_file, "r", encoding="utf-8", errors="replace") as f:
                return json.load(f)
        except ValueError:
            return None

    def _upload_json(self, data, remote_path, tmpdir, what):
        tmp_file = os.path.join(tmpdir, "upload.json")
        with open(tmp_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        ul = self._rclone(["rclone", "copyto", tmp_file, remote_path], timeout=60)
        if ul.returncode != 0:
            raise RuntimeError(ul.stderr.strip() or f"Failed to upload {what}")

    def _sync_wordlog(self):
        local_data = self._wordlog
        if local_data is None:
            local_data = load_json_file(os.path.join(self.local_folder, ".project_wordlog.json")) or {}
        remote_path = _remote_wordlog_path(self.remote_target)
        with tempfile.TemporaryDirectory() as tmpdir:
            remote = self._fetch_json(remote_path, tmpdir, "wordlog")
            if isinstance(remote, dict):
                self.remote_wordlog = remote
                local_data = merge_wordlog_dicts(local_data, remote, self.base_wordlog)
            if local_data:
                self._upload_json(local_data, remote_path, tmpdir, "merged wordlog")
                self.uploaded_wordlog = local_data

    def _sync_dictionary(self):
        local_raw = load_json_file(get_config_file_path(PROFILE["dict_filename"]), expect=(list, dict))
        remote_path = _remote_dict_path(self.remote_target)
        with tempfile.TemporaryDirectory() as tmpdir:
            self.remote_words = _extract_words(self._fetch_json(remote_path, tmpdir, "dictionary"))
            merged = merge_dict_words(_extract_words(local_raw), self.remote_words)
            if merged:
                out = {"words": merged} if isinstance(local_raw, dict) else merged
                self._upload_json(out, remote_path, tmpdir, "dictionary")

    def run(self):
        if not shutil.which("rclone"):
            self.failed.emit("rclone is not installed.")
            return
        try:
            newer = []
            try:
                newer = self._check_remote_newer_files()
                if newer:
                    self.conflict_warning.emit(newer)
            except Exception:
                pass

            warnings = []
            try:
                self._sync_wordlog()
            except Exception as wl_err:
                warnings.append(f"wordlog sync warning: {wl_err}")

            cmd = [
                "rclone", "copy", "--update", self.local_folder, self.remote_target,
                *RCLONE_FILTER_ARGS,
            ]
            res = self._rclone(cmd, timeout=600)
            if res.returncode == 0:
                try:
                    self._sync_dictionary()
                except Exception as sync_err:
                    warnings.append(f"dictionary sync warning: {sync_err}")
                msg = f"Backed up + synced wordlog & dictionary to {self.remote_target}"
                if newer:
                    msg += f" ({len(newer)} remote-newer file(s) kept untouched)"
                if warnings:
                    msg += f" ({'; '.join(warnings)})"
                self.finished_ok.emit(msg)
            else:
                self.failed.emit(res.stderr.strip() or "rclone returned an error")
        except Exception as e:
            self.failed.emit(str(e))


class RcloneDryRunWorker(_RcloneWorker):
    finished_ok = Signal(str)
    failed = Signal(str)

    def __init__(self, local_folder, remote_target):
        super().__init__()
        self.local_folder = local_folder
        self.remote_target = remote_target

    def run(self):
        if not shutil.which("rclone"):
            self.failed.emit("rclone is not installed.")
            return
        if not self.remote_target:
            self.failed.emit("No rclone destination configured.")
            return
        try:
            cmd = [
                "rclone", "copy", "--dry-run", "--update",
                self.local_folder, self.remote_target,
                *RCLONE_FILTER_ARGS,
            ]
            res = self._rclone(cmd, timeout=60)
            if res.returncode != 0:
                self.failed.emit((res.stderr or res.stdout or "").strip() or "Dry-run failed")
                return
            combined = "\n".join(p for p in (res.stderr.strip(), res.stdout.strip()) if p)
            self.finished_ok.emit(combined or "No files would be uploaded (remote is already up to date).")
        except Exception as e:
            self.failed.emit(str(e))
