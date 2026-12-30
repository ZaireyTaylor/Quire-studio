# Quire Studio

Quire Studio *(formerly Scriptorium)* is an offline cross-platform writing app for **Linux, Windows, and macOS** built around plain Markdown files. Your work stays in normal folders on your disk—no accounts, no proprietary databases, and no cloud lock-in.

## What It Covers

Quire Studio adapts its sidebar, notes tabs, stages, and tools to 11 writing modes:

- **Novel / Book** — multi-level Arc and chapter folders, Story Timeline, Corkboard index cards, snapshots, and EPUB/PDF/DOCX export.
- **University / Coursework** — word-cap ±10% meter, due-date pacing, lecture-note exclusion, APA 7th citation/reference helpers, and a BibTeX source library.
- **Knowledge Base / Wiki** — nested topic folders, Browse Wiki mode (`Ctrl+Shift+V`) with Back/Forward history, in-place `[[Wiki-Links]]`, one-click missing page creation, `#tags`, and live backlinks.
- **TTRPG Campaign** — `[[GM: ...]]` / `[[SECRET: ...]]` blocks stripped from player handouts, dice roller, clocks, rollable tables, and combat tracker.
- **Daily Journal**, **Screenplay**, **Short Story**, **Research / Thesis**, **Poetry / Lyrics**, **Blog / Newsletter**, and **Comic / Game Narrative**.

## Key Features

- **Plain-text storage:** Standard UTF-8 `.md` files with arbitrary folder nesting, sidecar notes (`.notes/`), and timestamped snapshots (`.snapshots/`).
- **Focused editor:** Live inline formatting, auto-continuing bullets/checkboxes/numbered lists, typewriter scroll, paragraph dimming, Focus Mode, Reading/Preview Mode, Split Reference View, and multi-monitor Companion Window support.
- **Proofreading:** Built-in offline spellcheck with custom dictionary, optional minor auto-correct (apostrophes and capitalization), and prose/grammar checks (`F7`).
- **Goals & tracking:** Daily, weekly (with configurable writing days per week), and project word targets, active typing timer, writing sprints, and app-wide streaks with a 12-week heatmap.
- **Import & export:** Import `.docx`, `.odt`, `.rtf`, `.html`, `.epub`, `.txt`, and PDFs into Markdown; export to `.pdf`, `.docx`, `.odt`, `.epub`, `.md`, or a full `.zip` backup.
- **Self-contained cross-platform bundles:** Ships with Python, PySide6, Pandoc, and dictionaries bundled for Linux (`.tar.gz` / `.AppImage`), Windows (`.zip`), and macOS (`.app` `.zip`)—including immutable Linux distros like Bazzite/Fedora Atomic—with built-in GitHub release update checks.

## Installing on Linux

1. Download `QuireStudio-Linux-x86_64.tar.gz` from [Releases](https://github.com/ZaireyTaylor/Quire-studio/releases/latest).
2. Extract it anywhere you want to keep the app (for example `~/Apps/`):
   ```sh
   tar -xzf QuireStudio-Linux-x86_64.tar.gz
   cd QuireStudio
   ./install_menu.sh
   ```
3. Launch **Quire Studio** from your application menu (or `~/.local/bin/quire-studio`).

*(Upgrading from Scriptorium Public v1.1.0? Install Quire Studio 2.0.0 once manually—your settings and custom dictionary in `~/.config/scriptorium-public*.json` are copied over automatically on first launch. Your project folders do not need any changes.)*

## Installing on Windows

1. Download `QuireStudio-Windows-x86_64.zip` from [Releases](https://github.com/ZaireyTaylor/Quire-studio/releases/latest).
2. Extract the archive to a folder of your choice (for example `C:\Apps\QuireStudio`).
3. Run `QuireStudio.exe`. Because community builds are unsigned, Windows SmartScreen may show a warning on first launch—click **More info → Run anyway**.

## Installing on macOS

1. Download `QuireStudio-macOS-arm64.zip` (Apple Silicon) from [Releases](https://github.com/ZaireyTaylor/Quire-studio/releases/latest).
2. Unzip it and drag `QuireStudio.app` into your `Applications` folder.
3. Because community builds are unsigned, Gatekeeper may block the first launch—right-click `QuireStudio.app` and select **Open**, or run:
   ```sh
   xattr -cr /Applications/QuireStudio.app
   ```

## Running from Source

Requires Python 3.10+ with `venv`:

**Linux / macOS:**
```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
QUIRE_EDITION=public .venv/bin/python main.py
```

**Windows (PowerShell):**
```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:QUIRE_EDITION="public"; .venv\Scripts\python.exe main.py
```

## Reporting Bugs

Use **Help → Report a Bug...** inside Quire Studio to generate a sanitized diagnostics report, or open an issue directly on GitHub.

## License & Bundled Software

Quire Studio's source code is available under the [Quire Studio Non-Commercial License](LICENSE) — free to use, explore, and tinker with for non-commercial purposes, but not for resale. Your writing belongs 100% to you.

Standalone release bundles also include the following third-party components under their own licenses:
- **PySide6 / Qt 6** — LGPLv3 (dynamically linked inside the bundle)
- **Pandoc** (via `pypandoc_binary`) — GPLv2+ (invoked as a separate binary)
- **pyspellchecker** — MIT
- **en_NZ Hunspell dictionary** — MPL / GPL / LGPL
