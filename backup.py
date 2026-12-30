import copy
import datetime
import json
import os
import shutil
import subprocess
import tempfile
from PySide6.QtCore import QThread, Signal
from edition import PROFILE, get_config_file_path, subprocess_kwargs

RCLONE_FILTER_ARGS = [
    "--filter", "+ /.notes/**",
    "--filter", "+ /.project_wordlog.json",
    "--filter", "- .*/**",
    "--filter", "- .*",
    "--filter", "+ *.[mM][dD]",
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


class RcloneReconnectWorker(QThread):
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
            res = subprocess.run(
                ["rclone", "config", "reconnect", self.remote_name, "--auto-confirm"],
                input="y\ny\n",
                capture_output=True,
                text=True,
                timeout=180,
                **subprocess_kwargs(),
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

def merge_wordlog_dicts(local_data, remote_data):
    """Merge local and remote .project_wordlog.json dicts without losing history or goals."""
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

    # Sorted union of ignored_files and lecture_notes
    loc_ign = loc.get("ignored_files", []) if isinstance(loc.get("ignored_files"), list) else []
    rem_ign = rem.get("ignored_files", []) if isinstance(rem.get("ignored_files"), list) else []
    merged["ignored_files"] = sorted(set(loc_ign) | set(rem_ign))

    loc_lec = loc.get("lecture_notes", []) if isinstance(loc.get("lecture_notes"), list) else []
    rem_lec = rem.get("lecture_notes", []) if isinstance(rem.get("lecture_notes"), list) else []
    merged["lecture_notes"] = sorted(set(loc_lec) | set(rem_lec))

    # Preserve local chapter_order, append any remote-only items
    loc_ord = loc.get("chapter_order", []) if isinstance(loc.get("chapter_order"), list) else []
    rem_ord = rem.get("chapter_order", []) if isinstance(rem.get("chapter_order"), list) else []
    ord_out = list(loc_ord)
    seen_ord = set(ord_out)
    for p in rem_ord:
        if p not in seen_ord:
            seen_ord.add(p)
            ord_out.append(p)
    merged["chapter_order"] = ord_out

    # Merge per-file metadata dicts keeping local values for shared keys
    for dkey in ("file_totals", "file_statuses", "word_caps", "due_dates"):
        ld = copy.deepcopy(loc.get(dkey, {})) if isinstance(loc.get(dkey), dict) else {}
        rd = rem.get(dkey, {}) if isinstance(rem.get(dkey), dict) else {}
        for fk, fv in rd.items():
            if fk not in ld:
                ld[fk] = copy.deepcopy(fv)
        merged[dkey] = ld

    return merged

class CloudBackupWorker(QThread):
    finished_ok = Signal(str)
    failed = Signal(str)
    conflict_warning = Signal(list)

    def __init__(self, local_folder, remote_target):
        super().__init__()
        self.local_folder = local_folder
        self.remote_target = remote_target

    def _check_remote_newer_files(self):
        res = subprocess.run(["rclone", "lsjson", "--recursive", self.remote_target], capture_output=True, text=True, timeout=60, **subprocess_kwargs())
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

    def _sync_wordlog(self):
        local_wl = os.path.join(self.local_folder, ".project_wordlog.json")
        remote_wl = _remote_wordlog_path(self.remote_target)
        local_data = {}
        if os.path.exists(local_wl):
            try:
                with open(local_wl, "r", encoding="utf-8", errors="replace") as f:
                    local_data = json.load(f)
            except Exception:
                local_data = {}

        remote_data = None
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_file = os.path.join(tmpdir, ".project_wordlog.json")
            dl = subprocess.run(["rclone", "copyto", remote_wl, tmp_file], capture_output=True, text=True, timeout=60, **subprocess_kwargs())
            if os.path.exists(tmp_file):
                try:
                    with open(tmp_file, "r", encoding="utf-8", errors="replace") as f:
                        remote_data = json.load(f)
                except Exception:
                    remote_data = None
            elif dl.returncode != 0 and "not found" not in (dl.stderr or "").lower():
                raise RuntimeError(dl.stderr.strip() or "Failed to fetch remote wordlog")

            merged = merge_wordlog_dicts(local_data, remote_data) if remote_data is not None else local_data
            if merged != local_data or (remote_data is not None and not os.path.exists(local_wl)):
                with open(local_wl, "w", encoding="utf-8") as f:
                    json.dump(merged, f, indent=2)
            if os.path.exists(local_wl):
                ul = subprocess.run(["rclone", "copyto", local_wl, remote_wl], capture_output=True, text=True, timeout=60, **subprocess_kwargs())
                if ul.returncode != 0:
                    raise RuntimeError(ul.stderr.strip() or "Failed to upload merged wordlog")

    def _sync_dictionary(self):
        df = PROFILE["dict_filename"]
        local_dict = get_config_file_path(df)
        remote_dict = _remote_dict_path(self.remote_target)

        local_raw = []
        local_words = []
        if os.path.exists(local_dict):
            try:
                with open(local_dict, "r", encoding="utf-8", errors="replace") as f:
                    local_raw = json.load(f)
                local_words = _extract_words(local_raw)
            except Exception:
                local_words = []

        remote_words = []
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_file = os.path.join(tmpdir, df)
            dl = subprocess.run(["rclone", "copyto", remote_dict, tmp_file], capture_output=True, text=True, timeout=60, **subprocess_kwargs())
            if os.path.exists(tmp_file):
                try:
                    with open(tmp_file, "r", encoding="utf-8", errors="replace") as f:
                        remote_words = _extract_words(json.load(f))
                except Exception:
                    remote_words = []
            elif dl.returncode != 0 and "not found" not in (dl.stderr or "").lower():
                raise RuntimeError(dl.stderr.strip() or "Failed to fetch remote dictionary")

            merged = merge_dict_words(local_words, remote_words)
            if merged != local_words or not os.path.exists(local_dict):
                os.makedirs(os.path.dirname(local_dict), exist_ok=True)
                out_data = {"words": merged} if isinstance(local_raw, dict) else merged
                with open(local_dict, "w", encoding="utf-8") as f:
                    json.dump(out_data, f, indent=2)

            if merged:
                ul = subprocess.run(["rclone", "copyto", local_dict, remote_dict], capture_output=True, text=True, timeout=60, **subprocess_kwargs())
                if ul.returncode != 0:
                    raise RuntimeError(ul.stderr.strip() or "Failed to upload dictionary")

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
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=180, **subprocess_kwargs())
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


class RcloneDryRunWorker(QThread):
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
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=60, **subprocess_kwargs())
            if res.returncode != 0:
                self.failed.emit((res.stderr or res.stdout or "").strip() or "Dry-run failed")
                return
            combined = "\n".join(p for p in (res.stderr.strip(), res.stdout.strip()) if p)
            self.finished_ok.emit(combined or "No files would be uploaded (remote is already up to date).")
        except Exception as e:
            self.failed.emit(str(e))
