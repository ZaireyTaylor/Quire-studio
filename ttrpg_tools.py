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
    QLabel, QLineEdit, QPushButton, QScrollArea,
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
    r"([+-]?)\s*(?:(\d*)d(\d+)(!)?(?:(kh|kl)(\d+))?|(\d+))",
    re.IGNORECASE,
)


def roll_dice(expr, rng=None):
    """Evaluate TTRPG dice notation: NdM, khK/klK (adv/dis/drop), ! (exploding), +/- mods."""
    r = rng or random
    clean = (expr or "").strip().replace(" ", "")
    if not clean:
        raise ValueError("Enter a dice expression (e.g. 1d20+5, 2d20kh1, 4d6kh3, 1d10!).")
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
            sides = int(m.group(3))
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

    def __init__(self, parent, root_folder, get_active_text=None, theme=None, on_calendar_changed=None):
        super().__init__(parent)
        self.setWindowFlags(self.windowFlags() | Qt.Tool)
        self.setWindowTitle("TTRPG GM Toolkit")
        self.resize(780, 560)
        self.root_folder = root_folder
        self.get_active_text = get_active_text
        self.theme = theme or {}
        self.on_calendar_changed = on_calendar_changed
        self.data = load_campaign_tools(root_folder)
        self._syncing = False

        lay = QVBoxLayout(self)
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs, 1)

        self._build_dice_tab()
        self._build_combat_tab()
        self._build_party_tab()
        self._build_clocks_tab()

        foot = QHBoxLayout()
        foot.addStretch(1)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.close)
        foot.addWidget(close_btn)
        lay.addLayout(foot)

    def _save(self):
        save_campaign_tools(self.root_folder, self.data)

    # --- Tab 1: Dice Roller & Rollable Tables ---
    def _build_dice_tab(self):
        tab = QWidget()
        lay = QVBoxLayout(tab)
        quick_row = QHBoxLayout()
        for expr in ("1d20", "2d20kh1", "2d20kl1", "1d100", "1d12", "1d10!", "1d8", "1d6", "4d6kh3", "1d4"):
            b = QPushButton(expr)
            b.clicked.connect(lambda checked=False, e=expr: self.perform_roll(e))
            quick_row.addWidget(b)
        lay.addLayout(quick_row)

        expr_row = QHBoxLayout()
        self.dice_edit = QLineEdit()
        self.dice_edit.setPlaceholderText("e.g. 1d20+5, 2d20kh1+3, 4d6, 1d10!, 2d6+1d4+2")
        self.dice_edit.returnPressed.connect(lambda: self.perform_roll(self.dice_edit.text()))
        roll_btn = QPushButton("Roll")
        roll_btn.clicked.connect(lambda: self.perform_roll(self.dice_edit.text()))
        expr_row.addWidget(self.dice_edit, 1)
        expr_row.addWidget(roll_btn)
        lay.addLayout(expr_row)

        self.dice_result_lbl = QLabel("Click a quick die or enter an expression above.")
        self.dice_result_lbl.setFont(QFont("Sans", 13, QFont.Bold))
        lay.addWidget(self.dice_result_lbl)

        self.roll_log_view = QTextEdit()
        self.roll_log_view.setReadOnly(True)
        self.roll_log_view.setMaximumHeight(180)
        self._render_roll_log()
        lay.addWidget(self.roll_log_view, 1)

        # Rollable Random Tables from active document
        tbl_hdr = QHBoxLayout()
        tbl_hdr.addWidget(QLabel("Random Tables (from current document):"))
        self.tbl_combo = QComboBox()
        refresh_tbl_btn = QPushButton("Scan Doc")
        refresh_tbl_btn.clicked.connect(self.refresh_random_tables)
        roll_tbl_btn = QPushButton("Roll Table")
        roll_tbl_btn.clicked.connect(self.roll_selected_table)
        tbl_hdr.addWidget(self.tbl_combo, 1)
        tbl_hdr.addWidget(refresh_tbl_btn)
        tbl_hdr.addWidget(roll_tbl_btn)
        lay.addLayout(tbl_hdr)
        self._cached_tables = []
        self.refresh_random_tables()
        self.tabs.addTab(tab, "Dice && Tables")

    def perform_roll(self, expr):
        try:
            res = roll_dice(expr)
        except ValueError as err:
            self.dice_result_lbl.setText(str(err))
            return None
        line = f"{res['expr']}  =>  {res['total']}   ({res['detail']})"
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
        txt = self.get_active_text() if self.get_active_text else ""
        self._cached_tables = extract_rollable_tables(txt)
        self.tbl_combo.clear()
        for name, entries in self._cached_tables:
            self.tbl_combo.addItem(f"{name} ({len(entries)} items)")

    def roll_selected_table(self):
        idx = self.tbl_combo.currentIndex()
        if not (0 <= idx < len(self._cached_tables)):
            self.dice_result_lbl.setText("No rollable list/table found in the current document.")
            return None
        name, entries = self._cached_tables[idx]
        num, picked = roll_table_entry(entries)
        line = f"[{name}] #{num}/{len(entries)}: {picked}"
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
        for b in (add_btn, sort_btn, next_btn, rem_btn, reset_btn):
            top.addWidget(b)
        lay.addLayout(top)

        self.combat_tbl = QTableWidget(0, 6)
        self.combat_tbl.setHorizontalHeaderLabels(["Name", "Init", "HP", "Temp HP", "AC", "Conditions"])
        self.combat_tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.combat_tbl.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
        self.combat_tbl.cellChanged.connect(self._on_combat_edited)
        lay.addWidget(self.combat_tbl, 1)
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
