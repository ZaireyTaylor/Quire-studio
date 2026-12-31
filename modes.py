import os
import re
from edition import PROFILE

MODE_ORDER = (
    "book", "uni", "campaign", "journal",
    "screenplay", "short_story", "research", "poetry",
    "blog", "wiki", "narrative",
)
CORE_MODES = ("book", "uni")
EXTRA_MODES = tuple(m for m in MODE_ORDER if m not in CORE_MODES)
ACADEMIC_MODES = ("uni", "research")

_APP = PROFILE["app_name"]

MODES = {
    "book": {
        "id": "book",
        "menu_label": "Novel / Book Writing Mode",
        "window_title": PROFILE["book_window_title"],
        "file_menu": "&Project",
        "folder_key": "book_folder",
        "kind_label": "Book Manuscript",
        "item_singular": "a chapter",
        "open_folder": "Open Book Folder...",
        "save_now": "Save Current Chapter Now",
        "snapshots": "Chapter Snapshots...",
        "rename_item": "Rename Current Chapter...",
        "delete_item": "Delete Current Chapter...",
        "new_item": "New Chapter...",
        "new_group": "New Arc Folder...",
        "import_odt": "Convert Folder Files to .md (.docx, .odt, .rtf...)...",
        "export": "Export Manuscript / Arc / Chapter...",
        "sidebar_header": "MANUSCRIPT ARCS & CHAPTERS",
        "tree_headers": ["Chapter", "Words", "Stage"],
        "new_btn": "+ Chapter",
        "notes_header": "NOTES & WORLDBUILDING",
        "palette_kind": "Chapter",
        "top_tabs": {"chapter_notes": "Chapter Notes", "worldbuilding": "Worldbuilding"},
        "sub_tabs": {
            "characters": "Characters",
            "timeline": "Timeline",
            "lore": "Locations & Lore",
            "general": "General",
        },
        "default_stage": "In progress",
        "stages": ["In progress", "First draft completed", "To be edited/revised", "Done"],
    },
    "uni": {
        "id": "uni",
        "menu_label": "University Assessment Mode",
        "window_title": PROFILE["uni_window_title"],
        "file_menu": "&Coursework",
        "folder_key": "uni_folder",
        "kind_label": "University Assessments",
        "item_singular": "an assignment",
        "open_folder": "Open University Folder...",
        "save_now": "Save Current Assignment Now",
        "snapshots": "Assignment Snapshots...",
        "rename_item": "Rename Current Assignment / Note...",
        "delete_item": "Delete Current Assignment / Note...",
        "new_item": "New Assignment...",
        "new_group": "New Course / Paper Folder...",
        "import_odt": "Convert Folder Files to .md (.docx, .odt, .rtf...)...",
        "export": "Export Assignment / Course...",
        "sidebar_header": "COURSES & ASSIGNMENTS",
        "tree_headers": ["Assignment", "Words / Cap", "Stage & Due"],
        "new_btn": "+ Assignment",
        "notes_header": "NOTES, RUBRIC & REFERENCES",
        "palette_kind": "Assignment",
        "top_tabs": {"chapter_notes": "Assignment Notes", "worldbuilding": "Rubric & References"},
        "sub_tabs": {
            "characters": "Prompt & Rubric",
            "timeline": "Outline",
            "lore": "Sources & Quotes",
            "general": "References",
        },
        "default_stage": "Drafting",
        "stages": ["Researching", "Outlining", "Drafting", "Editing", "Submitted"],
    },
    "campaign": {
        "id": "campaign",
        "menu_label": "TTRPG Campaign Mode",
        "window_title": PROFILE["campaign_window_title"],
        "file_menu": "&Campaign",
        "folder_key": "campaign_folder",
        "kind_label": "TTRPG Campaign",
        "item_singular": "a session",
        "open_folder": "Open Campaign Folder...",
        "save_now": "Save Current Session Now",
        "snapshots": "Session Snapshots...",
        "rename_item": "Rename Current Session / Entry...",
        "delete_item": "Delete Current Session / Entry...",
        "new_item": "New Session / Entry...",
        "new_group": "New Arc / Region Folder...",
        "import_odt": "Convert Folder Files to .md (.docx, .odt, .rtf...)...",
        "export": "Export Campaign / Arc / Session...",
        "sidebar_header": "ARCS & SESSIONS",
        "tree_headers": ["Session / Entry", "Words", "Status"],
        "new_btn": "+ Session",
        "notes_header": "SESSION NOTES & CAMPAIGN LORE",
        "palette_kind": "Session",
        "top_tabs": {"chapter_notes": "Session Notes", "worldbuilding": "Campaign Lore"},
        "sub_tabs": {
            "characters": "NPCs",
            "timeline": "Factions",
            "lore": "Locations",
            "general": "Plot Hooks",
        },
        "default_stage": "Prepping",
        "stages": ["Idea", "Prepping", "Ready to Run", "Played", "Archived"],
    },
    "journal": {
        "id": "journal",
        "menu_label": "Daily Journal Mode",
        "window_title": PROFILE["journal_window_title"],
        "file_menu": "&Journal",
        "folder_key": "journal_folder",
        "kind_label": "Daily Journal",
        "item_singular": "an entry",
        "open_folder": "Open Journal Folder...",
        "save_now": "Save Current Entry Now",
        "snapshots": "Entry Snapshots...",
        "rename_item": "Rename Current Entry...",
        "delete_item": "Delete Current Entry...",
        "new_item": "Today's Entry",
        "new_group": "New Topic / Month Folder...",
        "import_odt": "Convert Folder Files to .md (.docx, .odt, .rtf...)...",
        "export": "Export Journal / Month / Entry...",
        "sidebar_header": "JOURNAL ENTRIES",
        "tree_headers": ["Entry", "Words", "Tag"],
        "new_btn": "+ Today",
        "notes_header": "REFLECTIONS & COMMONPLACE",
        "palette_kind": "Entry",
        "top_tabs": {"chapter_notes": "Entry Notes", "worldbuilding": "Commonplace"},
        "sub_tabs": {
            "characters": "Highlights",
            "timeline": "Ideas",
            "lore": "Quotes",
            "general": "Goals",
        },
        "default_stage": "Reflection",
        "stages": ["Reflection", "Gratitude", "Idea", "Milestone", "Pinned"],
    },
    "screenplay": {
        "id": "screenplay",
        "menu_label": "Screenwriting / Playwriting Mode",
        "window_title": f"{_APP} — Screenplay Studio",
        "file_menu": "&Script",
        "folder_key": "screenplay_folder",
        "kind_label": "Screenplay / Play",
        "item_singular": "a scene",
        "open_folder": "Open Script Folder...",
        "save_now": "Save Current Scene Now",
        "snapshots": "Scene Snapshots...",
        "rename_item": "Rename Current Scene...",
        "delete_item": "Delete Current Scene...",
        "new_item": "New Scene...",
        "new_group": "New Act / Sequence Folder...",
        "import_odt": "Convert Folder Files to .md (.docx, .odt, .rtf...)...",
        "export": "Export Script / Act / Scene...",
        "sidebar_header": "ACTS & SCENES",
        "tree_headers": ["Scene", "Words", "Pass"],
        "new_btn": "+ Scene",
        "notes_header": "SCENE NOTES & BIBLE",
        "palette_kind": "Scene",
        "top_tabs": {"chapter_notes": "Scene Notes", "worldbuilding": "Script Bible"},
        "sub_tabs": {
            "characters": "Characters",
            "timeline": "Beat Sheet",
            "lore": "Locations",
            "general": "Dialogue Ideas",
        },
        "default_stage": "Outline",
        "stages": ["Outline", "First Pass", "Polish", "Locked"],
    },
    "short_story": {
        "id": "short_story",
        "menu_label": "Short Story / Anthology Mode",
        "window_title": f"{_APP} — Short Story Studio",
        "file_menu": "&Stories",
        "folder_key": "short_story_folder",
        "kind_label": "Short Story Collection",
        "item_singular": "a story",
        "open_folder": "Open Stories Folder...",
        "save_now": "Save Current Story Now",
        "snapshots": "Story Snapshots...",
        "rename_item": "Rename Current Story...",
        "delete_item": "Delete Current Story...",
        "new_item": "New Story...",
        "new_group": "New Anthology / Theme Folder...",
        "import_odt": "Convert Folder Files to .md (.docx, .odt, .rtf...)...",
        "export": "Export Anthology / Story...",
        "sidebar_header": "COLLECTIONS & STORIES",
        "tree_headers": ["Story", "Words / Cap", "Market Status"],
        "new_btn": "+ Story",
        "notes_header": "STORY NOTES & SUBMISSIONS",
        "palette_kind": "Story",
        "top_tabs": {"chapter_notes": "Story Notes", "worldbuilding": "Anthology"},
        "sub_tabs": {
            "characters": "Characters",
            "timeline": "Markets",
            "lore": "Themes",
            "general": "Cover Notes",
        },
        "default_stage": "Drafting",
        "stages": ["Drafting", "Revising", "Submitting", "Accepted", "Published"],
    },
    "research": {
        "id": "research",
        "menu_label": "Research / Thesis Mode",
        "window_title": f"{_APP} — Research & Thesis Studio",
        "file_menu": "&Research",
        "folder_key": "research_folder",
        "kind_label": "Research / Thesis",
        "item_singular": "a section",
        "open_folder": "Open Research Folder...",
        "save_now": "Save Current Section Now",
        "snapshots": "Section Snapshots...",
        "rename_item": "Rename Current Section...",
        "delete_item": "Delete Current Section...",
        "new_item": "New Section...",
        "new_group": "New Chapter / Study Folder...",
        "import_odt": "Convert Folder Files to .md (.docx, .odt, .rtf...)...",
        "export": "Export Thesis / Section...",
        "sidebar_header": "THESIS & SECTIONS",
        "tree_headers": ["Section", "Words / Cap", "Status"],
        "new_btn": "+ Section",
        "notes_header": "NOTES & LITERATURE",
        "palette_kind": "Section",
        "top_tabs": {"chapter_notes": "Section Notes", "worldbuilding": "Literature"},
        "sub_tabs": {
            "characters": "Hypothesis",
            "timeline": "Methodology",
            "lore": "Sources & Quotes",
            "general": "References",
        },
        "default_stage": "Lit Review",
        "stages": ["Lit Review", "Outlining", "Drafting", "Peer Review", "Final"],
    },
    "poetry": {
        "id": "poetry",
        "menu_label": "Poetry / Lyric Mode",
        "window_title": f"{_APP} — Poetry & Lyric Studio",
        "file_menu": "&Verse",
        "folder_key": "poetry_folder",
        "kind_label": "Poetry / Lyrics",
        "item_singular": "a poem",
        "open_folder": "Open Poetry Folder...",
        "save_now": "Save Current Poem Now",
        "snapshots": "Poem Snapshots...",
        "rename_item": "Rename Current Poem...",
        "delete_item": "Delete Current Poem...",
        "new_item": "New Poem / Lyric...",
        "new_group": "New Chapbook / Album Folder...",
        "import_odt": "Convert Folder Files to .md (.docx, .odt, .rtf...)...",
        "export": "Export Chapbook / Poem...",
        "sidebar_header": "COLLECTIONS & POEMS",
        "tree_headers": ["Poem / Track", "Words", "Stage"],
        "new_btn": "+ Poem",
        "notes_header": "IMAGERY & MOTIFS",
        "palette_kind": "Poem",
        "top_tabs": {"chapter_notes": "Poem Notes", "worldbuilding": "Motifs & Meter"},
        "sub_tabs": {
            "characters": "Images",
            "timeline": "Rhyme Bank",
            "lore": "Phrases",
            "general": "Themes",
        },
        "default_stage": "Seed",
        "stages": ["Seed", "Draft", "Shaping", "Finished"],
    },
    "blog": {
        "id": "blog",
        "menu_label": "Blog / Newsletter Mode",
        "window_title": f"{_APP} — Blog & Newsletter Studio",
        "file_menu": "&Posts",
        "folder_key": "blog_folder",
        "kind_label": "Blog / Newsletter",
        "item_singular": "a post",
        "open_folder": "Open Posts Folder...",
        "save_now": "Save Current Post Now",
        "snapshots": "Post Snapshots...",
        "rename_item": "Rename Current Post...",
        "delete_item": "Delete Current Post...",
        "new_item": "New Post / Issue...",
        "new_group": "New Series / Topic Folder...",
        "import_odt": "Convert Folder Files to .md (.docx, .odt, .rtf...)...",
        "export": "Export Series / Post...",
        "sidebar_header": "SERIES & POSTS",
        "tree_headers": ["Post / Issue", "Words", "Pipeline"],
        "new_btn": "+ Post",
        "notes_header": "BRIEFS & DISTRIBUTION",
        "palette_kind": "Post",
        "top_tabs": {"chapter_notes": "Post Brief", "worldbuilding": "Editorial"},
        "sub_tabs": {
            "characters": "Audience",
            "timeline": "Schedule",
            "lore": "Links & SEO",
            "general": "Snippets",
        },
        "default_stage": "Pitch",
        "stages": ["Pitch", "Drafting", "Scheduled", "Published"],
    },
    "wiki": {
        "id": "wiki",
        "menu_label": "Knowledge Base / Wiki Mode",
        "window_title": f"{_APP} — Personal Wiki",
        "file_menu": "&Vault",
        "folder_key": "wiki_folder",
        "kind_label": "Knowledge Vault",
        "item_singular": "a page",
        "open_folder": "Open Vault Folder...",
        "save_now": "Save Current Page Now",
        "snapshots": "Page Snapshots...",
        "rename_item": "Rename Current Page...",
        "delete_item": "Delete Current Page...",
        "new_item": "New Wiki Page...",
        "new_group": "New Topic Folder...",
        "import_odt": "Convert Folder Files to .md (.docx, .odt, .rtf...)...",
        "export": "Export Vault / Topic / Page...",
        "sidebar_header": "TOPICS & PAGES",
        "tree_headers": ["Page", "Words", "Maturity"],
        "new_btn": "+ Page",
        "notes_header": "BACKLINKS & SCRATCHPAD",
        "palette_kind": "Page",
        "top_tabs": {"chapter_notes": "Page Notes", "worldbuilding": "Index"},
        "sub_tabs": {
            "characters": "Bookmarks",
            "timeline": "Open Questions",
            "lore": "Tags",
            "general": "Scratchpad",
        },
        "default_stage": "Evergreen",
        "stages": ["Stub", "Growing", "Evergreen", "Archived"],
    },
    "narrative": {
        "id": "narrative",
        "menu_label": "Comic / Game Narrative Mode",
        "window_title": f"{_APP} — Narrative Design Studio",
        "file_menu": "&Narrative",
        "folder_key": "narrative_folder",
        "kind_label": "Interactive Narrative",
        "item_singular": "a node",
        "open_folder": "Open Narrative Folder...",
        "save_now": "Save Current Node Now",
        "snapshots": "Node Snapshots...",
        "rename_item": "Rename Current Node...",
        "delete_item": "Delete Current Node...",
        "new_item": "New Scene / Node...",
        "new_group": "New Issue / Act / Quest Folder...",
        "import_odt": "Convert Folder Files to .md (.docx, .odt, .rtf...)...",
        "export": "Export Script / Act / Node...",
        "sidebar_header": "ACTS / ISSUES & NODES",
        "tree_headers": ["Node / Panel", "Words", "Status"],
        "new_btn": "+ Node",
        "notes_header": "DIALOGUE & BARKS",
        "palette_kind": "Node",
        "top_tabs": {"chapter_notes": "Node Notes", "worldbuilding": "Design Bible"},
        "sub_tabs": {
            "characters": "Cast & Voice",
            "timeline": "Flags & State",
            "lore": "World",
            "general": "Barks",
        },
        "default_stage": "Blocked",
        "stages": ["Blocked", "Drafting", "VO Ready", "Shipped"],
    },
}

MODE_DESCRIPTIONS = {
    "book": "Novels & long-form fiction with Arcs, snapshots, timeline & EPUB/PDF export.",
    "uni": "Coursework & essays with ±10% safe-zone meter, lecture notes & APA 7th helpers.",
    "campaign": "TTRPG prep & play with [[Wiki-Links]], GM secrets, dice roller, combat & clocks.",
    "journal": "Daily reflections with one-click + Today entries, streaks & commonplace notes.",
    "screenplay": "Scripts & plays with INT./EXT. highlighting and ~1 page/min runtime estimates.",
    "short_story": "Anthologies & contest submissions with word caps and market status tracking.",
    "research": "Dissertations & long-form papers with literature notes, [[Wiki-Links]] & APA helpers.",
    "poetry": "Verse & lyrics with live syllable count, line count & stanza metrics.",
    "blog": "Posts & newsletters with reading time, Flesch-Kincaid grade & publish pipeline.",
    "wiki": "Personal knowledge base with [[Wiki-Links]], live backlinks & zero word-goal pressure.",
    "narrative": "Comics & branching game scripts with [[CHOICE: ...]] markers & dialogue counts.",
}

MODE_GUIDES = {
    "book": """# Novel / Book Writing Mode

Good for novels, novellas, serials, and multi-arc fiction.

## Getting Started
1. Open or create a novel folder from **Project > Open Book Folder...** or the Welcome screen.
2. Add Arc folders (`Arc 1`, `Arc 2`, ...) and create chapters with **+ Chapter**.
3. Put character sheets, lore, and outlines in the **Worldbuilding** tabs. They don't count toward book word totals.

## Useful Tools
- Switch between *Paragraph Gap* and *First-Line Indent* in `Aa Styles` or Preferences.
- **Story Timeline (`Ctrl+Shift+T`)** tracks who is where across timepoints, with multiple chapters per beat.
- Right-click any chapter for **Snapshots...** to diff or restore earlier drafts. Bulk Find & Replace (`Ctrl+Shift+F`) snapshots first.
- Use **View > Continuous Multi-File View** to edit several chapters in one scroll. Paste screenshots straight in and they'll save to `images/`.
- `Shift+F7` walks through misspellings, `F7` checks tense/prose, and `Ctrl+Shift+A` builds a review prompt.
- Inline markers like `[[TODO: ...]]` stay out of word counts and exports (`Ctrl+Shift+M` lists them all). Link notes with `[[Wiki-Links]]` and `#tags`.
- Export (`Ctrl+E`) to A5 PDF, `.docx`, `.odt`, `.epub`, or `.md`.
""",
    "uni": """# University Assessment Mode

Good for essays, reports, reflections, and weekly lecture notes.

## Getting Started
1. Open your coursework folder with subfolders per course or paper.
2. Put class notes in a `Lecture Notes/` folder (or right-click > *Mark as Lecture Note*). They stay out of assessment word totals and exports.
3. Set each assignment's word cap and due date under **Goals > Set Assignment Word Cap & Due Date...**.

## Useful Tools
- The bottom bar turns green inside 90%–110% of your word cap, amber in the +10% buffer, and red over +10%, plus *words/day needed*.
- **Write > Academic** and the bottom notes bar give you APA in-text cites, A–Z reference sorting, and the Source Library (`Ctrl+Shift+R`, with BibTeX import).
- Leading cover pages and trailing `## References` sections are left out of assessable word counts.
- Export (`Ctrl+E`) to 12pt double-spaced A4 `.pdf` or `.docx` with an optional cover page and references page.
""",
    "campaign": """# TTRPG Campaign Mode

Good for running 5e, PF2e, Call of Cthulhu, Blades, PbtA, and indie games.

## Getting Started
1. Make a campaign folder with Arc or Region subfolders and add sessions with **+ Session**.
2. Use the top Date / Recap strip to track the in-world day (`-1d` / `+1d`) and your recap.
3. Press **Ctrl+Shift+G** for the GM Toolkit alongside your notes.

## Useful Tools
- In **Play Mode (`Ctrl+Shift+V`)**, dice like `1d20+5` or `4dF` turn into clickable links that roll and log automatically. Click `[[Wiki-Links]]` to jump between notes with Back/Forward, auto-TOC, backlinks, and clickable `- [ ]` checkboxes.
- Wrap hidden details in `[[GM: ...]]` or `[[SECRET: ...]]`. **Player View** hides them on screen, **Copy Handout** copies a clean version to your clipboard, and Export Studio's **Player Handout** option strips them from files.
- The GM Toolkit has `kh`/`kl`/exploding/`4dF` dice, **+ Pin** custom buttons, **Insert Result**, and random table scanning for either the current doc or the whole campaign.
- Combat tracker includes **Load Party**, **Duplicate**, **Roll Init**, **From Statblock**, quick Damage/Heal (Temp HP first, auto-marks `Downed` at 0), condition toggles, party stats, and progress clocks.
- Lines starting with `> ` show as read-aloud boxes. Open maps (`.png`/`.jpg`/`.webp`/`.svg`) in Split View (`Ctrl+\\`). Templates live under **Write > Campaign (GM) > Insert Template**.
""",
    "journal": """# Daily Journal Mode

Good for daily reflections, gratitude logs, morning pages, and commonplace notes.

## Getting Started
1. Open or create a journal folder.
2. Click **+ Today** to open or create `YYYY-MM/YYYY-MM-DD.md` with today's date.
3. Check the bottom bar for your streak and press `Ctrl+H` for the 12-week heatmap.

## Useful Tools
- Use the Commonplace tabs (*Highlights*, *Ideas*, *Quotes*, *Goals*) for notes separate from daily entries.
- Click the banner stage pill to tag entries as *Reflection*, *Gratitude*, *Idea*, *Milestone*, or *Pinned*.
- Filter entries in the sidebar by date or tag.
""",
    "screenplay": """# Screenwriting / Playwriting Mode

Good for feature scripts, pilots, shorts, audio dramas, and stage plays.

## Getting Started
1. Add Act folders (`Act 1`, `Act 2`, `Act 3`) and scenes with **+ Scene**.
2. Start scene headings with `INT.`, `EXT.`, or `INT./EXT.` so they bold automatically.

## Useful Tools
- The bottom bar estimates runtime at roughly 220 words per minute/page for the current scene and the full script.
- Keep characters, beat sheets, locations, and dialogue snippets in the right drawer.
- **Write > Screenplay** inserts headings, character/dialogue blocks, parentheticals, and `CUT TO:` transitions.
- Track scenes through `Outline > First Pass > Polish > Locked`, and use **Story Timeline (`Ctrl+Shift+T`)** to track character positions.
""",
    "short_story": """# Short Story / Anthology Mode

Good for short fiction, flash fiction, submissions, and anthologies.

## Getting Started
1. Group stories into anthology or theme folders and create drafts with **+ Story**.
2. Set a market word limit and deadline under **Goals > Set Assignment Word Cap & Due Date...**.

## Useful Tools
- The bottom bar turns green inside 90%–110% of the cap, amber in the +10% buffer, and red over the limit.
- **Write > Short Story > Submissions Tracker...** logs markets, dates sent, status, and notes.
- Export (`Ctrl+E`) a single story or compile a whole folder into `.epub`, `.pdf`, or `.docx`.
""",
    "research": """# Research / Thesis Mode

Good for theses, dissertations, lit reviews, and long papers.

## Getting Started
1. Put chapters or sections in folders (`01 Intro`, `02 Lit Review`, `03 Methodology`).
2. Save quotes, page numbers, and citation metadata in **Write > Academic > Lecture Notes & Source Library** (`Ctrl+Shift+R`).

## Useful Tools
- Set section word caps and due dates under **Goals**. The bottom bar turns green inside 90%–110%, amber in the +10% buffer, and red over +10%, with *words/day needed*.
- Trailing `## References` and cover pages don't count toward word totals. Inserting from the Source Library / APA helper appends formatted entries to your **References** tab and bundles them on export.
- Export (`Ctrl+E`) and print use A4 double-spaced formatting.
- Link concepts with `[[Wiki-Links]]` (`Ctrl+Click` opens in Split View). `F7` flags contractions and informal phrasing.
""",
    "poetry": """# Poetry / Lyric Mode

Good for poems, chapbooks, spoken word, and lyrics.

## Getting Started
1. Make chapbook or album folders and add pieces with **+ Poem**.
2. Use single line breaks for lines and blank lines between stanzas.

## Useful Tools
- The bottom bar counts words, lines, stanzas, and estimated syllables (`~X syl`). **Write > Poetry > Line-by-Line Syllable Breakdown...** shows counts per line.
- Keep *Images*, *Rhyme Bank*, *Phrases*, and *Themes* in the right drawer.
- Center or right-align lines from the format bar; alignment carries over to PDF/ODT exports.
""",
    "blog": """# Blog / Newsletter Mode

Good for newsletters, essays, dev logs, Substack/Ghost drafts, and series.

## Getting Started
1. Organize posts into series or topic folders and create drafts with **+ Post**.
2. Move posts through `Pitch > Drafting > Scheduled > Published`.

## Useful Tools
- The bottom bar shows reading time (`~X min read`) and Flesch-Kincaid grade level.
- Keep *Audience*, *Schedule*, *Links & SEO*, and *Snippets* in the right drawer.
- **Write > Blog / Newsletter > Insert YAML Frontmatter** adds header metadata. **Copy as Clean HTML** strips `[[TODO: ...]]` markers for pasting into Substack, Ghost, or WordPress.
""",
    "wiki": """# Knowledge Base / Wiki Mode

Good for personal wikis, study hubs, recipes, hobby notes, and vaults.

## Getting Started
1. Group notes into Topic folders and add pages with **+ Page**.
2. Link notes with `[[Page Name]]`.

## Useful Tools
- **Browse Wiki (`Ctrl+Shift+V`)** opens a clean reader with Back/Forward (`Alt+Left` / `Alt+Right` or mouse buttons), Home, clickable folder breadcrumbs, **Outline**, an automatic **On This Page** table of contents (3+ headings), and **Search Vault**. It hides the Notes drawer and shrinks the sidebar to `EXPLORE` until you switch back to editing.
- Click any `[[Wiki-Link]]` to navigate, click a missing `[[Link]]+` to create that page, toggle `- [ ]` checkboxes directly, and use `> [!NOTE]` / `TIP` / `IMPORTANT` / `WARNING` / `CAUTION` callouts or `mermaid` flowcharts.
- The bottom bar tracks page words, backlinks, and total vault pages with no daily quota pressure.
- **Write > Backlinks & #Tags...** lists incoming links and tags across the vault.
- Stages follow `Stub > Growing > Evergreen > Archived`.
""",
    "narrative": """# Comic / Game Narrative Mode

Good for comics, visual novels, interactive fiction, and game dialogue.

## Getting Started
1. Put scripts into Issue, Act, or Quest folders and add pages/nodes with **+ Node**.
2. Write branching choices as `[[CHOICE: Text]]` and speaker lines as `CHARACTER: Line`.

## Useful Tools
- The bottom bar counts words, choices, and dialogue lines.
- Use the right drawer for *Cast & Voice*, *Flags & State*, *World*, and *Barks*.
- Track nodes through `Blocked > Drafting > VO Ready > Shipped`. **Write > Narrative** inserts comic panels and offers **Export Dialogue CSV...** for Godot, Unity, or voice actors.
""",
}


def get_mode_cfg(mode_id):
    return MODES.get(mode_id, MODES["book"])


# --- Lightweight pure-Python mode metrics ---
_SYL_WORD_RE = re.compile(r"[A-Za-z]+")
_VOWEL_GROUP_RE = re.compile(r"[aeiouyAEIOUY]+")


def estimate_syllables(text):
    total = 0
    for w in _SYL_WORD_RE.findall(text or ""):
        wl = w.lower()
        if len(wl) <= 3:
            total += 1
            continue
        wl_trim = re.sub(r"(?:[^laeiouy]es|ed|[^laeiouy]e)$", "", wl)
        wl_trim = re.sub(r"^y", "", wl_trim)
        groups = _VOWEL_GROUP_RE.findall(wl_trim)
        total += max(1, len(groups))
    return total


def flesch_kincaid_grade(text):
    words = _SYL_WORD_RE.findall(text or "")
    if len(words) < 5:
        return 0.0
    sents = max(1, len(re.findall(r"[.!?]+", text or "")))
    syls = estimate_syllables(text)
    grade = 0.39 * (len(words) / sents) + 11.8 * (syls / len(words)) - 15.59
    return max(0.0, round(grade, 1))


def count_backlinks(root_folder, target_rel):
    if not root_folder or not target_rel or not os.path.isdir(root_folder):
        return 0
    stem = os.path.splitext(os.path.basename(target_rel))[0].lower()
    if not stem:
        return 0
    pat = re.compile(r"\[\[\s*" + re.escape(stem) + r"\s*\]\]", re.IGNORECASE)
    target_norm = target_rel.replace("\\", "/").lower()
    hits = 0
    for dp, dns, fns in os.walk(root_folder):
        dns[:] = [d for d in dns if not d.startswith(".")]
        for fn in fns:
            if not fn.lower().endswith(".md") or fn.startswith("."):
                continue
            fp = os.path.join(dp, fn)
            rel = os.path.relpath(fp, root_folder).replace("\\", "/").lower()
            if rel == target_norm:
                continue
            try:
                with open(fp, "r", encoding="utf-8", errors="replace") as f:
                    if pat.search(f.read()):
                        hits += 1
            except Exception:
                continue
    return hits


_CHOICE_RE = re.compile(r"\[\[CHOICE\s*:.*?\]\]", re.IGNORECASE)
_DIALOGUE_CUE_RE = re.compile(r"^[A-Z][A-Z0-9 _.'-]{1,28}:\s+\S")


def count_narrative_stats(text):
    t = text or ""
    choices = len(_CHOICE_RE.findall(t))
    dialogue = sum(1 for ln in t.splitlines() if _DIALOGUE_CUE_RE.match(ln.strip()))
    return {"choices": choices, "dialogue_lines": dialogue}
