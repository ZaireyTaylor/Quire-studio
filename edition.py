import hashlib
import json
import os
import shutil
import sys


def _read_edition_file(directory):
    if not directory:
        return None
    fp = os.path.join(directory, "edition_config.json")
    if os.path.isfile(fp):
        try:
            with open(fp, "r", encoding="utf-8") as f:
                val = str(json.load(f).get("edition", "")).strip().lower()
            if val in ("personal", "public"):
                return val
        except Exception:
            pass
    return None


def detect_edition():
    env_val = (os.environ.get("QUIRE_EDITION") or os.environ.get("SCRIPTORIUM_EDITION") or "").strip().lower()
    if env_val in ("personal", "public"):
        return env_val
    candidates = [
        os.path.dirname(os.path.abspath(sys.executable)),
        getattr(sys, "_MEIPASS", ""),
        os.path.dirname(os.path.abspath(__file__)),
    ]
    for d in candidates:
        found = _read_edition_file(d)
        if found:
            return found
    return "personal"


def get_config_dir(platform_name=None, env=None):
    """Return the native per-user configuration directory for Quire."""
    plat = (platform_name or sys.platform).lower()
    env_map = os.environ if env is None else env
    if plat.startswith("win"):
        base = (env_map.get("APPDATA") or "").strip() or os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
        return os.path.join(base, "Quire")
    if plat == "darwin":
        return os.path.join(os.path.expanduser("~"), "Library", "Application Support", "Quire")
    xdg = (env_map.get("XDG_CONFIG_HOME") or "").strip()
    return os.path.expanduser(xdg) if xdg else os.path.expanduser("~/.config")


def get_config_file_path(filename, platform_name=None, env=None):
    """Return the full OS-native path for a Quire config/data file."""
    return os.path.join(get_config_dir(platform_name=platform_name, env=env), filename)


def subprocess_kwargs(platform_name=None):
    """Return extra subprocess keyword args to suppress console flashes on Windows."""
    plat = (platform_name or sys.platform).lower()
    if plat.startswith("win"):
        return {"creationflags": 0x08000000}
    return {}


def default_serif_font(platform_name=None):
    """Return an OS-appropriate default serif font family."""
    plat = (platform_name or sys.platform).lower()
    if plat.startswith("win") or plat == "darwin":
        return "Times New Roman"
    return "Liberation Serif"


def default_mono_font(platform_name=None):
    """Return an OS-appropriate default monospace font family."""
    plat = (platform_name or sys.platform).lower()
    if plat.startswith("win"):
        return "Consolas"
    if plat == "darwin":
        return "Menlo"
    return "Monospace"


def migrate_legacy_config_file(target_path, legacy_filename):
    """Copy a legacy ~/.config/scriptorium* file to its Quire path once if missing."""
    if not target_path or not legacy_filename or os.path.exists(target_path):
        return False
    cfg_dir = os.path.abspath(get_config_dir())
    target_dir = os.path.dirname(os.path.abspath(target_path))
    if target_dir != cfg_dir:
        return False
    legacy_path = os.path.join(cfg_dir, legacy_filename)
    if not os.path.isfile(legacy_path):
        return False
    try:
        os.makedirs(cfg_dir, exist_ok=True)
        shutil.copy2(legacy_path, target_path)
        return True
    except OSError:
        return False


def get_edition_profile(edition=None):
    ed = (edition or detect_edition()).strip().lower()
    if ed == "public":
        return {
            "edition": "public",
            "is_public": True,
            "app_name": "Quire Studio",
            "desktop_id": "quire-studio",
            "icon_filename": "quire-studio.svg",
            "widget_header": "QUIRE STUDIO",
            "binary_name": "QuireStudio",
            "widget_binary_name": "QuireStudioWidget",
            "cfg_filename": "quire-studio.json",
            "dict_filename": "quire-studio_dict.json",
            "legacy_cfg_filename": "scriptorium-public.json",
            "legacy_dict_filename": "scriptorium-public_dict.json",
            "book_window_title": "Quire Studio — Novel Studio",
            "uni_window_title": "Quire Studio — Academic Writing Studio",
            "campaign_window_title": "Quire Studio — TTRPG Campaign Studio",
            "journal_window_title": "Quire Studio — Daily Journal",
            "academic_menu": "Academic Tools",
            "academic_export_label": "Academic Essay Format (12pt, Double-Spaced, Cover Page & References)",
            "default_institution": "",
            "paper_placeholder": "e.g. ENG 101: Academic Writing",
            "academic_preset_pdf": "Academic APA Essay (PDF, A4)",
            "academic_preset_docx": "Academic APA Essay (DOCX)",
            "starter_uni_folder": "University Coursework",
            "welcome_subtitle": (
                "Distraction-free writing studio for novels, university coursework, TTRPG campaigns, and daily journaling.\n"
                "Open an existing folder or start a new project below."
            ),
            "cloud_placeholder": "e.g. remote:Quire/Backup",
            "sync_devices_hint": "possibly edited on another device",
            "contraction_hint": "expand in formal academic essays",
            "review_academic_preset": "Academic & Argument Review",
            "review_academic_prompt": (
                "Review this university assessment draft for clarity and structure. "
                "Evaluate thesis clarity, paragraph structure, academic register, evidence/citation flow, and alignment with the rubric. "
                "Do not rewrite the essay; give clear, structured feedback."
            ),
            "help_uni_heading": "University Assessment Mode (`Mode` Menu)",
            "help_uni_export": "**Academic Export (`Ctrl+E`)**: Generates a 12pt double-spaced `.pdf` or `.docx` with an optional cover page, assessable word count, and References on a new final page.",
            "repo_url": "https://github.com/ZaireyTaylor/Quire-studio",
            "crash_log_filename": "quire-studio_crash.log",
            "local_bug_log_filename": "quire-studio_bugs.md",
        }
    return {
        "edition": "personal",
        "is_public": False,
        "app_name": "Quire Personal",
        "desktop_id": "quire",
        "icon_filename": "quire.svg",
        "widget_header": "QUIRE PERSONAL",
        "binary_name": "QuirePersonal",
        "widget_binary_name": "QuirePersonalWidget",
        "cfg_filename": "quire.json",
        "dict_filename": "quire_dict.json",
        "legacy_cfg_filename": "scriptorium.json",
        "legacy_dict_filename": "scriptorium_dict.json",
        "book_window_title": "Quire Personal — Novel Studio",
        "uni_window_title": "Quire Personal — Massey University Assessment Studio",
        "campaign_window_title": "Quire Personal — TTRPG Campaign Studio",
        "journal_window_title": "Quire Personal — Daily Journal",
        "academic_menu": "Academic (Massey)",
        "academic_export_label": "Massey Academic Format (12pt, Double-Spaced, Cover Page & References)",
        "default_institution": "Massey University",
        "paper_placeholder": "e.g. 230.111 Tu Kupu: Writing and Inquiry",
        "academic_preset_pdf": "Massey APA Essay (PDF, A4)",
        "academic_preset_docx": "Massey APA Essay (DOCX)",
        "starter_uni_folder": "Massey Coursework",
        "welcome_subtitle": (
            "Distraction-free writing studio for novels, Massey University coursework, TTRPG campaigns, and daily journaling.\n"
            "Open an existing folder or start a new project below."
        ),
        "cloud_placeholder": "e.g. gdrive:Quire/Backup",
        "sync_devices_hint": "possibly edited on CachyOS or Bazzite",
        "contraction_hint": "expand in formal Massey essays",
        "review_academic_preset": "Massey Academic & Argument Review",
        "review_academic_prompt": (
            "Review this Massey University assessment draft in New Zealand English. "
            "Evaluate thesis clarity, paragraph structure, academic register, evidence/citation flow, and alignment with the rubric. "
            "Do not rewrite the essay; give clear, structured feedback."
        ),
        "help_uni_heading": "Massey University Assessment Mode (`Mode` Menu)",
        "help_uni_export": "**Massey Export (`Ctrl+E`)**: Generates a 12pt double-spaced `.pdf` or `.docx` with an automatic Massey cover page, assessable word count, and References on a new final page.",
        "repo_url": "https://github.com/ZaireyTaylor/Quire-studio",
        "crash_log_filename": "quire_crash.log",
        "local_bug_log_filename": "quire_bugs.md",
    }


EDITION = detect_edition()
IS_PUBLIC = (EDITION == "public")
PROFILE = get_edition_profile(EDITION)


def load_personal_overlay():
    """Load optional untracked personal lore/themes/presets overlay (always {} in Public/Studio)."""
    if IS_PUBLIC:
        return {}
    candidates = [
        os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "personal_overlay.json"),
        os.path.join(getattr(sys, "_MEIPASS", ""), "personal_overlay.json") if getattr(sys, "_MEIPASS", "") else "",
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "personal_overlay.json"),
        get_config_file_path("quire_personal.json"),
    ]
    for fp in candidates:
        if fp and os.path.isfile(fp):
            try:
                with open(fp, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    return data
            except Exception:
                continue
    return {}


def atomic_write_text(path, text):
    """Write UTF-8 text atomically via a sibling temp file and os.replace.

    Symlinks are followed so the link survives, and existing file permissions are kept.
    """
    if os.path.islink(path):
        path = os.path.realpath(path)
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp_path = f"{path}.{os.getpid()}.tmp"
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
        if os.path.exists(path):
            try:
                shutil.copymode(path, tmp_path)
            except OSError:
                pass
        os.replace(tmp_path, path)
    except Exception:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        raise


def read_text_file(path):
    """Read a text file without losing characters when it isn't UTF-8.

    Falls back to UTF-16 (by BOM), then Windows-1252, then Latin-1. Line endings
    are normalised to "\\n" like Python's text mode.
    """
    with open(path, "rb") as f:
        raw = f.read()
    encodings = ["utf-8-sig", "cp1252"]
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        encodings.insert(0, "utf-16")
    text = None
    for enc in encodings:
        try:
            text = raw.decode(enc)
            break
        except UnicodeError:
            continue
    if text is None:
        text = raw.decode("latin-1")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def load_json_file(path, expect=dict, on_corrupt=None):
    """Load JSON, or return None if the file is missing or unusable.

    An unreadable file is copied to `<name>.corrupt-<hash>` first, so a later save
    can't destroy the only copy. `on_corrupt` is called with the copy's path.
    """
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError:
        return None
    try:
        data = json.loads(raw.decode("utf-8"))
        if isinstance(data, expect):
            return data
    except ValueError:
        pass
    if not raw.strip():
        return None
    keep = f"{path}.corrupt-{hashlib.sha256(raw).hexdigest()[:8]}"
    try:
        if not os.path.exists(keep):
            with open(keep, "wb") as f:
                f.write(raw)
    except OSError:
        return None
    if on_corrupt is not None:
        on_corrupt(keep)
    return None


def atomic_write_json(path, data, indent=2):
    """Write JSON atomically via a sibling temp file and os.replace."""
    atomic_write_text(path, json.dumps(data, indent=indent))
