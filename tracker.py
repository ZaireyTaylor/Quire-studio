import datetime
import json
import math
import os
import time

from edition import atomic_write_json, load_json_file
from formatting import strip_alignment_tags, strip_inline_markers, strip_non_assessable_sections

DEFAULT_IDLE_SECONDS = 15.0
DEFAULT_STREAK_MIN_WORDS = 50
STAGES = ["In progress", "First draft completed", "To be edited/revised", "Done"]
UNI_STAGES = ["Researching", "Outlining", "Drafting", "Editing", "Submitted"]
CAMPAIGN_STAGES = ["Idea", "Prepping", "Ready to Run", "Played", "Archived"]
JOURNAL_STAGES = ["Reflection", "Gratitude", "Idea", "Milestone", "Pinned"]
SCREENPLAY_STAGES = ["Outline", "First Pass", "Polish", "Locked"]
SHORT_STORY_STAGES = ["Drafting", "Revising", "Submitting", "Accepted", "Published"]
RESEARCH_STAGES = ["Lit Review", "Outlining", "Drafting", "Peer Review", "Final"]
POETRY_STAGES = ["Seed", "Draft", "Shaping", "Finished"]
BLOG_STAGES = ["Pitch", "Drafting", "Scheduled", "Published"]
WIKI_STAGES = ["Stub", "Growing", "Evergreen", "Archived"]
NARRATIVE_STAGES = ["Blocked", "Drafting", "VO Ready", "Shipped"]
ALL_MODE_STAGES = (
    STAGES + UNI_STAGES + CAMPAIGN_STAGES + JOURNAL_STAGES +
    SCREENPLAY_STAGES + SHORT_STORY_STAGES + RESEARCH_STAGES +
    POETRY_STAGES + BLOG_STAGES + WIKI_STAGES + NARRATIVE_STAGES
)

def count_words(text, exclude_references=False, exclude_cover=False):
    cleaned = text
    if exclude_references or exclude_cover:
        cleaned = strip_non_assessable_sections(cleaned, exclude_references=exclude_references, exclude_cover=exclude_cover)
    cleaned = strip_inline_markers(cleaned)
    return len(strip_alignment_tags(cleaned).split())

def compute_streak_from_daily(daily_words_map, min_words=DEFAULT_STREAK_MIN_WORDS, grace_days_per_week=0):
    """Compute current/longest streak from {ISO date: word count} using a minimum daily threshold.

    When `grace_days_per_week` is 1 or 2, up to that many missed days per ISO
    calendar week preserve an active streak instead of resetting it to 0.
    `days_written_this_month` counts any day in the current month with words > 0.
    """
    thresh = max(1, int(min_words))
    grace_limit = max(0, min(2, int(grace_days_per_week or 0)))
    daily_map = {}
    active_dates = set()
    today = datetime.date.today()
    days_written_this_month = 0
    for d_key, raw_tot in (daily_words_map or {}).items():
        try:
            ed = datetime.date.fromisoformat(str(d_key))
        except ValueError:
            continue
        tot = int(raw_tot or 0)
        daily_map[str(d_key)] = tot
        if tot >= thresh:
            active_dates.add(ed)
        if tot > 0 and ed.year == today.year and ed.month == today.month:
            days_written_this_month += 1

    # Current streak allowing up to `grace_limit` missed days per ISO week
    cur_streak = 0
    if grace_limit == 0:
        probe = today if today in active_dates else (today - datetime.timedelta(days=1))
        while probe in active_dates:
            cur_streak += 1
            probe -= datetime.timedelta(days=1)
    else:
        grace_used = {}
        earliest = min(active_dates) if active_dates else today
        probe = today if today in active_dates else (today - datetime.timedelta(days=1))
        # Allow skipping today without consuming a grace day if yesterday was active
        while probe >= earliest:
            if probe in active_dates:
                cur_streak += 1
                probe -= datetime.timedelta(days=1)
                continue
            wk = probe.isocalendar()[:2]
            used = grace_used.get(wk, 0)
            if used < grace_limit and cur_streak >= 0:
                # Only bridge a missed day if there is an active day earlier
                if any(d < probe for d in active_dates):
                    grace_used[wk] = used + 1
                    probe -= datetime.timedelta(days=1)
                    continue
            break

    longest = 0
    run = 0
    prev = None
    grace_used_long = {}
    for d in sorted(active_dates):
        if prev is None:
            run = 1
        else:
            gap = (d - prev).days
            if gap == 1:
                run += 1
            elif grace_limit > 0 and gap > 1:
                ok = True
                temp_used = dict(grace_used_long)
                step = prev + datetime.timedelta(days=1)
                while step < d:
                    wk = step.isocalendar()[:2]
                    if temp_used.get(wk, 0) >= grace_limit:
                        ok = False
                        break
                    temp_used[wk] = temp_used.get(wk, 0) + 1
                    step += datetime.timedelta(days=1)
                if ok:
                    grace_used_long = temp_used
                    run += 1
                else:
                    grace_used_long = {}
                    run = 1
            else:
                run = 1
        longest = max(longest, run)
        prev = d

    fresh_start_hint = ""
    if cur_streak == 0:
        if today.day == 1:
            fresh_start_hint = "Fresh month — today is a clean day one."
        elif today.weekday() == 0:
            fresh_start_hint = "New week — a clean slate to begin."

    return {
        "current_streak": cur_streak,
        "longest_streak": longest,
        "active_days": len(active_dates),
        "days_written_this_month": days_written_this_month,
        "grace_days_per_week": grace_limit,
        "fresh_start_hint": fresh_start_hint,
        "daily_map": daily_map,
        "min_words": thresh,
    }


def get_app_wide_streak_stats(project_folders, min_words=DEFAULT_STREAK_MIN_WORDS, current_tracker=None, grace_days_per_week=0):
    """Aggregate daily word counts across all known project folders and compute streak stats."""
    seen = set()
    combined = {}
    cur_real = os.path.realpath(current_tracker.root_folder) if current_tracker is not None else None

    def _add_daily_dict(daily_dict):
        if not isinstance(daily_dict, dict):
            return
        for d_key, entry in daily_dict.items():
            if not isinstance(entry, dict):
                continue
            tot = int(entry.get("words", 0) or 0) + int(entry.get("backlog_words", 0) or 0)
            if tot > 0:
                combined[str(d_key)] = combined.get(str(d_key), 0) + tot
            else:
                combined.setdefault(str(d_key), 0)

    if current_tracker is not None and cur_real:
        seen.add(cur_real)
        _add_daily_dict(current_tracker.data.get("daily", {}))

    for fp in (project_folders or []):
        if not fp or not isinstance(fp, str):
            continue
        if not os.path.isdir(fp):
            continue
        real_p = os.path.realpath(fp)
        if real_p in seen:
            continue
        seen.add(real_p)
        log_p = os.path.join(real_p, ".project_wordlog.json")
        if not os.path.isfile(log_p):
            continue
        try:
            with open(log_p, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                _add_daily_dict(data.get("daily", {}))
        except Exception:
            continue

    res = compute_streak_from_daily(combined, min_words=min_words, grace_days_per_week=grace_days_per_week)
    res["project_count"] = len(seen)
    return res


def format_duration(seconds):
    mins = int(round(seconds / 60.0))
    if mins < 1:
        return "< 1 min"
    hours, rem_mins = divmod(mins, 60)
    return f"{hours}h {rem_mins}m" if hours > 0 else f"{mins} min"

class ProjectTracker:
    def __init__(self, root_folder, idle_timeout=DEFAULT_IDLE_SECONDS, mode="book"):
        self.root_folder = os.path.abspath(root_folder)
        self.log_path = os.path.join(self.root_folder, ".project_wordlog.json")
        self.data = self._load()
        self.last_key_ts = None
        self.active_seconds = 0.0
        self.session_words = 0
        self.session_seconds = 0.0
        self.sprint_active = False
        self.sprint_remaining_secs = 0.0
        self.sprint_total_secs = 0.0
        self.sprint_words = 0
        self.is_paused = False
        self.idle_timeout = float(idle_timeout)
        self.mode = mode

    def _load(self):
        self.recovered_log_copy = ""

        def _kept(copy_path):
            self.recovered_log_copy = copy_path

        d = load_json_file(self.log_path, on_corrupt=_kept) or {}
        d.setdefault("daily_goal", 500)
        d.setdefault("weekly_goal", 2500)
        d.setdefault("book_goal", 100000)
        d.setdefault("writing_days_per_week", 5)
        d.setdefault("finish_date", "")
        d.setdefault("daily_time_goal_minutes", 45)
        d.setdefault("file_totals", {})
        d.setdefault("file_statuses", {})
        d.setdefault("ignored_files", [])
        d.setdefault("lecture_notes", [])
        d.setdefault("chapter_order", [])
        d.setdefault("word_caps", {})
        d.setdefault("due_dates", {})
        d.setdefault("daily", {})
        d.setdefault("sprint_history", [])
        return d

    def save(self):
        atomic_write_json(self.log_path, self.data, indent=2)

    def record_keystroke(self):
        if self.is_paused:
            return
        now = time.time()
        if self.last_key_ts is not None:
            gap = now - self.last_key_ts
            if 0 < gap <= self.idle_timeout:
                self.active_seconds += gap
                self.session_seconds += gap
        self.last_key_ts = now

    def seconds_since_last_keystroke(self):
        if self.last_key_ts is None:
            return float("inf")
        return max(0.0, time.time() - self.last_key_ts)

    @property
    def last_keystroke_ts(self):
        return self.last_key_ts

    def is_idle_paused(self):
        if self.is_paused or self.last_key_ts is None or self.idle_timeout <= 0:
            return False
        return (time.time() - self.last_key_ts) > self.idle_timeout

    def toggle_pause(self):
        if not self.is_paused:
            self.flush_time()
            self.is_paused = True
            self.last_key_ts = None
        else:
            self.is_paused = False
            self.last_key_ts = None
        return self.is_paused

    def flush_time(self):
        if self.active_seconds <= 0:
            return
        today_str = datetime.date.today().isoformat()
        entry = self.data["daily"].get(today_str, {"words": 0, "seconds": 0.0, "goal_hit_seconds": None})
        entry["seconds"] = entry.get("seconds", 0.0) + self.active_seconds
        self.active_seconds = 0.0
        self.data["daily"][today_str] = entry
        self.save()

    def get_ordered_chapters(self, rel_paths):
        order = self.data.get("chapter_order", [])
        order_map = {p: idx for idx, p in enumerate(order)}
        return sorted(rel_paths, key=lambda p: (order_map.get(p, 999999), p))

    def move_chapter(self, rel_path, direction, all_sibling_paths):
        ordered = self.get_ordered_chapters(all_sibling_paths)
        if rel_path not in ordered:
            return
        idx = ordered.index(rel_path)
        new_idx = idx + direction
        if new_idx < 0 or new_idx >= len(ordered):
            return
        ordered[idx], ordered[new_idx] = ordered[new_idx], ordered[idx]
        full_order = [p for p in self.data.get("chapter_order", []) if p not in set(ordered)]
        full_order.extend(ordered)
        self.data["chapter_order"] = full_order
        self.save()

    def set_chapter_order(self, ordered_paths):
        self.data["chapter_order"] = list(ordered_paths)
        self.save()

    def is_ignored(self, rel_path):
        return rel_path in self.data.get("ignored_files", [])

    def toggle_ignore(self, rel_path):
        ignored = self.data.setdefault("ignored_files", [])
        if rel_path in ignored:
            ignored.remove(rel_path)
            now_ignored = False
        else:
            ignored.append(rel_path)
            now_ignored = True
        self.save()
        return now_ignored

    def is_lecture_note(self, rel_path):
        if not rel_path:
            return False
        if rel_path in self.data.get("lecture_notes", []):
            return True
        parts = [p.lower() for p in rel_path.replace("\\", "/").split("/")[:-1]]
        return "lecture notes" in parts

    def set_lecture_note(self, rel_path, enabled=True):
        notes = self.data.setdefault("lecture_notes", [])
        if enabled:
            if rel_path not in notes:
                notes.append(rel_path)
        else:
            if rel_path in notes:
                notes.remove(rel_path)
        self.save()

    def toggle_lecture_note(self, rel_path):
        notes = self.data.setdefault("lecture_notes", [])
        if rel_path in notes:
            notes.remove(rel_path)
            now_lec = False
        else:
            notes.append(rel_path)
            now_lec = True
        self.save()
        return now_lec

    def get_synopsis(self, rel_path):
        syn = self.data.get("synopses", {})
        return str(syn.get(rel_path, "")) if isinstance(syn, dict) else ""

    def set_synopsis(self, rel_path, text):
        syn = self.data.setdefault("synopses", {})
        clean = str(text or "")
        if clean:
            syn[rel_path] = clean
        else:
            syn.pop(rel_path, None)
        self.save()

    def remove_file_metadata(self, rel_path):
        for dkey in ("file_totals", "file_statuses", "word_caps", "due_dates", "synopses"):
            if isinstance(self.data.get(dkey), dict):
                self.data[dkey].pop(rel_path, None)
        for lkey in ("ignored_files", "lecture_notes", "chapter_order"):
            if isinstance(self.data.get(lkey), list) and rel_path in self.data[lkey]:
                self.data[lkey] = [p for p in self.data[lkey] if p != rel_path]
        self.save()

    def rename_file_metadata(self, old_rel, new_rel):
        for dkey in ("file_totals", "file_statuses", "word_caps", "due_dates", "synopses"):
            d = self.data.get(dkey)
            if isinstance(d, dict) and old_rel in d:
                d[new_rel] = d.pop(old_rel)
        for lkey in ("ignored_files", "lecture_notes", "chapter_order"):
            lst = self.data.get(lkey)
            if isinstance(lst, list):
                self.data[lkey] = [new_rel if p == old_rel else p for p in lst]
        self.save()

    def rename_folder_metadata(self, old_folder, new_folder):
        old_p = old_folder.replace("\\", "/").rstrip("/") + "/"
        new_p = new_folder.replace("\\", "/").rstrip("/") + "/"
        def _swap(path):
            norm = path.replace("\\", "/")
            return (new_p + norm[len(old_p):]) if norm.startswith(old_p) else path
        for dkey in ("file_totals", "file_statuses", "word_caps", "due_dates", "synopses"):
            d = self.data.get(dkey)
            if isinstance(d, dict):
                self.data[dkey] = {_swap(k): v for k, v in d.items()}
        for lkey in ("ignored_files", "lecture_notes", "chapter_order"):
            lst = self.data.get(lkey)
            if isinstance(lst, list):
                self.data[lkey] = [_swap(p) for p in lst]
        self.save()

    def update_chapter_words(self, rel_path, new_word_count):
        totals = self.data["file_totals"]
        if self.is_ignored(rel_path) or self.is_lecture_note(rel_path):
            totals[rel_path] = new_word_count
            self.flush_time()
            self.save()
            return
        if rel_path not in totals:
            totals[rel_path] = 0 if new_word_count < 100 else new_word_count
        delta = max(0, new_word_count - totals[rel_path])
        totals[rel_path] = new_word_count
        self.session_words += delta
        if self.sprint_active:
            self.sprint_words += delta
        today_str = datetime.date.today().isoformat()
        entry = self.data["daily"].get(today_str, {"words": 0, "seconds": 0.0, "goal_hit_seconds": None})
        entry["words"] = entry.get("words", 0) + delta
        entry["seconds"] = entry.get("seconds", 0.0) + self.active_seconds
        self.active_seconds = 0.0
        d_goal = self.data["daily_goal"]
        if d_goal > 0 and entry["words"] >= d_goal and entry.get("goal_hit_seconds") is None:
            entry["goal_hit_seconds"] = entry["seconds"]
        self.data["daily"][today_str] = entry
        self.save()

    def get_word_cap(self, rel_path):
        return int(self.data.get("word_caps", {}).get(rel_path, 2000))

    def set_word_cap(self, rel_path, cap):
        self.data.setdefault("word_caps", {})[rel_path] = max(0, int(cap))
        self.save()

    def get_due_date(self, rel_path):
        return self.data.get("due_dates", {}).get(rel_path, "")

    def set_due_date(self, rel_path, iso_date_str):
        if iso_date_str:
            self.data.setdefault("due_dates", {})[rel_path] = iso_date_str.strip()
        else:
            self.data.get("due_dates", {}).pop(rel_path, None)
        self.save()

    def get_due_countdown(self, rel_path):
        d_str = self.get_due_date(rel_path)
        if not d_str:
            return ""
        try:
            due = datetime.date.fromisoformat(d_str)
            delta = (due - datetime.date.today()).days
            if delta < 0:
                return f"Overdue ({abs(delta)}d)"
            if delta == 0:
                return "DUE TODAY"
            if delta == 1:
                return "Due tomorrow"
            return f"Due in {delta}d"
        except ValueError:
            return d_str

    def get_due_pace(self, rel_path, current_words):
        d_str = self.get_due_date(rel_path)
        cap = self.get_word_cap(rel_path)
        if not d_str or cap <= 0:
            return None
        try:
            due = datetime.date.fromisoformat(d_str)
        except ValueError:
            return None
        days_left = (due - datetime.date.today()).days
        writing_days = max(1, min(7, int(self.data.get("writing_days_per_week", 5))))
        writing_days_left = max(1, int(round(days_left * writing_days / 7.0))) if days_left > 0 else 0
        words_remaining = max(0, cap - int(current_words))
        if words_remaining == 0:
            return {
                "days_left": days_left,
                "words_remaining": 0,
                "words_per_day": 0,
                "writing_days_per_week": writing_days,
                "writing_days_left": writing_days_left,
                "words_per_writing_day": 0,
            }
        if days_left <= 0:
            return {
                "days_left": days_left,
                "words_remaining": words_remaining,
                "words_per_day": words_remaining,
                "writing_days_per_week": writing_days,
                "writing_days_left": 0,
                "words_per_writing_day": words_remaining,
            }
        wpd = int((words_remaining + days_left - 1) // days_left)
        wpwd = int((words_remaining + writing_days_left - 1) // writing_days_left)
        return {
            "days_left": days_left,
            "words_remaining": words_remaining,
            "words_per_day": wpd,
            "writing_days_per_week": writing_days,
            "writing_days_left": writing_days_left,
            "words_per_writing_day": wpwd,
        }

    def get_streak_stats(self, min_words=DEFAULT_STREAK_MIN_WORDS, extra_folders=None, grace_days_per_week=0):
        folders = [self.root_folder, *(extra_folders or [])]
        return get_app_wide_streak_stats(
            folders, min_words=min_words, current_tracker=self, grace_days_per_week=grace_days_per_week
        )

    def get_sessions_left(self, rel_path, current_words=0, unchecked_chunks=0):
        """Return a realistic remaining-sessions estimate (chunk count or 1.5x padded range)."""
        chunks = max(0, int(unchecked_chunks or 0))
        if chunks > 0:
            return {
                "mode": "chunks",
                "chunks_left": chunks,
                "label": f"{chunks} chunk{'s' if chunks != 1 else ''} left",
            }
        cap = self.get_word_cap(rel_path) if rel_path else 0
        if cap <= 0:
            return {"mode": "none", "label": ""}
        remaining = max(0, cap - max(0, int(current_words or 0)))
        if remaining == 0:
            return {"mode": "done", "label": "Target reached"}

        daily = self.data.get("daily", {}) if isinstance(self.data.get("daily"), dict) else {}
        daily_totals = [
            int(e.get("words", 0) or 0) + int(e.get("backlog_words", 0) or 0)
            for e in daily.values()
            if isinstance(e, dict) and (int(e.get("words", 0) or 0) + int(e.get("backlog_words", 0) or 0)) > 0
        ]
        sprints = [
            int(s.get("words", 0) or 0)
            for s in (self.data.get("sprint_history") or [])
            if isinstance(s, dict) and s.get("completed") and int(s.get("words", 0) or 0) > 0
        ]
        sessions_seen = max(len(daily_totals), len(sprints))
        if sessions_seen < 5:
            return {
                "mode": "insufficient",
                "sessions_seen": sessions_seen,
                "label": "Need a few more sessions to estimate",
            }
        sample = daily_totals if len(daily_totals) >= 5 else sprints
        avg_per_sess = max(1.0, sum(sample) / float(len(sample)))
        low = max(1, math.ceil(remaining / avg_per_sess))
        high = max(low, math.ceil(low * 1.5))
        return {
            "mode": "range",
            "low": low,
            "high": high,
            "sessions_seen": sessions_seen,
            "label": f"{low}\u2013{high} sessions" if high > low else f"{low} session",
        }

    def get_status(self, rel_path):
        defaults = {
            "uni": "Drafting",
            "campaign": "Prepping",
            "journal": "Reflection",
            "screenplay": "Outline",
            "short_story": "Drafting",
            "research": "Lit Review",
            "poetry": "Seed",
            "blog": "Pitch",
            "wiki": "Evergreen",
            "narrative": "Blocked",
        }
        default_st = defaults.get(self.mode, "In progress")
        st = self.data["file_statuses"].get(rel_path, default_st)
        if st == "To Revise / Edit":
            return "To be edited/revised"
        if st == "In Progress":
            return "In progress"
        return st

    def set_status(self, rel_path, status):
        self.data["file_statuses"][rel_path] = status
        self.save()

    def add_backlog(self, extra_words):
        if extra_words <= 0:
            return
        y_str = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
        entry = self.data["daily"].get(y_str, {"words": 0, "backlog_words": 0, "seconds": 0.0})
        entry["backlog_words"] = entry.get("backlog_words", 0) + extra_words
        self.data["daily"][y_str] = entry
        self.save()

    def set_time_goal(self, minutes):
        self.data["daily_time_goal_minutes"] = max(0, int(minutes))
        self.save()

    def _record_sprint_entry(self, elapsed_secs, completed):
        if elapsed_secs < 10 and self.sprint_words == 0:
            return
        now = datetime.datetime.now()
        today_str = now.date().isoformat()
        mins = round(elapsed_secs / 60.0, 1)
        wph = int(round((self.sprint_words / elapsed_secs) * 3600)) if elapsed_secs >= 10 else 0
        self.data.setdefault("sprint_history", []).append({
            "timestamp": now.strftime("%Y-%m-%d %H:%M"),
            "date": today_str,
            "duration_mins": mins,
            "words": self.sprint_words,
            "wph": wph,
            "completed": completed,
        })
        entry = self.data["daily"].get(today_str, {"words": 0, "backlog_words": 0, "seconds": 0.0})
        entry["sprints_count"] = entry.get("sprints_count", 0) + (1 if completed else 0)
        entry["sprint_words"] = entry.get("sprint_words", 0) + self.sprint_words
        self.data["daily"][today_str] = entry
        self.save()

    def start_sprint(self, minutes):
        self.sprint_total_secs = max(60.0, float(minutes) * 60.0)
        self.sprint_remaining_secs = self.sprint_total_secs
        self.sprint_words = 0
        self.sprint_active = True

    def stop_sprint(self):
        if self.sprint_active:
            elapsed = max(0.0, self.sprint_total_secs - self.sprint_remaining_secs)
            self._record_sprint_entry(elapsed, completed=False)
        self.sprint_active = False
        self.sprint_remaining_secs = 0.0

    def tick_sprint(self):
        if not self.sprint_active:
            return False
        self.sprint_remaining_secs -= 1.0
        if self.sprint_remaining_secs <= 0:
            self.sprint_remaining_secs = 0.0
            self.sprint_active = False
            self._record_sprint_entry(self.sprint_total_secs, completed=True)
            return True
        return False

    def set_goals(self, daily, weekly, book=100000, writing_days=None, finish_date=None):
        self.data["daily_goal"] = daily
        self.data["weekly_goal"] = weekly
        self.data["book_goal"] = book
        if writing_days is not None:
            self.data["writing_days_per_week"] = max(1, min(7, int(writing_days)))
        if finish_date is not None:
            self.data["finish_date"] = str(finish_date).strip()
        self.save()

    def get_finish_date_pace(self, current_book_total=None, today=None):
        """Calculate words needed per writing day to hit the project goal by `finish_date`."""
        d_str = str(self.data.get("finish_date", "") or "").strip()
        if not d_str:
            return None
        try:
            target = datetime.date.fromisoformat(d_str)
        except ValueError:
            return None
        today = today or datetime.date.today()
        if current_book_total is None:
            ignored = set(self.data.get("ignored_files", []))
            current_book_total = sum(
                w for p, w in self.data.get("file_totals", {}).items()
                if p not in ignored and not self.is_lecture_note(p)
            )
        book_goal = int(self.data.get("book_goal", 0) or 0)
        words_remaining = max(0, book_goal - int(current_book_total or 0))
        days_left = (target - today).days
        writing_days = max(1, min(7, int(self.data.get("writing_days_per_week", 5))))
        writing_days_left = max(1, int(round(days_left * writing_days / 7.0))) if days_left > 0 else 0
        if words_remaining == 0:
            wpwd = 0
        elif writing_days_left <= 0:
            wpwd = words_remaining
        else:
            wpwd = (words_remaining + writing_days_left - 1) // writing_days_left
        return {
            "finish_date": d_str,
            "days_left": days_left,
            "writing_days_per_week": writing_days,
            "writing_days_left": writing_days_left,
            "words_remaining": words_remaining,
            "words_per_writing_day": wpwd,
        }

    def get_summary_stats(self, current_rel_path=None, live_chapter_words=None):
        totals = self.data["file_totals"]
        ignored = set(self.data.get("ignored_files", []))
        excluded = lambda p: (p in ignored) or self.is_lecture_note(p)
        is_cur_ignored = excluded(current_rel_path) if current_rel_path else False
        unsaved_delta = 0
        if current_rel_path is not None and live_chapter_words is not None and not is_cur_ignored:
            if current_rel_path in totals:
                saved_w = totals[current_rel_path]
            else:
                saved_w = 0 if live_chapter_words < 100 else live_chapter_words
            unsaved_delta = max(0, live_chapter_words - saved_w)
        book_total = sum(w for p, w in totals.items() if not excluded(p)) + unsaved_delta
        if current_rel_path and current_rel_path not in totals and live_chapter_words and not is_cur_ignored and live_chapter_words >= 100:
            book_total += live_chapter_words

        today = datetime.date.today()
        today_str = today.isoformat()
        start_week = today - datetime.timedelta(days=today.weekday())
        start_month = today.replace(day=1)

        t_entry = self.data["daily"].get(today_str, {"words": 0, "backlog_words": 0, "seconds": 0.0})
        today_timed = t_entry.get("words", 0) + unsaved_delta
        today_words = today_timed + t_entry.get("backlog_words", 0)
        today_secs = t_entry.get("seconds", 0.0) + self.active_seconds
        sess_words = self.session_words + unsaved_delta
        sess_secs = self.session_seconds

        week_words, week_timed, week_secs = unsaved_delta, unsaved_delta, self.active_seconds
        month_words, month_timed, month_secs = unsaved_delta, unsaved_delta, self.active_seconds
        all_words, all_timed, all_secs = unsaved_delta, unsaved_delta, self.active_seconds
        active_dates = []

        for d_key, entry in self.data["daily"].items():
            try:
                ed = datetime.date.fromisoformat(d_key)
                raw_w = entry.get("words", 0)
                bg_w = entry.get("backlog_words", 0)
                s = entry.get("seconds", 0.0)
                # Treat untimed historical entries (words > 0 with 0 seconds) as backlog for speed math
                timed_w = raw_w if s > 0 else 0
                tot_w = raw_w + bg_w
                all_words += tot_w
                all_timed += timed_w
                all_secs += s
                if tot_w > 0:
                    active_dates.append(ed)
                if ed >= start_week:
                    week_words += tot_w
                    week_timed += timed_w
                    week_secs += s
                if ed >= start_month:
                    month_words += tot_w
                    month_timed += timed_w
                    month_secs += s
            except ValueError:
                continue

        if unsaved_delta > 0 and today not in active_dates:
            active_dates.append(today)

        def _wph(w, s):
            return int(round((w / s) * 3600)) if (s >= 30 and w > 0) else 0

        sess_wph, today_wph = _wph(sess_words, sess_secs), _wph(today_timed, today_secs)
        week_wph, month_wph, overall_wph = _wph(week_timed, week_secs), _wph(month_timed, month_secs), _wph(all_timed, all_secs)
        best_wph = sess_wph or today_wph or week_wph or month_wph or overall_wph
        pace_wps = (best_wph / 3600.0) if best_wph > 0 else 0.0

        span_days = max(1, (today - min(active_dates)).days + 1) if active_dates else 1
        avg_words_per_day = (all_words / span_days) if active_dates else float(today_words)

        book_goal = self.data.get("book_goal", 100000)
        book_left = max(0, book_goal - book_total)
        book_pct = min(100.0, (book_total / book_goal * 100.0)) if book_goal > 0 else 100.0
        est_active_secs = (book_left / pace_wps) if (pace_wps > 0 and book_left > 0) else 0.0
        est_days_actual = int(round(book_left / avg_words_per_day)) if (avg_words_per_day > 0 and book_left > 0) else 0
        est_date_actual = (today + datetime.timedelta(days=est_days_actual)).strftime("%b %d, %Y") if est_days_actual > 0 else None

        weekly_goal = self.data["weekly_goal"]
        writing_days = max(1, min(7, int(self.data.get("writing_days_per_week", 5))))
        goal_per_day = (weekly_goal / 7.0) if weekly_goal > 0 else (float(self.data["daily_goal"]) * writing_days / 7.0)
        target_words_per_writing_day = int(round(weekly_goal / writing_days)) if weekly_goal > 0 else int(self.data["daily_goal"])
        est_days_goal = int(round(book_left / goal_per_day)) if (goal_per_day > 0 and book_left > 0) else 0
        est_date_goal = (today + datetime.timedelta(days=est_days_goal)).strftime("%b %d, %Y") if est_days_goal > 0 else None

        return {
            "book_total": book_total, "book_goal": book_goal, "book_left": book_left, "book_pct": book_pct,
            "sess_words": sess_words, "sess_secs": sess_secs, "sess_wph": sess_wph,
            "today_words": today_words, "today_secs": today_secs, "today_wph": today_wph,
            "daily_goal": self.data["daily_goal"], "daily_left": max(0, self.data["daily_goal"] - today_words),
            "daily_time_goal_mins": self.data.get("daily_time_goal_minutes", 45),
            "daily_time_left_secs": max(0.0, (self.data.get("daily_time_goal_minutes", 45) * 60.0) - today_secs),
            "week_words": week_words, "week_secs": week_secs, "week_wph": week_wph,
            "weekly_goal": weekly_goal, "weekly_left": max(0, weekly_goal - week_words),
            "writing_days_per_week": writing_days, "target_words_per_writing_day": target_words_per_writing_day,
            "month_words": month_words, "month_secs": month_secs, "month_wph": month_wph,
            "pace_wps": pace_wps, "pace_wph": best_wph, "avg_words_per_day": int(round(avg_words_per_day)),
            "est_active_secs": est_active_secs, "est_date_actual": est_date_actual, "est_date_goal": est_date_goal,
            "finish_date": self.data.get("finish_date", ""),
            "finish_date_pace": self.get_finish_date_pace(current_book_total=book_total),
            "goal_hit_secs": t_entry.get("goal_hit_seconds"),
        }

if __name__ == "__main__":
    import sys
    from edition import IS_PUBLIC, PROFILE, get_config_file_path, migrate_legacy_config_file
    # Supports both bare invocation and `--main` JSON output for desktop widgets/plasmoid
    _ = "--main" in sys.argv[1:]
    cfg_p = get_config_file_path(PROFILE["cfg_filename"])
    migrate_legacy_config_file(cfg_p, PROFILE["legacy_cfg_filename"])
    try:
        if os.path.exists(cfg_p):
            with open(cfg_p, "r", encoding="utf-8") as f:
                cfg = json.load(f)
        else:
            cfg = {}
    except Exception:
        cfg = {}
    folder = cfg.get("book_folder") or cfg.get("last_folder", "")
    if not folder or not os.path.isdir(folder):
        print(json.dumps({"ok": False}))
        sys.exit(0)
    tr = ProjectTracker(folder)
    s = tr.get_summary_stats()
    st = tr.get_streak_stats(
        min_words=int(cfg.get("streak_min_words", DEFAULT_STREAK_MIN_WORDS) or DEFAULT_STREAK_MIN_WORDS),
        grace_days_per_week=int(cfg.get("streak_grace_days", 0) or 0),
    )
    s["ok"] = True
    s["project"] = os.path.basename(os.path.abspath(folder))
    s["project_folder"] = os.path.abspath(folder)
    s["today_time_str"] = format_duration(s["today_secs"])
    s["days_written_this_month"] = st.get("days_written_this_month", 0)
    s["current_streak"] = st.get("current_streak", 0)
    if not IS_PUBLIC:
        try:
            from focus_state import get_active_project_breadcrumb
            bc = get_active_project_breadcrumb(folder)
            if bc:
                s["breadcrumb_next"] = bc.get("next_step", "")
                s["breadcrumb_when"] = bc.get("when_where", "")
                s["breadcrumb_rel"] = bc.get("rel_path", "")
                s["breadcrumb_line"] = int(bc.get("line", 1) or 1)
        except Exception:
            pass
    print(json.dumps(s))
