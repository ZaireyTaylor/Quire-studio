import json
import math
import os
import random
import re
import uuid
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox, QDialog, QGridLayout, QHBoxLayout, QHeaderView, QInputDialog,
    QLabel, QLineEdit, QMenu, QPushButton, QScrollArea,
    QTableWidget, QTableWidgetItem, QTabWidget, QTextEdit, QVBoxLayout, QWidget,
)
from edition import atomic_write_json

TTRPG_TEMPLATES = {
    "Lazy DM Session Prep": (
        "# Session X — Title\n\n"
        "## Strong Start\n> Describe the opening scene to read aloud to the players.\n\n"
        "## Potential Scenes\n- Scene 1: \n- Scene 2: \n- Scene 3: \n\n"
        "## Secrets & Clues\n[[GM: Secret 1 — ]]\n[[GM: Secret 2 — ]]\n[[GM: Secret 3 — ]]\n\n"
        "## Key NPCs\n- [[NPC Name]] — role & want\n\n"
        "## Fantastic Locations\n- [[Location Name]] — sensory detail\n\n"
        "## Treasure / Rewards\n- \n"
    ),
    "NPC Card": (
        "## NPC Name\n"
        "- **Role / Ancestry:** \n"
        "- **Appearance:** \n"
        "- **Voice / Mannerism:** \n"
        "- **Wants:** \n"
        "- **Location:** [[Location Name]]\n"
        "[[GM: Hidden motive or twist]]\n"
    ),
    "Location / Room": (
        "## Location / Room Name\n\n"
        "> Read-aloud description: sights, sounds, smells, lighting.\n\n"
        "- **Exits:** \n"
        "- **Interactive Features:** \n"
        "- **Connected NPCs:** [[NPC Name]]\n"
        "[[GM: Hidden trap, DC, loot, or ambush details]]\n"
    ),
    "Compact Statblock (5e / PF2e / System-Agnostic)": (
        "## Creature / Hazard Name\n"
        "- **AC / Def:** 14  |  **HP:** 42  |  **Speed:** 30 ft.\n"
        "- **Saves / Mods:** +4 Atk, DC 13\n"
        "- **Traits:** \n"
        "- **Actions:** \n"
        "  - *Strike:* +4 to hit, 1d8+2 damage.\n"
        "[[GM: Morale / tactics / weakness]]\n"
    ),
    "Investigation Clues (CoC / Mystery)": (
        "## Mystery / Scene Clues\n"
        "- **Core Clue (auto-found):** \n"
        "- **Skill Clue (Spot Hidden / Investigation):** \n"
        "- **Red Herring / Complication:** \n"
        "[[GM: Truth behind the clue & sanity/consequence trigger]]\n"
    ),
}


DEFAULT_QUICK_DICE = [
    "1d20", "2d20kh1", "2d20kl1", "1d100", "1d12", "1d10!", "1d8", "1d6", "4d6kh3", "1d4", "4dF",
]
COMMON_CONDITIONS = (
    "Concentrating", "Prone", "Poisoned", "Stunned",
    "Invisible", "Downed", "Restrained", "Frightened",
)


def _tools_path(root_folder):
    return os.path.join(root_folder, ".notes", "campaign_tools.json")


def _default_tools_data():
    return {
        "combatants": [],
        "round": 1,
        "turn_idx": 0,
        "party": [],
        "clocks": [],
        "calendar": {"date_label": "Day 1", "day_count": 1, "recap": ""},
        "roll_log": [],
        "quick_dice": list(DEFAULT_QUICK_DICE),
        "dialog_state": {"width": 780, "height": 560, "last_tab": 0},
    }


def load_campaign_tools(root_folder):
    base = _default_tools_data()
    if not root_folder:
        return base
    fp = _tools_path(root_folder)
    if os.path.isfile(fp):
        try:
            with open(fp, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                for k in ("combatants", "party", "clocks", "roll_log"):
                    if isinstance(raw.get(k), list):
                        base[k] = raw[k]
                if isinstance(raw.get("quick_dice"), list) and raw["quick_dice"]:
                    base["quick_dice"] = [str(x).strip() for x in raw["quick_dice"] if str(x).strip()]
                if isinstance(raw.get("dialog_state"), dict):
                    ds = raw["dialog_state"]
                    base["dialog_state"] = {
                        "width": max(520, int(ds.get("width", 780))),
                        "height": max(380, int(ds.get("height", 560))),
                        "last_tab": max(0, int(ds.get("last_tab", 0))),
                    }
                if isinstance(raw.get("round"), int):
                    base["round"] = max(1, raw["round"])
                if isinstance(raw.get("turn_idx"), int):
                    base["turn_idx"] = max(0, raw["turn_idx"])
                if isinstance(raw.get("calendar"), dict):
                    cal = base["calendar"]
                    cal["date_label"] = str(raw["calendar"].get("date_label", "Day 1"))
                    cal["day_count"] = int(raw["calendar"].get("day_count", 1))
                    cal["recap"] = str(raw["calendar"].get("recap", ""))
        except Exception:
            pass
    return base


def save_campaign_tools(root_folder, data):
    if not root_folder:
        return
    atomic_write_json(_tools_path(root_folder), data, indent=2)


_DICE_TERM_RE = re.compile(
    r"([+-]?)\s*(?:(\d*)d(\d+|[fF])(!)?(?:(kh|kl)(\d+))?|(\d+))",
    re.IGNORECASE,
)


def roll_dice(expr, rng=None):
    """Evaluate TTRPG dice notation: NdM, NdF (Fate/Fudge), khK/klK, ! (exploding), +/- mods."""
    r = rng or random
    clean = (expr or "").strip().replace(" ", "")
    if not clean:
        raise ValueError("Enter a dice expression (e.g. 1d20+5, 2d20kh1, 4d6kh3, 1d10!, 4dF+1).")
    pos = 0
    total = 0
    parts = []
    all_rolls = []
    matched_any = False
    while pos < len(clean):
        m = _DICE_TERM_RE.match(clean, pos)
        if not m or m.end() == pos:
            raise ValueError(f"Could not parse dice term near '{clean[pos:]}'.")
        matched_any = True
        pos = m.end()
        sign = -1 if m.group(1) == "-" else 1
        if m.group(3) is not None:
            count = int(m.group(2)) if m.group(2) else 1
            raw_sides = m.group(3)
            if raw_sides.lower() == "f":
                if count < 1 or count > 200:
                    raise ValueError("Dice count must be 1–200.")
                rolls = [r.choice((-1, 0, 1)) for _ in range(count)]
                syms = ["+" if v > 0 else ("-" if v < 0 else "0") for v in rolls]
                sub = sum(rolls)
                total += sign * sub
                all_rolls.extend(rolls)
                tag = f"{'-' if sign < 0 else ('+' if parts else '')}{count}dF"
                parts.append(f"{tag}[{','.join(syms)}]")
                continue
            sides = int(raw_sides)
            explode = bool(m.group(4))
            keep_mode = (m.group(5) or "").lower()
            keep_n = int(m.group(6)) if m.group(6) else None
            if count < 1 or count > 200 or sides < 2 or sides > 10000:
                raise ValueError("Dice count must be 1–200 and sides 2–10000.")
            rolls = []
            explosions = 0
            for _ in range(count):
                val = r.randint(1, sides)
                rolls.append(val)
                while explode and val == sides and explosions < 100:
                    explosions += 1
                    val = r.randint(1, sides)
                    rolls.append(val)
            kept = list(rolls)
            if keep_mode and keep_n is not None:
                k = max(0, min(len(rolls), keep_n))
                ordered = sorted(rolls, reverse=(keep_mode == "kh"))
                kept = ordered[:k]
            sub = sum(kept)
            total += sign * sub
            all_rolls.extend(rolls)
            tag = f"{'-' if sign < 0 else ('+' if parts else '')}{count}d{sides}{'!' if explode else ''}"
            if keep_mode and keep_n is not None:
                tag += f"{keep_mode}{keep_n}"
                parts.append(f"{tag}[{','.join(map(str, rolls))} -> {','.join(map(str, kept))}]")
            else:
                parts.append(f"{tag}[{','.join(map(str, rolls))}]")
        else:
            mod = int(m.group(7))
            total += sign * mod
            parts.append(f"{'-' if sign < 0 else ('+' if parts else '')}{mod}")
    if not matched_any:
        raise ValueError("No valid dice expression found.")
    return {
        "expr": clean,
        "total": total,
        "detail": " ".join(parts),
        "rolls": all_rolls,
    }


def extract_campaign_random_tables(root_folder):
    """Scan all Markdown files in a campaign folder (skipping hidden dirs/files) for rollable tables."""
    if not root_folder or not os.path.isdir(root_folder):
        return []
    found = []
    for dp, dns, fns in os.walk(root_folder):
        dns[:] = sorted([d for d in dns if not d.startswith(".")])
        for fn in sorted(fns):
            if not fn.lower().endswith(".md") or fn.startswith(".") or fn == "worldbuilding_notes.md":
                continue
            fp = os.path.join(dp, fn)
            try:
                with open(fp, "r", encoding="utf-8", errors="replace") as f:
                    txt = f.read()
            except OSError:
                continue
            stem = os.path.splitext(fn)[0]
            for tbl_name, entries in extract_rollable_tables(txt):
                found.append((f"{stem} — {tbl_name}", entries))
    return found


def parse_statblock_to_combatant(text):
    """Parse a Markdown creature/NPC statblock into a combat tracker entry dict."""
    raw = text or ""
    name = "Creature"
    m_name = re.search(r"^\s*#{1,3}\s+(.+?)\s*$", raw, re.MULTILINE)
    if m_name:
        cleaned = re.sub(r"\[\[|\]\]|\*+|_+", "", m_name.group(1)).strip()
        if cleaned:
            name = cleaned
    ac = 12
    m_ac = re.search(r"\bAC(?:\s*/\s*Def)?\s*:?\**\s*(\d+)", raw, re.IGNORECASE)
    if m_ac:
        ac = int(m_ac.group(1))
    hp = 20
    m_hp = re.search(r"\bHP\s*:?\**\s*(\d+)", raw, re.IGNORECASE)
    if m_hp:
        hp = int(m_hp.group(1))
    init = 10
    m_init = re.search(r"\bInit(?:iative)?\s*:?\**\s*([+-]?\d+)", raw, re.IGNORECASE)
    if m_init:
        init = int(m_init.group(1))
    return {"name": name, "init": init, "hp": hp, "temp_hp": 0, "ac": ac, "conditions": ""}


def _split_conditions(raw_str):
    return [c.strip() for c in str(raw_str or "").split(",") if c.strip()]


def toggle_condition(combatant, cond):
    """Toggle a condition badge string inside combatant['conditions'] and return updated list."""
    target = (cond or "").strip()
    if not target:
        return _split_conditions(combatant.get("conditions", ""))
    cur = _split_conditions(combatant.get("conditions", ""))
    hit = next((x for x in cur if x.lower() == target.lower()), None)
    if hit is not None:
        cur.remove(hit)
    else:
        cur.append(target)
    combatant["conditions"] = ", ".join(cur)
    return cur


def apply_hp_delta(combatant, delta):
    """Apply HP damage (negative, absorbing Temp HP first) or healing (positive) to a combatant."""
    d = int(delta)
    hp = int(combatant.get("hp", 0))
    temp = max(0, int(combatant.get("temp_hp", 0)))
    conds = _split_conditions(combatant.get("conditions", ""))
    if d < 0:
        dmg = -d
        if temp > 0:
            absorbed = min(temp, dmg)
            temp -= absorbed
            dmg -= absorbed
        hp = max(0, hp - dmg)
        if hp == 0 and not any(c.lower() == "downed" for c in conds):
            conds.append("Downed")
    elif d > 0:
        hp += d
        if hp > 0:
            conds = [c for c in conds if c.lower() != "downed"]
    combatant["hp"] = hp
    combatant["temp_hp"] = temp
    combatant["conditions"] = ", ".join(conds)
    return combatant


def extract_rollable_tables(text):
    """Extract rollable random tables from Markdown headings + lists or pipe tables."""
    tables = []
    lines = (text or "").splitlines()
    cur_title = None
    cur_items = []

    def _flush_list():
        nonlocal cur_title, cur_items
        if cur_items:
            tables.append((cur_title or f"Table {len(tables) + 1}", list(cur_items)))
        cur_items = []

    i = 0
    while i < len(lines):
        s = lines[i].strip()
        # Markdown pipe table
        if (
            i + 1 < len(lines)
            and "|" in s
            and "|" in lines[i + 1]
            and re.match(r"^\|?[\s:\-]+\|[\s:\-|]+\|?$", lines[i + 1].strip())
        ):
            _flush_list()
            tbl_name = cur_title or f"Table {len(tables) + 1}"
            i += 2
            rows = []
            while i < len(lines) and "|" in lines[i].strip() and lines[i].strip():
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                joined = " — ".join(c for c in cells if c)
                if joined:
                    rows.append(joined)
                i += 1
            if rows:
                tables.append((tbl_name, rows))
            continue

        hm = re.match(r"^#{1,3}\s+(.+)$", s)
        if hm:
            _flush_list()
            cur_title = hm.group(1).strip()
            i += 1
            continue

        bm = re.match(r"^(?:[-*]|\d+[.)])\s+(.+)$", s)
        if bm:
            cur_items.append(bm.group(1).strip())
        elif not s:
            _flush_list()
        i += 1

    _flush_list()
    return tables


def roll_table_entry(entries, rng=None):
    if not entries:
        return (0, "")
    r = rng or random
    idx = r.randrange(len(entries))
    return (idx + 1, entries[idx])


class ClockWidget(QWidget):
    """Visual segmented progress clock (Blades in the Dark / PbtA / CoC style)."""

    def __init__(self, segments=6, filled=0, color="#89b4fa", on_change=None, parent=None):
        super().__init__(parent)
        self.segments = max(2, min(12, int(segments)))
        self.filled = max(0, min(self.segments, int(filled)))
        self.color = color
        self.on_change = on_change
        self.setFixedSize(56, 56)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Left-click: +1 segment  •  Right-click: -1 segment")

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.filled < self.segments:
            self.filled += 1
            self.update()
            if self.on_change:
                self.on_change(self.filled)
        elif event.button() == Qt.RightButton and self.filled > 0:
            self.filled -= 1
            self.update()
            if self.on_change:
                self.on_change(self.filled)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(4, 4, self.width() - 8, self.height() - 8)
        span = int(360 * 16 / self.segments)
        accent = QColor(self.color)
        empty = QColor(self.color)
        empty.setAlpha(30)
        border = QColor(self.color)
        border.setAlpha(200)
        p.setPen(QPen(border, 1.8))
        for i in range(self.segments):
            start = (90 * 16) - (i + 1) * span
            p.setBrush(QBrush(accent if i < self.filled else empty))
            p.drawPie(rect, start, span)
        # Center crisp label
        cx, cy = rect.center().x(), rect.center().y()
        _ = (cx, cy, math.pi)
        p.end()


class CampaignToolsDialog(QDialog):
    """Modeless GM Toolkit: Dice Roller, Random Tables, Combat/Initiative, Party Sheet & Progress Clocks."""

    def __init__(self, parent, root_folder, get_active_text=None, theme=None, on_calendar_changed=None, on_insert_text=None):
        super().__init__(parent)
        self.setWindowFlags(self.windowFlags() | Qt.Tool)
        self.setWindowTitle("TTRPG GM Toolkit")
        self.root_folder = root_folder
        self.get_active_text = get_active_text
        self.theme = theme or {}
        self.on_calendar_changed = on_calendar_changed
        self.on_insert_text = on_insert_text
        self.data = load_campaign_tools(root_folder)
        self._syncing = False
        self._last_result = ""

        ds = self.data.get("dialog_state") or {}
        self.resize(max(520, int(ds.get("width", 780))), max(380, int(ds.get("height", 560))))

        lay = QVBoxLayout(self)
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs, 1)

        self._build_dice_tab()
        self._build_combat_tab()
        self._build_party_tab()
        self._build_clocks_tab()

        last_tab = int(ds.get("last_tab", 0))
        if 0 <= last_tab < self.tabs.count():
            self.tabs.setCurrentIndex(last_tab)
        self.tabs.currentChanged.connect(self._save_dialog_state)

        foot = QHBoxLayout()
        foot.addStretch(1)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.close)
        foot.addWidget(close_btn)
        lay.addLayout(foot)

    def _save(self):
        save_campaign_tools(self.root_folder, self.data)

    def _save_dialog_state(self, *_args):
        self.data["dialog_state"] = {
            "width": int(self.width()),
            "height": int(self.height()),
            "last_tab": int(self.tabs.currentIndex()),
        }
        self._save()

    def reload_from_disk(self):
        latest = load_campaign_tools(self.root_folder)
        self.data["roll_log"] = latest.get("roll_log", [])
        if hasattr(self, "roll_log_view"):
            self._render_roll_log()

    def closeEvent(self, event):
        self._save_dialog_state()
        super().closeEvent(event)

    # --- Tab 1: Dice Roller & Rollable Tables ---
    def _build_dice_tab(self):
        tab = QWidget()
        lay = QVBoxLayout(tab)
        self.quick_dice_row = QHBoxLayout()
        lay.addLayout(self.quick_dice_row)
        self._rebuild_quick_dice_buttons()

        expr_row = QHBoxLayout()
        self.dice_edit = QLineEdit()
        self.dice_edit.setPlaceholderText("e.g. 1d20+5, 2d20kh1+3, 4d6, 1d10!, 4dF+1, 2d6+1d4+2")
        self.dice_edit.returnPressed.connect(lambda: self.perform_roll(self.dice_edit.text()))
        roll_btn = QPushButton("Roll")
        roll_btn.clicked.connect(lambda: self.perform_roll(self.dice_edit.text()))
        pin_btn = QPushButton("+ Pin")
        pin_btn.setToolTip("Pin the current expression to the quick-dice bar (right-click a pinned button to remove)")
        pin_btn.clicked.connect(lambda: self.pin_quick_die(self.dice_edit.text()))
        expr_row.addWidget(self.dice_edit, 1)
        expr_row.addWidget(roll_btn)
        expr_row.addWidget(pin_btn)
        lay.addLayout(expr_row)

        res_row = QHBoxLayout()
        self.dice_result_lbl = QLabel("Click a quick die or enter an expression above.")
        self.dice_result_lbl.setFont(QFont("Sans", 13, QFont.Bold))
        self.insert_result_btn = QPushButton("Insert Result")
        self.insert_result_btn.setToolTip("Insert the latest roll or table result into the active note")
        self.insert_result_btn.clicked.connect(self.insert_last_result)
        res_row.addWidget(self.dice_result_lbl, 1)
        res_row.addWidget(self.insert_result_btn)
        lay.addLayout(res_row)

        self.roll_log_view = QTextEdit()
        self.roll_log_view.setReadOnly(True)
        self.roll_log_view.setMaximumHeight(180)
        self._render_roll_log()
        lay.addWidget(self.roll_log_view, 1)

        # Rollable Random Tables from active document or whole campaign
        tbl_hdr = QHBoxLayout()
        tbl_hdr.addWidget(QLabel("Random Tables:"))
        self.tbl_scope_combo = QComboBox()
        self.tbl_scope_combo.addItem("Current Doc", "doc")
        self.tbl_scope_combo.addItem("Whole Campaign", "campaign")
        self.tbl_scope_combo.currentIndexChanged.connect(self.refresh_random_tables)
        self.tbl_combo = QComboBox()
        refresh_tbl_btn = QPushButton("Scan")
        refresh_tbl_btn.clicked.connect(self.refresh_random_tables)
        roll_tbl_btn = QPushButton("Roll Table")
        roll_tbl_btn.clicked.connect(self.roll_selected_table)
        tbl_hdr.addWidget(self.tbl_scope_combo)
        tbl_hdr.addWidget(self.tbl_combo, 1)
        tbl_hdr.addWidget(refresh_tbl_btn)
        tbl_hdr.addWidget(roll_tbl_btn)
        lay.addLayout(tbl_hdr)
        self._cached_tables = []
        self.refresh_random_tables()
        self.tabs.addTab(tab, "Dice && Tables")

    def _rebuild_quick_dice_buttons(self):
        while self.quick_dice_row.count():
            it = self.quick_dice_row.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        dice_list = self.data.setdefault("quick_dice", list(DEFAULT_QUICK_DICE))
        for expr in dice_list:
            b = QPushButton(expr)
            b.setToolTip(f"Click to roll {expr} • Right-click to unpin")
            b.clicked.connect(lambda checked=False, e=expr: self.perform_roll(e))
            b.setContextMenuPolicy(Qt.CustomContextMenu)
            b.customContextMenuRequested.connect(
                lambda _pos, e=expr: self.unpin_quick_die(e)
            )
            self.quick_dice_row.addWidget(b)

    def pin_quick_die(self, expr):
        clean = (expr or "").strip().replace(" ", "")
        if not clean:
            return False
        try:
            roll_dice(clean)
        except ValueError as err:
            self.dice_result_lbl.setText(str(err))
            return False
        dice_list = self.data.setdefault("quick_dice", list(DEFAULT_QUICK_DICE))
        if clean not in dice_list:
            dice_list.append(clean)
            self._save()
            self._rebuild_quick_dice_buttons()
        return True

    def unpin_quick_die(self, expr):
        dice_list = self.data.get("quick_dice", [])
        if expr in dice_list and len(dice_list) > 1:
            dice_list.remove(expr)
            self._save()
            self._rebuild_quick_dice_buttons()
            return True
        return False

    def insert_last_result(self):
        if not self._last_result:
            return False
        if self.on_insert_text:
            self.on_insert_text(self._last_result)
            return True
        return False

    def perform_roll(self, expr):
        try:
            res = roll_dice(expr)
        except ValueError as err:
            self.dice_result_lbl.setText(str(err))
            return None
        line = f"{res['expr']}  =>  {res['total']}   ({res['detail']})"
        self._last_result = line
        self.dice_result_lbl.setText(line)
        log = self.data.setdefault("roll_log", [])
        log.insert(0, line)
        del log[50:]
        self._save()
        self._render_roll_log()
        return res

    def _render_roll_log(self):
        self.roll_log_view.setPlainText("\n".join(self.data.get("roll_log", [])))

    def refresh_random_tables(self):
        scope = self.tbl_scope_combo.currentData() if hasattr(self, "tbl_scope_combo") else "doc"
        if scope == "campaign":
            self._cached_tables = extract_campaign_random_tables(self.root_folder)
        else:
            txt = self.get_active_text() if self.get_active_text else ""
            self._cached_tables = extract_rollable_tables(txt)
        self.tbl_combo.clear()
        for name, entries in self._cached_tables:
            self.tbl_combo.addItem(f"{name} ({len(entries)} items)")

    def roll_selected_table(self):
        idx = self.tbl_combo.currentIndex()
        if not (0 <= idx < len(self._cached_tables)):
            self.dice_result_lbl.setText("No rollable list/table found in the selected scope.")
            return None
        name, entries = self._cached_tables[idx]
        num, picked = roll_table_entry(entries)
        line = f"[{name}] #{num}/{len(entries)}: {picked}"
        self._last_result = line
        self.dice_result_lbl.setText(line)
        self.data.setdefault("roll_log", []).insert(0, line)
        del self.data["roll_log"][50:]
        self._save()
        self._render_roll_log()
        return line

    # --- Tab 2: Combat / Initiative & HP Tracker ---
    def _build_combat_tab(self):
        tab = QWidget()
        lay = QVBoxLayout(tab)
        top = QHBoxLayout()
        self.round_lbl = QLabel(f"Round {self.data.get('round', 1)}")
        self.round_lbl.setFont(QFont("Sans", 11, QFont.Bold))
        add_btn = QPushButton("+ Combatant")
        add_btn.clicked.connect(self.add_combatant)
        party_btn = QPushButton("Load Party")
        party_btn.clicked.connect(self.load_party_into_combat)
        dup_btn = QPushButton("Duplicate")
        dup_btn.clicked.connect(self.duplicate_selected_combatant)
        stat_btn = QPushButton("From Statblock")
        stat_btn.setToolTip("Parse AC, HP, and name from the active note into the combat tracker")
        stat_btn.clicked.connect(self.add_combatant_from_statblock)
        roll_init_btn = QPushButton("Roll Init")
        roll_init_btn.setToolTip("Roll 1d20 initiative for the selected combatant (or all with Init 0)")
        roll_init_btn.clicked.connect(self.roll_initiative)
        sort_btn = QPushButton("Sort Init ↓")
        sort_btn.clicked.connect(self.sort_initiative)
        next_btn = QPushButton("Next Turn →")
        next_btn.clicked.connect(self.next_turn)
        rem_btn = QPushButton("Remove")
        rem_btn.clicked.connect(self.remove_combatant)
        reset_btn = QPushButton("Reset Round")
        reset_btn.clicked.connect(self.reset_combat_round)
        top.addWidget(self.round_lbl)
        top.addStretch(1)
        for b in (add_btn, party_btn, dup_btn, stat_btn, roll_init_btn, sort_btn, next_btn, rem_btn, reset_btn):
            top.addWidget(b)
        lay.addLayout(top)

        self.combat_tbl = QTableWidget(0, 6)
        self.combat_tbl.setHorizontalHeaderLabels(["Name", "Init", "HP", "Temp HP", "AC", "Conditions"])
        self.combat_tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.combat_tbl.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
        self.combat_tbl.cellChanged.connect(self._on_combat_edited)
        self.combat_tbl.setContextMenuPolicy(Qt.CustomContextMenu)
        self.combat_tbl.customContextMenuRequested.connect(self._show_combat_context_menu)
        lay.addWidget(self.combat_tbl, 1)

        hp_row = QHBoxLayout()
        hp_row.addWidget(QLabel("Quick HP:"))
        self.hp_delta_edit = QLineEdit("5")
        self.hp_delta_edit.setFixedWidth(56)
        dmg_btn = QPushButton("- Damage")
        dmg_btn.setToolTip("Subtract damage from selected combatant (absorbs Temp HP first; adds Downed at 0 HP)")
        dmg_btn.clicked.connect(self.apply_damage_to_selected)
        heal_btn = QPushButton("+ Heal")
        heal_btn.setToolTip("Heal selected combatant (clears Downed when HP > 0)")
        heal_btn.clicked.connect(self.apply_heal_to_selected)
        self.cond_btn = QPushButton("Conditions ▾")
        self.cond_btn.clicked.connect(self._show_conditions_menu)
        hp_row.addWidget(self.hp_delta_edit)
        hp_row.addWidget(dmg_btn)
        hp_row.addWidget(heal_btn)
        hp_row.addSpacing(10)
        hp_row.addWidget(self.cond_btn)
        hp_row.addStretch(1)
        lay.addLayout(hp_row)

        self._rebuild_combat_table()
        self.tabs.addTab(tab, "Combat && Init")

    def _rebuild_combat_table(self):
        self._syncing = True
        try:
            items = self.data["combatants"]
            self.combat_tbl.setRowCount(len(items))
            turn = self.data.get("turn_idx", 0)
            self.round_lbl.setText(f"Round {self.data.get('round', 1)}")
            accent = QColor(self.theme.get("accent", "#f9e2af"))
            accent.setAlpha(45)
            for r, c in enumerate(items):
                vals = [c.get("name", ""), str(c.get("init", 0)), str(c.get("hp", 10)), str(c.get("temp_hp", 0)), str(c.get("ac", 10)), c.get("conditions", "")]
                for col, v in enumerate(vals):
                    it = QTableWidgetItem(v)
                    if r == turn and items:
                        it.setBackground(QBrush(accent))
                    self.combat_tbl.setItem(r, col, it)
        finally:
            self._syncing = False

    def _on_combat_edited(self, row, col):
        if self._syncing or not (0 <= row < len(self.data["combatants"])):
            return
        it = self.combat_tbl.item(row, col)
        val = it.text().strip() if it else ""
        c = self.data["combatants"][row]
        key_map = {0: "name", 1: "init", 2: "hp", 3: "temp_hp", 4: "ac", 5: "conditions"}
        key = key_map.get(col)
        if key in ("init", "hp", "temp_hp", "ac"):
            try:
                c[key] = int(val)
            except ValueError:
                pass
        elif key:
            c[key] = val
        self._save()

    def add_combatant(self, name="", init=10, hp=20, ac=12):
        if not name:
            name = f"Combatant {len(self.data['combatants']) + 1}"
        self.data["combatants"].append({"name": name, "init": int(init), "hp": int(hp), "temp_hp": 0, "ac": int(ac), "conditions": ""})
        self._save()
        self._rebuild_combat_table()

    def load_party_into_combat(self):
        existing = {str(c.get("name", "")).strip().lower() for c in self.data["combatants"]}
        added = 0
        for pc in self.data.get("party", []):
            pname = str(pc.get("name", "")).strip()
            if not pname or pname.lower() in existing:
                continue
            try:
                ac_val = int(re.findall(r"\d+", str(pc.get("ac", "12")))[0])
            except (IndexError, ValueError):
                ac_val = 12
            self.data["combatants"].append({
                "name": pname,
                "init": 0,
                "hp": 20,
                "temp_hp": 0,
                "ac": ac_val,
                "conditions": "",
            })
            existing.add(pname.lower())
            added += 1
        if added:
            self._save()
            self._rebuild_combat_table()
        return added

    def duplicate_selected_combatant(self, row=None):
        idx = self.combat_tbl.currentRow() if row is None else row
        items = self.data["combatants"]
        if not (0 <= idx < len(items)):
            return None
        src = dict(items[idx])
        base = re.sub(r"\s+\d+$", "", str(src.get("name", "Combatant"))).strip() or "Combatant"
        existing = {str(c.get("name", "")).strip().lower() for c in items}
        n = 2
        while f"{base} {n}".lower() in existing:
            n += 1
        src["name"] = f"{base} {n}"
        items.insert(idx + 1, src)
        self._save()
        self._rebuild_combat_table()
        self.combat_tbl.selectRow(idx + 1)
        return src

    def add_combatant_from_statblock(self, text=None):
        raw = text if text is not None else (self.get_active_text() if self.get_active_text else "")
        if not (raw or "").strip():
            return None
        entry = parse_statblock_to_combatant(raw)
        self.data["combatants"].append(entry)
        self._save()
        self._rebuild_combat_table()
        self.tabs.setCurrentIndex(1)
        self.combat_tbl.selectRow(len(self.data["combatants"]) - 1)
        return entry

    def roll_initiative(self, rng=None):
        items = self.data["combatants"]
        if not items:
            return 0
        row = self.combat_tbl.currentRow()
        targets = [row] if (0 <= row < len(items)) else [i for i, c in enumerate(items) if int(c.get("init", 0)) == 0]
        if not targets:
            targets = list(range(len(items)))
        for i in targets:
            items[i]["init"] = roll_dice("1d20", rng=rng)["total"]
        self._save()
        self._rebuild_combat_table()
        return len(targets)

    def _parse_hp_delta_input(self):
        raw = self.hp_delta_edit.text().strip() if hasattr(self, "hp_delta_edit") else "0"
        try:
            return abs(int(raw))
        except ValueError:
            return 0

    def apply_damage_to_selected(self, amount=None, row=None):
        idx = self.combat_tbl.currentRow() if row is None else row
        amt = self._parse_hp_delta_input() if amount is None else abs(int(amount))
        if amt <= 0 or not (0 <= idx < len(self.data["combatants"])):
            return None
        res = apply_hp_delta(self.data["combatants"][idx], -amt)
        self._save()
        self._rebuild_combat_table()
        self.combat_tbl.selectRow(idx)
        return res

    def apply_heal_to_selected(self, amount=None, row=None):
        idx = self.combat_tbl.currentRow() if row is None else row
        amt = self._parse_hp_delta_input() if amount is None else abs(int(amount))
        if amt <= 0 or not (0 <= idx < len(self.data["combatants"])):
            return None
        res = apply_hp_delta(self.data["combatants"][idx], amt)
        self._save()
        self._rebuild_combat_table()
        self.combat_tbl.selectRow(idx)
        return res

    def toggle_selected_condition(self, cond, row=None):
        idx = self.combat_tbl.currentRow() if row is None else row
        if not (0 <= idx < len(self.data["combatants"])):
            return []
        res = toggle_condition(self.data["combatants"][idx], cond)
        self._save()
        self._rebuild_combat_table()
        self.combat_tbl.selectRow(idx)
        return res

    def _build_conditions_menu(self, row):
        menu = QMenu(self)
        cur_conds = {c.lower() for c in _split_conditions(self.data["combatants"][row].get("conditions", ""))}
        for cond in COMMON_CONDITIONS:
            act = menu.addAction(cond)
            act.setCheckable(True)
            act.setChecked(cond.lower() in cur_conds)
            act.triggered.connect(lambda _chk=False, c=cond, r=row: self.toggle_selected_condition(c, row=r))
        return menu

    def _show_conditions_menu(self):
        row = self.combat_tbl.currentRow()
        if not (0 <= row < len(self.data["combatants"])):
            return
        menu = self._build_conditions_menu(row)
        menu.exec(self.cond_btn.mapToGlobal(self.cond_btn.rect().bottomLeft()))

    def _show_combat_context_menu(self, pos):
        row = self.combat_tbl.rowAt(pos.y())
        if not (0 <= row < len(self.data["combatants"])):
            return
        self.combat_tbl.selectRow(row)
        menu = QMenu(self)
        menu.addAction("Duplicate Combatant", lambda r=row: self.duplicate_selected_combatant(row=r))
        cond_sub = menu.addMenu("Toggle Condition")
        cur_conds = {c.lower() for c in _split_conditions(self.data["combatants"][row].get("conditions", ""))}
        for cond in COMMON_CONDITIONS:
            act = cond_sub.addAction(cond)
            act.setCheckable(True)
            act.setChecked(cond.lower() in cur_conds)
            act.triggered.connect(lambda _chk=False, c=cond, r=row: self.toggle_selected_condition(c, row=r))
        menu.exec(self.combat_tbl.viewport().mapToGlobal(pos))

    def sort_initiative(self):
        self.data["combatants"].sort(key=lambda c: int(c.get("init", 0)), reverse=True)
        self.data["turn_idx"] = 0
        self._save()
        self._rebuild_combat_table()

    def next_turn(self):
        items = self.data["combatants"]
        if not items:
            return
        nxt = self.data.get("turn_idx", 0) + 1
        if nxt >= len(items):
            nxt = 0
            self.data["round"] = self.data.get("round", 1) + 1
        self.data["turn_idx"] = nxt
        self._save()
        self._rebuild_combat_table()

    def remove_combatant(self):
        row = self.combat_tbl.currentRow()
        if 0 <= row < len(self.data["combatants"]):
            self.data["combatants"].pop(row)
            self.data["turn_idx"] = min(self.data.get("turn_idx", 0), max(0, len(self.data["combatants"]) - 1))
            self._save()
            self._rebuild_combat_table()

    def reset_combat_round(self):
        self.data["round"] = 1
        self.data["turn_idx"] = 0
        self._save()
        self._rebuild_combat_table()

    # --- Tab 3: Party Quick-Reference Sheet ---
    def _build_party_tab(self):
        tab = QWidget()
        lay = QVBoxLayout(tab)
        top = QHBoxLayout()
        add_p = QPushButton("+ PC")
        add_p.clicked.connect(self.add_party_member)
        rem_p = QPushButton("Remove PC")
        rem_p.clicked.connect(self.remove_party_member)
        top.addWidget(QLabel("Pinned party passive stats:"))
        top.addStretch(1)
        top.addWidget(add_p)
        top.addWidget(rem_p)
        lay.addLayout(top)

        self.party_tbl = QTableWidget(0, 6)
        self.party_tbl.setHorizontalHeaderLabels(["Character", "AC", "Passive Per/Inv", "Spell DC", "Sanity/Luck", "Languages / Notes"])
        self.party_tbl.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
        self.party_tbl.cellChanged.connect(self._on_party_edited)
        lay.addWidget(self.party_tbl, 1)
        self._rebuild_party_table()
        self.tabs.addTab(tab, "Party Sheet")

    def _rebuild_party_table(self):
        self._syncing = True
        try:
            pcs = self.data["party"]
            self.party_tbl.setRowCount(len(pcs))
            for r, pc in enumerate(pcs):
                vals = [pc.get("name", ""), pc.get("ac", ""), pc.get("passive", ""), pc.get("dc", ""), pc.get("sanity", ""), pc.get("notes", "")]
                for col, v in enumerate(vals):
                    self.party_tbl.setItem(r, col, QTableWidgetItem(str(v)))
        finally:
            self._syncing = False

    def _on_party_edited(self, row, col):
        if self._syncing or not (0 <= row < len(self.data["party"])):
            return
        keys = ("name", "ac", "passive", "dc", "sanity", "notes")
        it = self.party_tbl.item(row, col)
        self.data["party"][row][keys[col]] = it.text().strip() if it else ""
        self._save()

    def add_party_member(self, name=""):
        if not name:
            name = f"Hero {len(self.data['party']) + 1}"
        self.data["party"].append({"name": name, "ac": "", "passive": "", "dc": "", "sanity": "", "notes": ""})
        self._save()
        self._rebuild_party_table()

    def remove_party_member(self):
        row = self.party_tbl.currentRow()
        if 0 <= row < len(self.data["party"]):
            self.data["party"].pop(row)
            self._save()
            self._rebuild_party_table()

    # --- Tab 4: Progress Clocks & Trackers ---
    def _build_clocks_tab(self):
        tab = QWidget()
        lay = QVBoxLayout(tab)
        top = QHBoxLayout()
        for seg in (4, 6, 8):
            b = QPushButton(f"+ {seg}-Clock")
            b.clicked.connect(lambda checked=False, s=seg: self.add_clock(segments=s))
            top.addWidget(b)
        top.addStretch(1)
        lay.addLayout(top)

        self.clocks_scroll = QScrollArea()
        self.clocks_scroll.setWidgetResizable(True)
        self.clocks_host = QWidget()
        self.clocks_grid = QGridLayout(self.clocks_host)
        self.clocks_scroll.setWidget(self.clocks_host)
        lay.addWidget(self.clocks_scroll, 1)
        self._rebuild_clocks()
        self.tabs.addTab(tab, "Progress Clocks")

    def add_clock(self, title="", segments=6):
        if not title:
            txt, ok = QInputDialog.getText(self, "New Progress Clock", "Clock label:", text=f"Countdown ({segments})")
            if not ok or not txt.strip():
                return
            title = txt.strip()
        self.data["clocks"].append({
            "id": uuid.uuid4().hex[:8],
            "title": title,
            "segments": max(2, min(12, int(segments))),
            "filled": 0,
        })
        self._save()
        self._rebuild_clocks()

    def _rebuild_clocks(self):
        while self.clocks_grid.count():
            item = self.clocks_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        accent = self.theme.get("accent", "#89b4fa")
        for idx, clk in enumerate(self.data["clocks"]):
            card = QWidget()
            cl = QHBoxLayout(card)
            lbl = QLabel(f"{clk['title']}\n{clk['filled']}/{clk['segments']}")
            lbl.setWordWrap(True)

            def _on_chg(val, c=clk, lb=lbl):
                c["filled"] = val
                lb.setText(f"{c['title']}\n{val}/{c['segments']}")
                self._save()

            cw = ClockWidget(clk["segments"], clk["filled"], color=accent, on_change=_on_chg)
            del_b = QPushButton("×")
            del_b.setFixedWidth(26)
            del_b.clicked.connect(lambda checked=False, i=idx: self._remove_clock(i))
            cl.addWidget(cw)
            cl.addWidget(lbl, 1)
            cl.addWidget(del_b)
            self.clocks_grid.addWidget(card, idx // 2, idx % 2)
        self.clocks_grid.setRowStretch((len(self.data["clocks"]) // 2) + 1, 1)

    def _remove_clock(self, idx):
        if 0 <= idx < len(self.data["clocks"]):
            self.data["clocks"].pop(idx)
            self._save()
            self._rebuild_clocks()
