from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QListWidget, QPushButton, QSplitter, QTextEdit, QVBoxLayout,
)

from edition import IS_PUBLIC, PROFILE
from modes import MODES, MODE_GUIDES, MODE_ORDER
from updater import load_changelog_markdown


class HelpGuideMixin:
    """Built-in User Guide, mode how-tos, keyboard shortcuts, and offline release notes tab."""

    def _build_help_pages(self):
        overview_md = f"""# {PROFILE['app_name']} — Overview & Shortcuts

## 1. Keyboard Shortcuts
- **F1**: Open this User Guide & Mode How-Tos
- **Ctrl + Tab / Ctrl + Shift + Tab**: Switch to next / previous Workspace Tab
- **Ctrl + W**: Close current Workspace Tab
- **Ctrl + P**: Command Palette (Quick Switcher for files, notes & commands)
- **Ctrl + O**: Open Project Folder
- **Ctrl + S**: Save current document immediately
- **Ctrl + N**: Create new document
- **Ctrl + E**: Open Export Studio (`.pdf`, `.odt`, `.docx`, `.epub`, `.md`)
- **Ctrl + B**: Backup project & dictionary to cloud now
- **Ctrl + F**: Find & Replace in current document
- **Ctrl + Shift + F**: Find & Replace across the whole project (auto-snapshots first)
- **Ctrl + Shift + H**: Search Across Project (with line snippets across docs & `.notes/world/`)
- **Ctrl + Shift + M**: Draft Markers & Comment Navigator (`[[TODO: ...]]`, `[[CHECK: ...]]`, etc.)
- **Ctrl + Shift + L**: Continuity & Research Lookup
- **Ctrl + Shift + T**: Story Timeline (narrative/story modes: Novel, Campaign, Screenplay, Short Story, Narrative)
- **Ctrl + Shift + V**: Toggle Reading / Preview Mode (**Browse Wiki** in Wiki Mode)
- **Alt + Left / Alt + Right**: Go Back / Forward inside **Browse Wiki** mode
- **Ctrl + Shift + R**: Lecture Notes & Source Library (with BibTeX import)
- **Ctrl + Shift + A**: AI Deep Review / Prompt Builder (auto-detects local CLIs or Copy & Paste)
- **Ctrl + Shift + G**: TTRPG GM Toolkit (Dice, Combat, Party, Clocks)
- **Shift + F7**: Interactive Spellcheck Walkthrough
- **F7**: Run NZ English Prose, Tense, Style & Tone Check
- **Ctrl + T**: Start / Stop Writing Sprint timer
- **Ctrl + G**: Edit Daily, Weekly, **Writing Days per Week**, **Streak Day Minimum** & Total word goals
- **Ctrl + H**: Open Writing History, **App-Wide Streaks** & 12-Week Heatmap
- **Ctrl + Shift + W**: Detailed Progress & Completion Projections report
- **Ctrl + Shift + S**: Toggle left-hand sidebar
- **Ctrl + Shift + N**: Toggle right-hand Notes drawer
- **Ctrl + \\\\**: Toggle Side-by-Side Reference / Image Map View
- **F11**: Focus Mode (hide left & right sidebars)
- **Shift + F11**: Fullscreen Window (remembered across launches)
- **Ctrl + = / Ctrl + - / Ctrl + 0**: Zoom In / Out / Reset Editor Zoom
- **Ctrl + R**: Full App Refresh (reload files, notes, dictionary, theme & timeline)
- **Ctrl + ,**: Open Unified Preferences (including Enabled Modes & Format Bar)

## 2. Switching & Enabling Modes
Use the **top Workspace Tab Bar** (`+` button) to keep multiple projects or modes open simultaneously and swap with a single click (`Ctrl + Tab` / `Ctrl + Shift + Tab`, `Ctrl + W` to close). You can also switch the current tab's mode under **Project → Switch Mode** and hide modes you don't use inside **Preferences → Writing & Panels → Enabled Modes**.

## 3. Timers, Autosave, Atomic Saves & Backups
- **Smart Activity Clock**: Auto-pauses after 15 seconds of inactivity (`[IDLE]`).
- **Dual Autosave**: Saves 3 seconds after you stop typing and every 1 minute during continuous writing.
- **Atomic Saves**: Chapters, notes, config, word logs, dictionaries, and timelines save via a temp file + atomic swap to prevent corruption on crash or power loss.
- **Standalone / Cloud Sync**: Uses ordered `rclone copy --update --filter` rules to prevent overwriting newer files edited on another device while keeping hidden files (like `.snapshots/`) out of backups. Also merges your word log and custom dictionary two-way.
"""

        markers_md = """# Markers, [[Links]] & #Tags

Use simple bracket and hash syntax directly in your prose. Everything stays plain Markdown so your files remain portable.

## 1. Inline Draft Markers (`[[TODO: ...]]`, `[[CHECK: ...]]`, etc.)
- Wrap reminders or revision notes anywhere in double brackets, for example:
  - `[[TODO: Tighten this dialogue beat]]`
  - `[[CHECK: Verify historical date]]`
  - `[[FIX: Aria's eye colour]]`
  - `[[NOTE: Foreshadow the harbour fire]]`
- **How they behave:**
  - Highlighted visually inside the editor so they stand out while drafting.
  - **Automatically excluded** from chapter, project, and assessment word counts.
  - **Automatically stripped** when exporting (`.pdf`, `.odt`, `.docx`, `.epub`, `.md`), printing, or running **Copy as Clean HTML**.
- **Draft Markers & Comments Navigator (`Ctrl + Shift + M`):** Lists every `[[...]]` marker across your entire project with a filter box. **Double-click** any row to jump straight to that file and line.

## 2. GM Secret Blocks (`[[GM: ...]]` / `[[SECRET: ...]]`)
- Highlighted purple in the editor for hidden traps, DCs, NPC motives, or twists.
- Tick **Player Handout** in Export Studio (`Ctrl + E`) to strip all `[[GM: ...]]` and `[[SECRET: ...]]` blocks cleanly while keeping player-facing text.

## 3. Branching Narrative Choices (`[[CHOICE: ...]]`)
- Mark interactive fiction or game dialogue branches with `[[CHOICE: Option text]]` (highlighted teal).
- Counted live in the bottom bar alongside dialogue cues (`CHARACTER: Line`) in **Comic / Game Narrative Mode**.

## 4. Clickable `[[Wiki-Links]]`
- Write `[[Character Name]]`, `[[Tavern]]`, or `[[Chapter Title]]` to link files and notes.
- **Ctrl + Click** any `[[Wiki-Link]]` to open the matching document, note, or image side-by-side in **Split View (`Ctrl + \\\\`)**.

## 5. `#Tags` & Backlinks
- Drop `#tag` labels anywhere in your drafts or notes (e.g. `#subplot-a`, `#revise`, `#lore`).
- Open **Write → Backlinks & #Tags...** to see every document linking back to the current file and browse all `#tags` across the project.
- Open **Continuity & Research Lookup (`Ctrl + Shift + L`)** to search names, dates, `#tags`, and phrases across both drafts and notes.

## 6. Read-Aloud / Blockquote Callouts
- Start any line with `> ` to render it as a warm-tinted callout block in the editor and a boxed cream callout in PDF/Print exports.
"""

        spotify_note = (
            "\n- **Spotify Mini-Player (Personal only):** Compact MPRIS2 controller in the bottom bar (auto-hides when Spotify is closed; toggle under **View → Panels & Layout**)."
            if not IS_PUBLIC else ""
        )
        editor_md = f"""# Editor, Panels & Tools

## 1. Formatting Bar, Auto-Lists & `Aa Styles`
- **Block styles & alignment:** Switch lines between **Title (`H1`)**, **Subtitle (`H2`)**, **Heading 3 (`H3`)**, and **Body**, align **Left / Center / Right / Justify**, and use live inline formatting (`**bold**`, `*italic*`, `~~strikethrough~~`, `` `code` ``), numbered lists, and scene breaks.
- **Customizable & Minimizable Format Bar:** Toggle individual buttons or turn on **Minimize Format Bar (Hover to Reveal)** inside **Preferences → Format Bar**.
- **Auto-Continuing Lists:** Pressing `Enter` on a bullet (`- `, `* `, `+ `), checkbox (`- [ ] `), or numbered list (`1. `) inserts the next item automatically; press `Enter` on an empty item (or delete the bullet) to exit, or use `Shift + Enter` for a plain newline.
- **`Aa Styles` dialog:** Customize font families, sizes, bold/italic, Style Presets, **line spacing (`1.0–2.0`)**, maximum page width, and **Paragraph Gap vs. First-Line Indent**.

## 2. Banner Controls, Views & Writing Comfort
- **Clickable Stage Pill:** Click the status badge in the banner to move the current document through your mode's stages.
- **Document Outline tab:** Live clickable list of `#` / `##` / `###` headings and footnotes inside long documents.
- **Corkboard & Reading / Preview Mode (`Ctrl + Shift + V`):** Switch narrative projects to index-card synopses, or toggle rendered Markdown reading mode (becomes **Browse Wiki** in Wiki Mode with Back/Forward/Home, clickable `[[Wiki-Links]]`, `#tags`, and Backlinks).
- **Search Across Project (`Ctrl + Shift + H`):** Fast full-text search with line snippets across both project documents and `.notes/world/`.
- **Distraction-Free Tools:** **Focus Mode (`F11`)**, **Fullscreen (`Shift + F11`)**, **Typewriter Scrolling**, **Dim Inactive Paragraphs**, **Smart Punctuation** (`—`, `…`, curly quotes), and **Zoom (`Ctrl + =` / `Ctrl + -` / `Ctrl + 0`)**.
- **Live Status Bar:** Shows word counts, live **`Selected: Xw`** count when highlighting text, daily goal bar, and a **`● Saved` / `● Unsaved`** indicator.{spotify_note}

## 3. Customizable Panels, Tabs & Split View
- **Collapse / Expand Arrows:** Hide either sidebar, the Notes drawer, or the bottom dock; large directional arrows remain along the edges to bring them back anytime.
- **`View → Panels & Layout`:** Move **Chapters** (Left / Right / Companion Window), **Notes & Worldbuilding** (Left / Right / Bottom / Companion Window), **Story Timeline** (Bottom Dock / Pop-out Window / Companion Window — narrative modes only), **Swap Left & Right Panels**, or **Reset Default Layout**.
- **Companion Window (2nd Screen):** Click `↗` on any panel header (or choose **Send All Panels to Companion Window**) to group any combination of Chapters, Notes, and Story Timeline together on a second monitor in **Side-by-Side** or **Tabbed** layout while keeping the main window pure writing. Click **Dock All Back** (or close the window) to restore them cleanly.
- **Closeable & Expanding Notes Tabs:** Selectively close tabs and reopen via `+ Tabs` or **View → Panels & Layout → Restore All Notes Tabs**. The active tab stays fully readable while inactive tabs shrink gracefully when narrow.
- **Split View (`Ctrl + \\\\`):** View any chapter, note, or zoomable image map (`.png`, `.jpg`, `.jpeg`, `.webp`, `.svg`) side-by-side.

## 4. Nested Folders, Imports & Document Management
- **Nested Folders & Worldbuilding Vault:** Create arbitrarily deep nested folders in both the main project tree and the **Worldbuilding → Folders** sub-tab (`.notes/world/`).
- **Live Filter:** Type in the sidebar filter box to narrow chapters, nested paths, tags, or stages instantly.
- **Drag-and-Drop & Move Up:** Drag files or entire folders to reorder or move them up/down the tree (or right-click **Move Up a Level** / **Move to Folder...**), preserving sidecar notes, snapshots, word caps, due dates, synopses, and Story Timeline references.
- **Right-Click Context Menu:** **Rename / Move**, **Duplicate**, **Snapshots...** (diff & restore; Bulk Find & Replace snapshots automatically), **Ignore** from word goals, **Mark as Lecture Note** (University mode), and **Delete**.
- **Multi-Format Import & Backups:** Import `.docx`, `.odt`, `.rtf`, `.html`, `.epub`, `.txt`, `.org`, `.rst`, `.tex`, and `.adoc` (or drop external files onto the sidebar, drop images into the editor, optionally split by headings), **Extract Text from PDF...**, **Export Project Backup (.zip)...**, and **Open Project Folder in File Manager**.

## 5. Story Timeline (`Ctrl + Shift + T` — Story / Narrative Modes)
- Available in **Novel**, **Campaign**, **Screenplay**, **Short Story**, and **Narrative** modes to track character locations across horizontal timepoints and assign **multiple chapters** to each timepoint.
- **Direct Inline Editing:** Double-click column headers, character names, or empty cells, or right-click headers for Beat Notes / Move / Delete.

## 6. Proofreading & Universal AI Review
- **Live NZ English Spellcheck & Auto-Fixes:** Bundled `en_NZ` dictionary + custom dictionary, capitalization & contraction apostrophe auto-fixes (including context-aware `cant` → `can't`), and plural/possessive support for custom words.
- **Spellcheck Walkthrough (`Shift + F7`) & Prose Check (`F7`):** Step through misspellings or run local tense, filter/crutch word, dialogue-tag, and academic contraction checks.
- **AI Deep Review (`Ctrl + Shift + A`):** Auto-detects installed local CLIs (**Antigravity**, **Claude Code**, **Gemini CLI**, **OpenAI Codex**, **Ollama (Local)**, **llm CLI**) or offers a **Copy & Paste Prompt Builder** if none is installed.

## 7. Goals, Updates, Export & Themes
- **Goals & App-Wide Streaks (`Ctrl + G` / `Ctrl + H`):** Choose **Writing Days per Week (`1–7`)** to auto-calculate weekly targets & due-date pace, set a **Streak Day Minimum**, and track streaks across all projects in the 12-week heatmap.
- **Auto-Check & In-App Updates:** Checks GitHub Releases on launch (toggleable in **Help** / **Preferences**) with formatted Markdown release notes and safe automatic swapping.
- **Export & Print (`Ctrl + E`):** Export to `.pdf` (A5 paperback or A4 academic), `.docx`, `.odt`, `.epub`, or `.md`, plus **Print Preview**, **Print**, and **Write → Copy as Clean HTML**.
- **Built-In Themes:** Switch anytime under **View → Theme** (`Catppuccin Mocha`, `Classic Paper`, `Warm Sepia`, `Nordic Slate`, `Solarized Light`).
"""

        pages = [
            ("Overview & Shortcuts", overview_md),
            ("Markers, [[Links]] & #Tags", markers_md),
            ("Editor, Panels & Tools", editor_md),
        ]
        for m_id in MODE_ORDER:
            lbl = MODES[m_id]["menu_label"].replace(" Mode", "")
            pages.append((lbl, MODE_GUIDES.get(m_id, f"# {lbl}\n")))
        pages.append(("What's Changed", load_changelog_markdown()))
        return pages

    def show_help_window(self):
        dlg = QDialog(self)
        dlg.setWindowTitle(f"{PROFILE['app_name']} — User Guide, Mode How-Tos & Shortcuts")
        dlg.resize(860, 600)
        lay = QVBoxLayout(dlg)
        split = QSplitter(Qt.Horizontal)
        nav = QListWidget()
        nav.setMinimumWidth(220)
        nav.setMaximumWidth(280)
        guide = QTextEdit()
        guide.setReadOnly(True)
        guide.setFont(QFont("Sans", 11))

        pages = self._build_help_pages()
        active_row = 0
        offset = 3  # Core reference pages before per-mode guides
        for idx, m_id in enumerate(MODE_ORDER):
            if m_id == self.app_mode:
                active_row = offset + idx

        for title, _md in pages:
            nav.addItem(title)

        def _show_page(row):
            if 0 <= row < len(pages):
                guide.setMarkdown(pages[row][1])

        nav.currentRowChanged.connect(_show_page)
        nav.setCurrentRow(active_row)
        split.addWidget(nav)
        split.addWidget(guide)
        split.setSizes([240, 600])
        lay.addWidget(split, 1)

        btn = QPushButton("Close")
        btn.setFixedWidth(100)
        btn.clicked.connect(dlg.accept)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(btn)
        lay.addLayout(row)
        dlg.exec()

