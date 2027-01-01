"""Per-file cursor memory and next-step breadcrumbs.

Kept free of Qt so the Plasma widget can run tracker.py with the system Python.
"""
import datetime
import os

from edition import PROFILE, atomic_write_json, get_config_file_path, load_json_file


# ---------------------------------------------------------------------------
# Local UI state (cursor memory + breadcrumbs) — never synced in wordlog
# ---------------------------------------------------------------------------

def get_local_state_path():
    return get_config_file_path(f"{PROFILE['desktop_id']}_state.json")


def load_local_state():
    data = load_json_file(get_local_state_path())
    if data is not None and isinstance(data.get("projects"), dict):
        return data
    return {"projects": {}}


def _save_local_state(state):
    try:
        atomic_write_json(get_local_state_path(), state, indent=2)
    except OSError:
        pass


def _project_key(root_folder):
    return os.path.realpath(root_folder) if root_folder else ""


def _norm_rel(rel_path):
    return (rel_path or "").replace("\\", "/").lstrip("/")


def _ensure_project_bucket(state, root_folder):
    key = _project_key(root_folder)
    projects = state.setdefault("projects", {})
    bucket = projects.setdefault(key, {"cursors": {}, "breadcrumbs": {}, "active_rel": ""})
    bucket.setdefault("cursors", {})
    bucket.setdefault("breadcrumbs", {})
    bucket.setdefault("active_rel", "")
    return bucket


def save_local_cursor_pos(root_folder, rel_path, line, col=0, scroll=0):
    rel = _norm_rel(rel_path)
    if not root_folder or not rel:
        return
    state = load_local_state()
    bucket = _ensure_project_bucket(state, root_folder)
    bucket["cursors"][rel] = {
        "line": max(1, int(line or 1)),
        "col": max(0, int(col or 0)),
        "scroll": max(0, int(scroll or 0)),
    }
    bucket["active_rel"] = rel
    _save_local_state(state)


def get_local_cursor_pos(root_folder, rel_path):
    rel = _norm_rel(rel_path)
    if not root_folder or not rel:
        return None
    state = load_local_state()
    bucket = state.get("projects", {}).get(_project_key(root_folder))
    if not isinstance(bucket, dict):
        return None
    entry = bucket.get("cursors", {}).get(rel)
    if not isinstance(entry, dict):
        return None
    return {
        "line": max(1, int(entry.get("line", 1) or 1)),
        "col": max(0, int(entry.get("col", 0) or 0)),
        "scroll": max(0, int(entry.get("scroll", 0) or 0)),
    }


def prune_local_cursor_state(root_folder, valid_rels):
    if not root_folder:
        return 0
    valid = {_norm_rel(r) for r in (valid_rels or []) if r}
    state = load_local_state()
    bucket = state.get("projects", {}).get(_project_key(root_folder))
    if not isinstance(bucket, dict):
        return 0
    removed = 0
    cursors = bucket.get("cursors", {})
    for rel in list(cursors.keys()):
        if rel not in valid:
            cursors.pop(rel, None)
            removed += 1
    crumbs = bucket.get("breadcrumbs", {})
    for rel in list(crumbs.keys()):
        if rel not in valid:
            crumbs.pop(rel, None)
            removed += 1
    if bucket.get("active_rel") and bucket["active_rel"] not in valid:
        bucket["active_rel"] = ""
    if removed:
        _save_local_state(state)
    return removed


def save_file_breadcrumb(root_folder, rel_path, next_step, when_where=""):
    rel = _norm_rel(rel_path)
    if not root_folder or not rel:
        return
    state = load_local_state()
    bucket = _ensure_project_bucket(state, root_folder)
    ns = (next_step or "").strip()
    ww = (when_where or "").strip()
    if not ns and not ww:
        bucket["breadcrumbs"].pop(rel, None)
    else:
        bucket["breadcrumbs"][rel] = {
            "next_step": ns,
            "when_where": ww,
            "updated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        }
        bucket["active_rel"] = rel
    _save_local_state(state)


def get_file_breadcrumb(root_folder, rel_path):
    rel = _norm_rel(rel_path)
    if not root_folder or not rel:
        return None
    state = load_local_state()
    bucket = state.get("projects", {}).get(_project_key(root_folder))
    if not isinstance(bucket, dict):
        return None
    entry = bucket.get("breadcrumbs", {}).get(rel)
    if not isinstance(entry, dict):
        return None
    return {
        "next_step": str(entry.get("next_step", "") or ""),
        "when_where": str(entry.get("when_where", "") or ""),
        "updated_at": str(entry.get("updated_at", "") or ""),
    }


def get_active_project_breadcrumb(root_folder):
    if not root_folder:
        return None
    state = load_local_state()
    bucket = state.get("projects", {}).get(_project_key(root_folder))
    if not isinstance(bucket, dict):
        return None
    crumbs = bucket.get("breadcrumbs", {})
    if not isinstance(crumbs, dict) or not crumbs:
        return None
    active_rel = bucket.get("active_rel", "")
    rel = active_rel if active_rel in crumbs else max(
        crumbs.keys(),
        key=lambda r: str(crumbs[r].get("updated_at", "")) if isinstance(crumbs[r], dict) else "",
    )
    entry = crumbs.get(rel)
    if not isinstance(entry, dict):
        return None
    ns = str(entry.get("next_step", "") or "").strip()
    if not ns:
        return None
    cur = bucket.get("cursors", {}).get(rel, {})
    return {
        "rel_path": rel,
        "next_step": ns,
        "when_where": str(entry.get("when_where", "") or "").strip(),
        "line": max(1, int(cur.get("line", 1) or 1)) if isinstance(cur, dict) else 1,
    }
