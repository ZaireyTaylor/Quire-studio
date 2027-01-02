from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLineEdit, QListWidget, QPushButton, QSplitter, QTextBrowser,
    QVBoxLayout, QWidget,
)

from edition import IS_PUBLIC, PROFILE
from modes import MODES, MODE_GUIDES, MODE_ORDER
from updater import load_changelog_markdown


class HelpGuideMixin:
    """Built-in User Guide, mode how-tos, keyboard shortcuts, and offline release notes tab."""

    def _build_help_pages(self):
        overview_md = f"""# {PROFILE['app_name']} - Overview & Shortcuts

Open or create a project folder, pick a mode from the top tab bar (or **Project > Switch Mode**), and hit **Ctrl + S** whenever you want to save. Everything is stored as plain UTF-8 Markdown files in normal folders on your drive.

## Keyboard Shortcuts
- **F1**: Open this guide
- **Ctrl + Tab / Ctrl + Shift + Tab**: Next / previous Workspace Tab
- **Ctrl + W**: Close current tab
- **Ctrl + P**: Command Palette (jump to files, notes, or commands)
- **Ctrl + O**: Open project folder
- **Ctrl + S**: Save now
- **Ctrl + N**: New document
- **Ctrl + E**: Export (`.pdf`, `.odt`, `.docx`, `.epub`, `.md`)
- **Ctrl + B**: Cloud backup now
- **Ctrl + F**: Find in current document (Edit, Reading, and Continuous views)
- **Ctrl + Shift + F**: Find & Replace across the whole project (makes a snapshot first)
- **Ctrl + Shift + H**: Search across project with line snippets
- **Ctrl + Shift + M**: Draft markers & comments (`[[TODO: ...]]`, `[[CHECK: ...]]`)
- **Ctrl + Shift + K**: Continuity and research lookup
- **Ctrl + Shift + L**: Insert a `[[LOOKUP: ...]]` marker
- **Ctrl + Shift + T**: Story Timeline (Novel, Campaign, Screenplay, Short Story, Narrative)
- **Ctrl + Shift + V**: Reading / Preview Mode (**Browse Wiki** in Wiki mode, Play Mode in Campaign mode)
- **Alt + Left / Alt + Right**: Back / Forward in Browse Wiki & Campaign Reading Mode (mouse buttons work too)
- **Ctrl + Shift + R**: Lecture Notes & Source Library (supports BibTeX import)
- **Ctrl + Shift + A**: Deep Review / Prompt Builder
- **Ctrl + Shift + G**: TTRPG GM Toolkit
- **Shift + F7**: Spellcheck walkthrough
- **F7**: Prose, tense, and style check
- **Ctrl + T**: Start / stop writing sprint timer
- **Ctrl + G**: Word goals, writing days per week, and streak minimum
- **Ctrl + H**: Writing history, streaks, and 12-week heatmap
- **Ctrl + Shift + W**: Progress & finish-date projections
- **Ctrl + Shift + S**: Show/hide left sidebar
- **Ctrl + Shift + N**: Show/hide right Notes drawer
- **Ctrl + \\\\**: Split View (reference doc or image map)
- **F11**: Focus Mode (hide both sidebars)
- **Shift + F11**: Fullscreen window (remembered on restart)
- **Ctrl + = / Ctrl + - / Ctrl + 0**: Zoom in / out / reset
- **Ctrl + R**: Reload files, notes, dictionary, theme, and timeline
- **Ctrl + ,**: Preferences (theme, reading width, layout presets, format bar, writing options)

## Switching Modes
Use the **Workspace Tab Bar** (`+` button) to keep more than one project or mode open. You can also change the current tab's mode from **Project > Switch Mode** and hide modes you don't use in **Preferences > Writing & Panels > Enabled Modes**.

## Saving & Backups
- The activity timer pauses itself after 15 seconds with no typing (`[IDLE]`).
- Autosave runs 3 seconds after you pause typing and once a minute while you write.
- Saves write to a temp file and swap in place so a crash won't corrupt a file.
- Each chapter gets one automatic daily snapshot before its first saved change of the day (up to 14 kept; manual snapshots are never deleted). Snapshots of locked files stay encrypted.
- If a file changes on disk while you have unsaved edits, a bar asks whether to reload or keep your edits. If you leave the chapter without choosing, your edits are saved beside it as "(unsaved edits ...)".
- Deleted files go to `.trash/` along with their notes. Restore them from **Project > Trash / Restore Deleted...**.
- **Write > Privacy & File Lock** lets you password-encrypt sensitive files. They stay encrypted on disk while you edit, and so do any new snapshots. Find & Replace across the project skips them.
- **Project > Git Checkpoints...** gives you optional local commits and diffs.
- If a settings file or the word log can't be read, a copy is kept next to it with `.corrupt-` in the name.
- Cloud backups use `rclone` and cover your Markdown files, notes, word log and images, with per-project subfolders, a dry-run preview (**Preview Upload**), and a reconnect prompt if your login expires.
"""

        markers_md = """# Markers, [[Links]] & #Tags

All markers and links stay plain Markdown inside your text files.

## Draft Markers
Put reminders straight in your draft with double brackets:
- `[[TODO: Tighten this dialogue beat]]`
- `[[CHECK: Verify historical date]]`
- `[[FIX: Aria's eye colour]]`
- `[[NOTE: Foreshadow the harbour fire]]`

They're highlighted in the editor, left out of word counts, and stripped on export or **Copy as Clean HTML**. Press **Ctrl + Shift + M** to list every marker across the project and double-click a row to jump to it.

## GM Secrets
Wrap traps, DCs, or twists in `[[GM: ...]]` or `[[SECRET: ...]]`. They show in purple while you write. In Campaign Reading Mode, **Player View** hides them on screen and **Copy Handout** puts a cleaned version on your clipboard. Export Studio (**Ctrl + E**) has a **Player Handout** checkbox that strips them too.

## Narrative Choices
In Comic / Game Narrative mode, `[[CHOICE: Option text]]` highlights teal and gets counted in the bottom bar next to speaker lines (`CHARACTER: Line`).

## Wiki-Links
Write `[[Character Name]]`, `[[Tavern]]`, or `[[Chapter Title]]` to link to another file. Typing `[[` pops up autocomplete. Use **Ctrl + Click** in Edit Mode to open the target in **Split View (`Ctrl + \\\\`)**, or just click it in Browse Wiki or Campaign Reading Mode.

## Tags & Backlinks
Add `#tags` anywhere in drafts or notes (like `#subplot-a` or `#revise`). Check **Write > Backlinks & #Tags...** to see what links back to the current file and browse tags across the project. **Ctrl + Shift + K** searches names, dates, tags, and phrases across drafts and notes. **Ctrl + Shift + L** inserts a `[[LOOKUP: ...]]` marker to check later.

## Blockquotes, Callouts & Flowcharts
- Lines starting with `> ` render as a blockquote or read-aloud box.
- Starting a blockquote with `> [!NOTE]`, `> [!TIP]`, `> [!IMPORTANT]`, `> [!WARNING]`, or `> [!CAUTION]` draws a callout card in Reading Mode and exports.
- Fenced ```` ```mermaid ```` blocks (`flowchart TD` / `LR`, `graph`) render as SVG diagrams offline in Reading Mode and PDF/DOCX/ODT/EPUB exports.
"""

        spotify_note = (
            "\n- A small Spotify playback bar appears at the bottom when Spotify is open (personal builds only; toggle in **View > Panels & Layout**)."
            if not IS_PUBLIC else ""
        )
        editor_md = f"""# Editor, Panels & Tools

## Formatting & Images
Use the compact switcher bar above the page to move between **Read**, **Corkboard**, **Continuous**, and **Split** views, or toggle **Chapters**, **Notes**, and **Timeline**. The format bar right below it holds headings (**Title**, **Subtitle**, **H3**, **Main Text**), inline styles (`**bold**`, `*italic*`, `~~strike~~`), lists, and scene breaks.

- The four text alignment buttons are hidden by default to keep the toolbar calm. Turn them back on in **Preferences > Format Bar**, where you can also hide any other button or switch on hover-to-reveal.
- On smaller screens, scroll the format bar sideways with your mouse wheel.
- **Auto-Continuing Lists:** Hitting `Enter` on `- `, `* `, `+ `, `- [ ] `, or `1. ` starts the next item. Hit `Enter` on an empty item to stop, or `Shift + Enter` for a plain newline.
- Paste screenshots or drag local image files into the editor to save them in `images/` and show a preview underneath the Markdown line. Toggle previews in **Preferences > Appearance** or the Command Palette.
- Click `Aa Styles` to pick fonts, sizes, presets, line spacing (`1.0–2.0`), reading width, and paragraph gap vs first-line indent.

## Views & Comfort
- Click the stage badge in the top banner to change a file's stage.
- **Continuous Multi-File View** stacks all files in a folder so you can edit them in one scroll, with `Ctrl + F` search and inline images.
- **Corkboard** shows index-card synopses with stage filters and left/right reordering.
- **Reading / Preview Mode (`Ctrl + Shift + V`)** switches to a rendered reader. In Wiki mode it becomes **Browse Wiki**, and in Campaign mode it becomes Play Mode with clickable dice links.
- **Ctrl + Shift + H** searches the whole project and `.notes/world/` with line snippets.
- **Write > Read Aloud (TTS)** reads the current file using your OS speech engine.
- **Typewriter** scrolling, paragraph dimming, calm focus bar, delayed spellcheck, smart punctuation, and focus presets live in **Preferences** and the **Command Palette (`Ctrl + P`)**.
- The bottom bar stays quiet: it shows today's words (plus your word-cap meter in academic modes), save status, and the sprint button. Hover or click today's words for detailed stats, **Backup Now**, and **Pause Timer**.{spotify_note}

## Panels & Tabs
- Sidebars, Notes, and the Timeline dock all have collapse arrows.
- **Preferences > Writing & Panels** offers panel layout presets (**Classic**, **Swapped**, **Wide Editor**, and **Dual Screen**). Existing custom layouts stay intact, and individual panel commands remain in the Command Palette (`Ctrl + P`).
- Close Notes tabs you don't use and bring them back with `+ Tabs` or **View > Restore All Notes Tabs**. Only the active tab shows a close button so other tab names stay readable.
- **Split View (`Ctrl + \\\\`)** opens a second file or zoomable image map beside the editor.

## Folders, Imports & Files
- Both the main sidebar and **Worldbuilding > Folders** (`.notes/world/`) support nested folders.
- Type in the sidebar filter box to narrow files, paths, tags, or stages. Press `Enter` to open the first match.
- Drag files or folders to reorder or move them. Sidecar notes, snapshots, word caps, due dates, synopses, and Timeline links move with them.
- Right-click a file to rename, move, duplicate, **Split Chapter at Cursor...**, **Merge with Next Chapter...** (snapshots saved first, locked files stay locked), open **Snapshots...**, **Ignore** from word goals, mark a lecture note (University mode), or delete (moves to `.trash/`).
- Import `.docx`, `.odt`, `.rtf`, `.html`, `.epub`, `.txt`, `.org`, `.rst`, `.tex`, and `.adoc`, extract text from PDFs, or save a `.zip` backup of the whole project.

## Story Timeline (`Ctrl + Shift + T`)
Shown in Novel, Campaign, Screenplay, Short Story, and Narrative modes. Double-click headers, character names, or cells to edit in place. Right-click column headers for beat notes, move, or delete.

## Proofreading & Review
- Built-in NZ English (`en_NZ`) spellcheck with a custom dictionary, capitalization and apostrophe fixes, and plural/possessive support for custom words. Code blocks, Mermaid diagrams, image paths, and URLs are skipped.
- **Shift + F7** steps through misspellings one by one. **F7** runs a local check for tense, filter words, dialogue tags, and academic contractions.
- **Ctrl + Shift + A** builds a copy-paste review prompt with optional notes context (or sends it straight to a local tool if you have one installed).

## Goals, Export & Themes
- Set daily/weekly targets, writing days per week, an optional **Target Finish Date** (shows words needed per writing day), and streak minimums in **Ctrl + G**. View your 12-week heatmap across all projects in **Ctrl + H**.
- **Goals > Chapter Length Balance...** plots a clickable bar chart of short and long sections.
- Export (**Ctrl + E**) to `.pdf` (A5 paperback or A4 academic), `.docx` (including a **Standard Manuscript (Word .docx)** preset for agents and editors), `.odt`, `.epub` (with optional cover image), or `.md`. Custom reference templates, Print Preview, Print, and **Write > Copy as Clean HTML** are available too.
- Switch themes in **Preferences > Appearance** (or from the Command Palette): Catppuccin Mocha, Classic Paper, Warm Sepia, Nordic Slate, or Solarized Light.
- **Help > What's Changed...** shows release notes offline. Update checks run against GitHub Releases (turn off in Preferences if you prefer).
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
        dlg.setWindowTitle(f"{PROFILE['app_name']} - User Guide, Mode How-Tos & Shortcuts")
        dlg.resize(900, 620)
        lay = QVBoxLayout(dlg)
        split = QSplitter(Qt.Horizontal)

        left_box = QWidget()
        left_lay = QVBoxLayout(left_box)
        left_lay.setContentsMargins(0, 0, 0, 0)
        left_lay.setSpacing(6)
        filter_edit = QLineEdit()
        filter_edit.setPlaceholderText("Search guide & shortcuts...")
        filter_edit.setClearButtonEnabled(True)
        nav = QListWidget()
        left_box.setMinimumWidth(220)
        left_box.setMaximumWidth(280)
        left_lay.addWidget(filter_edit)
        left_lay.addWidget(nav, 1)

        guide = QTextBrowser()
        guide.setOpenExternalLinks(True)
        guide.document().setDocumentMargin(12)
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

        def _apply_filter(text):
            q = (text or "").strip().lower()
            first_visible = -1
            for i, (title, md) in enumerate(pages):
                hit = (not q) or (q in title.lower()) or (q in md.lower())
                nav.item(i).setHidden(not hit)
                if hit and first_visible < 0:
                    first_visible = i
            if q and first_visible >= 0:
                cur = nav.currentRow()
                if cur < 0 or nav.item(cur).isHidden():
                    nav.setCurrentRow(first_visible)

        nav.currentRowChanged.connect(_show_page)
        filter_edit.textChanged.connect(_apply_filter)
        filter_edit.returnPressed.connect(
            lambda: next(
                (nav.setCurrentRow(i) for i in range(nav.count()) if not nav.item(i).isHidden()),
                None,
            )
        )
        nav.setCurrentRow(active_row)
        split.addWidget(left_box)
        split.addWidget(guide)
        split.setSizes([250, 650])
        lay.addWidget(split, 1)

        btn = QPushButton("Close")
        btn.setFixedWidth(100)
        btn.clicked.connect(dlg.accept)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(btn)
        lay.addLayout(row)
        dlg.exec()
