# Quire Changelog

> Tracks all major and minor changes between GitHub releases so release notes are ready whenever you publish the next `QuireStudio-Linux-x86_64.tar.gz`.

## [Unreleased]

### Major Changes

### Minor Changes

## [2.1.0] — 2026-12-28

### Major Changes
- **Major Feature Expansion (`feature_pack.py`, `formatting.py`, `exporter.py`, `dialogs.py`, `main.py`):**
  - **In-App Trash & Restore (`.trash/`):** Deleting a file now moves it (plus sidecar notes and metadata) into `.trash/` so it can be restored, deleted permanently, or emptied via **Project → Trash / Restore Deleted...**.
  - **Inline `[[Wiki-Link]]` Autocomplete:** Typing `[[` pops up a non-stealing completion list filtered as you type (`Up`/`Down`/`Enter`/`Tab`/`Esc`).
  - **Markdown Table Builder & Footnote Helper:** Upgraded **Write → Insert → Markdown Table...** with configurable rows, columns, header names, alignment, and live preview, alongside numbered footnote insertion (`[^n]`).
  - **Chapter Length Balance Chart:** New **Goals → Chapter Length Balance...** visual bar chart highlighting short (`<50%` avg) and long (`>150%` avg) sections with a dashed mean line and click-to-open bars.
  - **Vault Health & Local Link Map:** New **Write → Vault Health...** panel scanning broken `[[Wiki-Links]]` (with one-click page creation) and orphan pages, plus **Write → Local Link Map...** showing a 1-hop interactive incoming/outgoing graph for the current page.
  - **EPUB Cover & Custom `.docx`/`.odt` Templates:** Added optional **EPUB Cover Image** and **Reference Template** pickers in **Export**.
  - **Multi-Style Citations:** Expanded **Citation & Reference Helper** to support **APA 7th**, **MLA 9th**, **Chicago (Author-Date)**, and **IEEE**.
  - **Optional Local Read-Aloud (TTS):** Added **Write → Read Aloud (TTS)** using installed local Linux engines (`spd-say` / `espeak-ng` / `espeak`), stripping Markdown and draft markers before speaking.
  - **Optional File Password Lock & Encryption:** Added **Write → Privacy & File Lock** using pure-stdlib authenticated encryption (`QUIRE-ENC-V1:`, PBKDF2-HMAC-SHA256 + SHA-256 CTR + HMAC-SHA256) with transparent unlock-on-open and re-encrypt-on-save.
  - **Optional Local Git Checkpoints:** Added **Project → Git Checkpoints...** to initialize a local repo, create named checkpoints, inspect diffs, and restore individual files.

### Minor Changes
- **Spotify mini-player PySide6 D-Bus fix (`spotify_bar.py`):** Replaced `QDBusArgument.asVariant()` map unpacking (broken in PySide6 6.12 Shiboken6 bindings) with native `Properties.Get` for `PlaybackStatus`/`Volume` and `busctl --user --json=short` for `Metadata` so the bottom-bar Spotify pill detects active tracks and volume reliably with zero warnings.
- **Encrypted export safety & legacy installer cleanup (`exporter.py`, `main.py`, `build_release.sh`, `updater.py`):** Skipped locked `QUIRE-ENC-V1:` files during whole-book/folder exports (and blocked single-file export until unlocked), added a prompt to delete older plaintext `.snapshots/` when encrypting a file, cleaned up legacy `scriptorium*.desktop` / `org.scriptorium.stats` entries on install, updated remaining `updater.py` temp/User-Agent strings to Quire, and externalized personal novel overlays out of tracked source.

## [2.0.0] — 2026-12-24

### Major Changes
- **Rebranded Scriptorium → Quire:** Renamed the app, binaries (`QuirePersonal` / `QuireStudio`), widgets (`QuirePersonalWidget` / `QuireStudioWidget`), KDE plasmoid (`org.quire.stats` / `quire.plasmoid`), desktop entries, SVG icons, updater asset names, and GitHub repo URL (`https://github.com/Liam-Taylor74/Quire-studio`). Public edition is branded **Quire Studio**. Added one-time automatic config/dictionary migration from `~/.config/scriptorium*.json` to `~/.config/quire*.json` and kept `SCRIPTORIUM_EDITION` / `ScriptoriumWindow` compatibility aliases.

### Minor Changes
- **Writing days per week goal (`tracker.py`, `dialogs.py`, `main.py`):** Added a unified `GoalsDialog` (`Ctrl+G`) where writers can choose how many days a week (1–7) they plan to write, auto-calculating the weekly goal (`daily × days`) and updating finish-date and assignment due-date pace projections.
- **Post-update taskbar launcher fix (`edition.py`, `main.py`, `updater.py`, `build_release.sh`):** Fixed pinned taskbar / application menu links breaking after updates by setting `QApplication.setDesktopFileName()`, pointing `.desktop` `Exec=` entries at the stable `~/.local/bin` symlink, refreshing KDE/GNOME desktop caches in both `install_menu.sh` scripts, and re-running `install_menu.sh` inside the staged auto-updater before relaunch.
- **App-wide streaks with daily word threshold (`tracker.py`, `dialogs.py`, `main.py`):** Writing streaks and the 12-week heatmap now aggregate daily word counts across all known projects and modes, with a configurable **Streak Day Minimum** (default `50 words/day`) in **Goals** (`Ctrl+G`).
- **Formatted update changelog (`updater.py`, `formatting.py`):** Upgraded `UpdateDialog` from raw plain text to a larger (`660×500`) theme-matched Markdown `QTextBrowser` so headings, bullets, bold text, links, and code blocks in GitHub release notes are easy to read.
- **Auto-continuing lists (`editor_helpers.py`, `main.py`):** Pressing `Enter` on a Markdown bullet (`- `, `* `, `+ `), checkbox (`- [ ] `), or numbered list (`1. `) now automatically inserts the next list prefix; pressing `Enter` on an empty item (or removing the bullet) exits the list cleanly, and `Shift+Enter` inserts a plain newline.
- **Unobtrusive Spotify mini-player — Personal edition only (`spotify_bar.py`, `main.py`):** Added a compact, theme-matched bottom-bar Spotify controller (MPRIS2 over native `QtDBus`, zero extra dependencies) showing the current track/artist with Previous, Play/Pause, Next, Mute, and a slim volume slider (plus mouse-wheel volume scroll). Auto-hides completely when Spotify is closed and can be toggled in **View → Panels & Layout → Spotify Mini-Player (Bottom Bar)**.
- **Contraction detection & autocorrect (`checker.py`):** Expanded the contraction apostrophe map (including `oughtnt`, `hed`, `youdve`, `everyones`, and more), added context-aware `cant` → `can't` auto-correction (preserving noun uses like *"thieves cant"*), ensured spellcheck flags unambiguous missing-apostrophe contractions even if present in base dictionaries with the contraction fix suggested first, and widened the academic grammar check regex to catch all standard contractions (`'ve`, `'ll`, `'d`, `'re`, `'s`, `n't`).
- **Move files & folders up the project tree (`project_tree.py`):** Enabled dragging folders directly onto parent folders or empty tree space and added right-click **Move Up a Level** / **Move to Folder...** (and folder equivalents), migrating sidecar notes and all tracker metadata (statuses, word caps, due dates, synopses, order) cleanly.
- **Split-view close button fix (`main.py`):** Fixed the blank `"×"` button on the Split Reference pane (plus compact image zoom and Find-bar icon buttons) where global button padding clipped the glyph.
- **Readable active tabs in the right panel (`main.py`):** Added `_ExpandingActiveTabBar` on both top-level Notes tabs and Worldbuilding sub-tabs so the selected tab keeps its full readable width while inactive tabs compress gracefully when narrow, with full-label tooltips on every tab.
- **Companion window `+ Tabs` menu & format bar fix (`main.py`, `editor_helpers.py`):** Parented the `+ Tabs` popup menu to the button itself so it opens under the Companion Window instead of the main window, guarded format-bar hover reveal while popup menus are open, locked `format_bar_host` vertical size policy to `Fixed`, and refreshed layout geometry when collapsing/expanding the format bar.
- **Mode-gated Story Timeline (`main.py`, `editor_helpers.py`):** Restricted the Story Timeline button, menu action, layout submenu, and bottom/companion dock strictly to story/narrative modes (`book`, `campaign`, `screenplay`, `short_story`, `narrative`), hiding it cleanly in `wiki`, `uni`, `research`, `journal`, `poetry`, and `blog` modes.
- **Wiki Browse / Use Mode (`main.py`, `editor_helpers.py`):** Added a dedicated **Browse Wiki** / **Edit Page** toggle in Wiki Mode featuring a navigation bar (**← Back**, **→ Forward**, **Home**, breadcrumb path with page maturity stage, **Search Vault**, **Edit Page**), in-place `[[Wiki-Link]]` page navigation, and a clickable **Tags** & **Backlinks (N)** footer on every rendered wiki page.
- **Removed background widget boot autostart (`build_release.sh`):** Stopped `install_menu.sh` from copying `scriptorium-widget.desktop` into `~/.config/autostart/` and ensured stale widget autostart entries are removed on install/update (KDE Plasma continues to keep its native `scriptorium.plasmoid` widget pinned automatically).
- **Bug fixes from full audit (`main.py`, `formatting.py`, `project_tree.py`, `build_release.sh`):** Fixed missing `QUrl` and `QDesktopServices` imports in `main.py` (preventing `NameError` when opening the project folder or external links), pruned dangling top-level Qt symlinks in `build_release.sh`, wrapped long `<pre>` lines in Markdown previews/update changelogs, and added `spotify_bar` import checking to `--smoke-test`.
- **Markdown preview & Wiki Browse QoL (`formatting.py`, `main.py`, `project_tree.py`, `modes.py`):** Rendered task checkboxes (`- [ ]` / `- [x]`) as `☐` / `☑` in Reading / Browse Wiki mode, recorded Back/Forward history when clicking pages in the sidebar inside Browse Wiki mode, added `Alt+Left` / `Alt+Right` navigation shortcuts, added one-click creation for missing `[[Wiki-Links]]` clicked inside Browse Wiki mode, and updated the **F1** Help guide and Wiki Mode guide to cover all recent features and shortcuts.

## [1.1.0] — 2026-12-22

### Major Changes
- **Multi-layer nested folders & files (`main.py`):** Project sidebar now supports arbitrarily deep nested folder trees (especially useful for Wiki Mode and large projects) with recursive word-count rollups, recursive search/filtering, drag-and-drop moves into any nested subfolder, and right-click `New File Here...` / `New Subfolder...` actions.
- **Nested Worldbuilding `Folders` sub-tab (`main.py`):** Added a dedicated `Folders` tab inside the Worldbuilding drawer backed by `.notes/world/` for nested lore folders and Markdown files—excluded from book/assignment word counts, automatically included in `rclone` backups, and linkable via `[[Wiki-Links]]` (`Ctrl+Click` and `Ctrl+K`).
- **Styles & live formatting upgrades (`formatting.py`, `checker.py`, `main.py`):** Added Heading 3 (`### ` / `H3`), live editor rendering for `**bold**`, `*italic*`, `~~strikethrough~~`, and `` `inline code` `` (preserved under spellcheck underlines), configurable editor line spacing (`1.0`–`2.0`), Style Presets (*Novel Serif*, *Clean Sans*, *Academic 12pt*, *Typewriter Mono*) in **Aa Styles**, and toolbar buttons for Strikethrough (`S`), Numbered Lists (`1.`), and Scene Breaks (`―`).
- **Corkboard, Reading Mode, Document Outline & Global Search (`corkboard_view.py`, `formatting.py`, `studio_tools.py`, `tracker.py`, `main.py`):** Added a responsive **Corkboard** index-card synopsis view (auto-shown in narrative modes), toggleable **Reading / Preview Mode** (`Ctrl+Shift+V`) rendering tables, images, footnotes, and clickable `[[wiki-links]]`, a live **Outline** tab for `#`/`##`/`###` headings & footnotes, and **Search Across Project** (`Ctrl+Shift+H`) with line snippets across both project docs and `.notes/world/`.
- **Auto-check & in-app GitHub Releases updater (`updater.py`, `main.py`):** Added background update checks on launch (toggleable in **Help** and **Preferences**), manual **Help → Check for Updates...**, safe tar.gz extraction with path-traversal validation, and automatic swap-and-relaunch updating for frozen Linux bundles.
- **Multi-format document importer (`exporter.py`, `modes.py`, `main.py`):** Upgraded import beyond `.odt` to convert `.docx`, `.odt`, `.rtf`, `.html`/`.htm`, `.epub`, `.txt`, `.org`, `.rst`, `.tex`, and `.adoc` into clean Markdown with pipe tables, footnotes, strikethrough, and relative image extraction into `images/` — both via project folder scan and a new **Import External Files to .md...** file picker.
- **Drag-and-drop import, split-by-headings, PDF text extraction & `.zip` backup (`exporter.py`, `main.py`):** Drop external docs onto the sidebar to import into any folder or drop images onto the editor to copy into `images/` and insert `![alt](...)`; optionally split imported manuscripts on `#` / `##` headings into numbered chapters; added **Extract Text from PDF...** (`pypdf` / `pdftotext`), **Export Project Backup (.zip)...**, and **Open Project Folder in File Manager**.
- **Modularized `main.py` (`dialogs.py`, `project_tree.py`, `editor_helpers.py`):** Extracted dialogs/companion window, project & worldbuilding vault tree operations, and editor formatting/import/format-bar helpers into dedicated modules with full backward-compatible re-exports on `main.py`.
- **Multi-architecture Linux support (`updater.py`, `build_release.sh`, `.github/workflows/build-linux.yml`):** Added automatic `x86_64` / `aarch64` (ARM64) architecture detection in the release bundler and auto-updater, plus a dual-architecture GitHub Actions build matrix.

### Minor Changes
- Preserved folder expand/collapse state across project tree reloads.
- Added `/` subpath support when creating new files or folders, and auto-opening newly created files.
- Updated Export Studio's folder dropdown to list nested subfolders.
- Added a scrollable style list and line-spacing reset to **Aa Styles** (`TextStylesDialog`).
- Added **Write → Insert** helpers for Markdown Tables, local Image copying (`![alt](images/...)`), and sequential Footnotes (`[^1]`, plus `+ Footnote` in the Uni/Research APA bar).
- Added a **Preferences → Format Bar** tab to toggle individual toolbar controls (with **Show All** / **Minimal** presets) and a **Minimize Format Bar (Hover to Reveal)** mode with a `350ms` linger delay so quick mouse swipes don't pop it open (`▲`/`▼` pin button, hover strip, and **View → Panels & Layout**).
- Fixed unescaped `&` characters in Qt tabs, buttons, checkboxes, and form labels (such as `Autosave & Cloud`, `Writing & Panels`, `Notes & Worldbuilding`, `Locations & Lore`, `Save & Apply`, `Dice & Tables`, `Combat & Init`, and update buttons) so they display `&` instead of an underlined space (`_`).
- Replaced stray color emojis in UI labels/dropdowns/toasts with clean text tags (`[Map]`, `[World]`, `•`), made editor marker/wiki-link/spellcheck highlight colors theme-aware for high contrast on light themes, and tightened wordy Preferences checkboxes (moving details to tooltips).
- Fixed right-click spellcheck lag on longer misspelled words by replacing slow `edit_distance_2` lookups with cached, bucketed fuzzy matching (`checker.py`).
- Grouped modes into **Core** (*Novel*, *University*) and **Extra (Opt-In)** in the first-run setup wizard and Preferences (`modes.py`, `dialogs.py`).
- Guarded relative file/folder creation against `..` path traversal via `safe_subpath()` (`project_tree.py`, `main.py`).
- Added `--smoke-test` startup check inside `build_release.sh` for frozen bundles and expanded automated coverage for `widget.py`, `tracker.py --main`, dialogs, shortcut/sizing/mnemonic invariants, corrupt JSON recovery, mocked updater paths, spellcheck suggestion speed, and move/rename propagation (`tests/test_scriptorium.py`).
- Fixed custom dictionary cloud sync merging (`backup.py`) to deduplicate case-insensitively while keeping capitalized proper-noun forms.

## [1.0.0] — Initial Public Release

- First standalone Linux release (`ScriptoriumPublic-Linux-x86_64.tar.gz`) built on plain Markdown files with no system Python dependencies.
- Writing modes: Novel / Book, University / Academic, TTRPG Campaign, and Journal modes out of the box, plus optional modes selectable on first run or in Preferences.
- Editor & proofreading: Live spellcheck with capitalization and contraction apostrophe auto-fixes, custom dictionary plural/possessive support, prose/tense/passive-voice checker (`F7`), interactive spellcheck walkthrough (`Shift+F7`), whole-project Find & Replace (`Ctrl+Shift+F`), and `[[draft markers]]`.
- Organization, layout & export: Chapter/arc sidebar, word goals & sprints, story timeline, top workspace tabs, collapsible/dockable panels, second-screen Companion Window, `.pdf`/`.docx`/`.odt`/`.epub`/`.md` export with print preview & direct printing, optional `rclone` sync, universal AI review integration, and in-app bug reporter (**Help → Report a Bug / Log Issue...**).
