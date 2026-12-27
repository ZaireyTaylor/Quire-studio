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
    "book": """# Novel / Book Writing Mode — Guide

## Best For
Full-length novels, novellas, serials, and multi-arc fiction.

## Quick Start
1. Open or create a novel folder (`Project → Open Book Folder...` or Welcome screen **New Novel...**).
2. Create Arc folders (`Arc 1`, `Arc 2`, ...) and add chapters with **+ Chapter**.
3. Use **Worldbuilding** tabs (*Characters*, *Timeline*, *Locations & Lore*, *General*) to store reference notes excluded from book word counts.

## Key Tools
- **Paragraph Styles:** Defaults to *Paragraph Gap* (clear gap on Enter). Switch to *First-Line Indent* in `Aa Styles` or `Preferences`.
- **Story Timeline (`Ctrl+Shift+T`):** Track where characters are across timepoints and assign **multiple chapters** to any timepoint.
- **Snapshots & Bulk Replace:** Right-click any chapter → *Snapshots...* to compare diffs or restore drafts. Bulk Find & Replace (`Ctrl+Shift+F`) snapshots automatically.
- **Proofreading:** `Shift+F7` interactive Spellcheck Walkthrough, `F7` prose/tense/craft check, or AI Deep Review (auto-detects local AI CLIs or builds a copy-paste prompt for a single chapter, Arc, or full book).
- **Markers, Links & #Tags:** Use `[[TODO: ...]]`, `[[CHECK: ...]]`, or `[[NOTE: ...]]` inline (highlighted, excluded from word counts, auto-stripped on export, browsable via `Ctrl+Shift+M`). Link scenes/notes with `[[Wiki-Links]]` (`Ctrl+Click` to open in Split View) and `#tags` (**Write → Backlinks & #Tags...**).
- **Export (`Ctrl+E`):** A5 paperback PDF, `.docx`, `.odt`, `.epub`, or `.md`.
""",
    "uni": """# University Assessment Mode — Guide

## Best For
Essays, reports, reflective journals, and weekly lecture notes.

## Quick Start
1. Open your coursework folder (organize subfolders by course code or paper).
2. Keep essays as assessments and store class notes in a `Lecture Notes/` folder (or right-click → *Mark as Lecture Note*). Lecture notes are automatically excluded from assessment word totals and exports.
3. Select an assessment and set its word cap & due date under **Goals → Set Assignment Word Cap & Due Date...**.

## Key Tools
- **±10% Safe-Zone Meter:** Bottom bar turns **green** inside 90%–110% of your word cap, **amber** inside the +10% buffer, and **red** above +10%, plus live *words/day needed*.
- **APA 7th Helpers:** Use the bottom notes bar or **Write → Academic** for `+ APA In-Text Cite`, `Sort References A–Z`, and **Source Library** (`Ctrl+Shift+R`, now with **Import BibTeX...**).
- **Word-Count Exclusions:** Leading cover pages and trailing `## References` sections are automatically excluded from assessable counts.
- **Export (`Ctrl+E`):** 12pt double-spaced A4 `.pdf` or `.docx` with optional institution cover page and References on a final page.
""",
    "campaign": """# TTRPG Campaign Mode — Guide

## Best For
Running tabletop RPGs (5e, PF2e, Call of Cthulhu, Blades in the Dark, PbtA, indie systems).

## Quick Start
1. Create a campaign folder with Arc/Region subfolders and add sessions with **+ Session**.
2. Use the top **Date / Recap** strip to track the in-world day (`-1d` / `+1d`) and your *"Previously on..."* recap.
3. Open **GM Tools** (`Ctrl+Shift+G`) for the modeless toolkit alongside your session notes.

## Key Tools
- **GM Toolkit:** Dice roller (`1d20+5`, `2d20kh1`, `2d20kl1`, `1d100`, `4d6kh3`, `1d10!`), random table roller, Combat/Initiative/HP tracker, Party passive-stat sheet, and interactive 4/6/8-step Progress Clocks.
- **Clickable `[[Wiki-Links]]`:** Write `[[Lyra]]` or `[[Tavern]]` and **Ctrl+Click** to open matching files/notes in Split View (`Ctrl+\\`).
- **GM Secrets & Player Handouts:** Wrap traps/DCs/twists in `[[GM: ...]]` or `[[SECRET: ...]]` (highlighted purple). Tick **Player Handout** in Export Studio (`Ctrl+E`) to strip secrets cleanly.
- **Read-Aloud Boxes:** Start lines with `> ` for warm-tinted read-aloud text in the editor and boxed cream callouts in PDF/Print exports.
- **Maps & Templates:** Select `.png`/`.jpg`/`.webp`/`.svg` files in Split View (`Ctrl+\\`) with zoom controls. Insert prep cards under **Write → Campaign (GM) → Insert Template**.
""",
    "journal": """# Daily Journal Mode — Guide

## Best For
Daily reflections, gratitude logs, morning pages, and commonplace notes.

## Quick Start
1. Open or create a journal folder.
2. Click **+ Today** to automatically create/open `YYYY-MM/YYYY-MM-DD.md` stamped with today's date.
3. Track consistency with the live **Streak** counter in the bottom bar and the 12-week calendar heatmap (`Ctrl+H`).

## Key Tools
- **Commonplace Tabs:** Store *Highlights*, *Ideas*, *Quotes*, and *Goals* separately from your daily entries.
- **Tags / Stages:** Mark entries as *Reflection*, *Gratitude*, *Idea*, *Milestone*, or *Pinned* using the clickable stage pill in the top banner.
- **Search & Filter:** Use the sidebar filter box (`Filter chapters...`) to jump by date or tag.
""",
    "screenplay": """# Screenwriting / Playwriting Mode — Guide

## Best For
Feature scripts, TV pilots, short films, audio dramas, and stage plays.

## Quick Start
1. Create Act/Sequence folders (`Act 1`, `Act 2`, `Act 3`) and add scenes with **+ Scene**.
2. Start scene headings with `INT.`, `EXT.`, or `INT./EXT.` — they automatically highlight bold in the editor.

## Key Tools
- **Runtime Estimate:** The bottom bar calculates approximate screen time at **~220 words / 1 page per minute** for both the current scene and the full script.
- **Beat Sheet & Script Bible:** Keep character voices, beat sheets, locations, and stray dialogue lines in the right-hand drawer.
- **Script Element Snippets:** Use **Write → Screenplay** to insert scene headings, character + dialogue blocks, parentheticals, and `CUT TO:` transitions.
- **Pass Tracking:** Move scenes through `Outline → First Pass → Polish → Locked` via the banner stage pill.
- **Story Timeline (`Ctrl+Shift+T`):** Track character locations across scenes and assign multiple scenes to the same story beat.
""",
    "short_story": """# Short Story / Anthology Mode — Guide

## Best For
Standalone short fiction, flash fiction, magazine/contest submissions, and themed anthologies.

## Quick Start
1. Group stories into anthology/theme folders and create standalone pieces with **+ Story**.
2. Set a submission word limit and deadline under **Goals → Set Assignment Word Cap & Due Date...**.

## Key Tools
- **Submission Safe-Zone Meter:** When a story has a word cap, the bottom bar turns **green** inside 90%–110%, **amber** in the +10% buffer, and **red** if you exceed the market limit.
- **Submissions Tracker:** Open **Write → Short Story → Submissions Tracker...** to track markets, dates sent, status, and notes.
- **Anthology & Single-Story Export (`Ctrl+E`):** Export one story for submission or compile an entire collection into `.epub`, `.pdf`, or `.docx`.
""",
    "research": """# Research / Thesis Mode — Guide

## Best For
Honours/Masters theses, dissertations, literature reviews, and long-form non-fiction papers.

## Quick Start
1. Organize chapters/sections into folders (`01 Intro`, `02 Lit Review`, `03 Methodology`, ...).
2. Store structured quotes, page numbers, and APA 7th metadata in **Write → Academic → Lecture Notes & Source Library** (`Ctrl+Shift+R`).

## Key Tools
- **Cross-File `[[Wiki-Links]]`:** Link sections or concepts with `[[Concept]]` and **Ctrl+Click** to open side-by-side in Split View (`Ctrl+\\`).
- **Word Caps & Deadlines:** Assign targets per section or chapter; trailing `## References` and cover pages are automatically excluded from assessable counts.
- **Academic Tone Check (`F7`):** Flags contractions and informal phrasing.
""",
    "poetry": """# Poetry / Lyric Mode — Guide

## Best For
Poems, chapbooks, spoken word, and songwriting / lyrics.

## Quick Start
1. Create chapbook/album folders and add pieces with **+ Poem**.
2. Write freely using line breaks and blank lines between stanzas.

## Key Tools
- **Live Verse Metrics:** Bottom bar displays **Words**, **Lines**, **Stanzas**, and estimated **Syllables** (`~X syl`) in real time. Open **Write → Poetry → Line-by-Line Syllable Breakdown...** for per-line counts.
- **Imagery & Rhyme Bank:** Use the right-hand drawer (*Images*, *Rhyme Bank*, *Phrases*, *Themes*) to collect lines and rhymes without cluttering the poem.
- **Alignment Controls:** Center or right-align lines directly from the top format bar, preserved in Markdown and PDF/ODT exports.
""",
    "blog": """# Blog / Newsletter Mode — Guide

## Best For
Newsletters, essays, dev logs, Substack/Ghost drafts, and content series.

## Quick Start
1. Organize posts into series/topic folders and create drafts with **+ Post**.
2. Track progress through `Pitch → Drafting → Scheduled → Published`.

## Key Tools
- **Reading Time & Readability:** Bottom bar shows estimated **reading time** (`~X min read`) and live **Flesch-Kincaid Grade** level so you can tune clarity for your audience.
- **Editorial Brief Drawer:** Track *Audience*, *Schedule*, *Links & SEO*, and reusable *Snippets*.
- **Clean Export & Publishing:** Use **Write → Blog / Newsletter → Insert YAML Frontmatter** and **Copy as Clean HTML** (strips `[[TODO: ...]]` markers) for Substack, Ghost, or WordPress.
""",
    "wiki": """# Knowledge Base / Wiki Mode — Guide

## Best For
Personal wikis, study hubs, recipes, hobby logs, and Zettelkasten note vaults.

## Quick Start
1. Group notes into Topic folders and add pages with **+ Page**.
2. Connect ideas inline using `[[Page Name]]`.

## Key Tools
- **Browse Wiki (Use Mode, `Ctrl+Shift+V`):** Flip between Markdown editing and a dedicated wiki reader with **← Back**, **→ Forward** (`Alt+Left` / `Alt+Right`), **Home**, breadcrumb path & maturity stage, **Search Vault**, and **Edit Page**. Click any `[[Wiki-Link]]` to navigate in-place, click a missing link to create the page on the spot, and jump via clickable **Backlinks** and **`#Tags`** footers.
- **Zero Word-Goal Pressure:** The bottom bar focuses on **Page words**, **Backlinks**, and total **Vault pages** instead of daily quotas.
- **Backlinks & #Tags Browser:** Open **Write → Backlinks & #Tags...** to jump to every file linking back to this page or browse all `#tags` across the vault.
- **Page Maturity Stages:** Label notes as `Stub → Growing → Evergreen → Archived`.
- **Note:** Story Timeline is hidden in Wiki Mode so the workspace stays focused on connected notes.
""",
    "narrative": """# Comic / Game Narrative Mode — Guide

## Best For
Comics, graphic novels, visual novels, interactive fiction, and game dialogue/quest scripts.

## Quick Start
1. Group scripts into Issue, Act, or Quest folders and add pages/nodes with **+ Node**.
2. Mark branching options with `[[CHOICE: Text]]` (highlighted teal) and format speaker cues as `CHARACTER: Line`.

## Key Tools
- **Live Node Metrics:** Bottom bar counts **Words**, **Choices** (`[[CHOICE: ...]]`), and **Dialogue lines** (`NAME: ...`).
- **Design Bible Drawer:** Track *Cast & Voice*, *Flags & State*, *World*, and *Barks* alongside your script.
- **Pipeline & Dialogue CSV:** Move nodes through `Blocked → Drafting → VO Ready → Shipped`, insert comic panels via **Write → Narrative**, and run **Export Dialogue CSV...** for Godot/Unity/voice actors.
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
