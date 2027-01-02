import os
import tempfile

from edition import IS_PUBLIC, load_personal_overlay

THEMES = {
    "Catppuccin Mocha (Dark)": {
        "bg_main": "#1e1e2e", "bg_panel": "#181825", "bg_bar": "#11111b",
        "border": "#313244", "btn": "#313244", "btn_hover": "#45475a",
        "text": "#cdd6f4", "muted": "#a6adc8", "accent": "#f9e2af",
        "stages": {
            "In progress": "#89b4fa",
            "First draft completed": "#f9e2af",
            "To be edited/revised": "#fab387",
            "Done": "#a6e3a1",
            "Researching": "#cba6f7",
            "Outlining": "#94e2d5",
            "Drafting": "#89b4fa",
            "Editing": "#fab387",
            "Submitted": "#a6e3a1",
            "Idea": "#cba6f7",
            "Prepping": "#89b4fa",
            "Ready to Run": "#f9e2af",
            "Played": "#a6e3a1",
            "Archived": "#a6adc8",
            "Reflection": "#89b4fa",
            "Gratitude": "#a6e3a1",
            "Milestone": "#f9e2af",
            "Pinned": "#fab387",
            "Outline": "#94e2d5",
            "First Pass": "#89b4fa",
            "Polish": "#f9e2af",
            "Locked": "#a6e3a1",
            "Revising": "#fab387",
            "Submitting": "#cba6f7",
            "Accepted": "#94e2d5",
            "Published": "#a6e3a1",
            "Lit Review": "#cba6f7",
            "Peer Review": "#fab387",
            "Final": "#a6e3a1",
            "Seed": "#cba6f7",
            "Draft": "#89b4fa",
            "Shaping": "#fab387",
            "Finished": "#a6e3a1",
            "Pitch": "#cba6f7",
            "Scheduled": "#f9e2af",
            "Stub": "#a6adc8",
            "Growing": "#89b4fa",
            "Evergreen": "#a6e3a1",
            "Blocked": "#f38ba8",
            "VO Ready": "#f9e2af",
            "Shipped": "#a6e3a1",
        },
    },
    "Classic Paper (Light)": {
        "bg_main": "#f3f4f6", "bg_panel": "#ffffff", "bg_bar": "#e5e7eb",
        "border": "#d1d5db", "btn": "#e5e7eb", "btn_hover": "#d1d5db",
        "text": "#374151", "muted": "#6b7280", "accent": "#b45309",
        "stages": {
            "In progress": "#1d4ed8",
            "First draft completed": "#b45309",
            "To be edited/revised": "#c2410c",
            "Done": "#15803d",
            "Researching": "#6d28d9",
            "Outlining": "#0f766e",
            "Drafting": "#1d4ed8",
            "Editing": "#c2410c",
            "Submitted": "#15803d",
            "Idea": "#6d28d9",
            "Prepping": "#1d4ed8",
            "Ready to Run": "#b45309",
            "Played": "#15803d",
            "Archived": "#6b7280",
            "Reflection": "#1d4ed8",
            "Gratitude": "#15803d",
            "Milestone": "#b45309",
            "Pinned": "#c2410c",
            "Outline": "#0f766e",
            "First Pass": "#1d4ed8",
            "Polish": "#b45309",
            "Locked": "#15803d",
            "Revising": "#c2410c",
            "Submitting": "#6d28d9",
            "Accepted": "#0f766e",
            "Published": "#15803d",
            "Lit Review": "#6d28d9",
            "Peer Review": "#c2410c",
            "Final": "#15803d",
            "Seed": "#6d28d9",
            "Draft": "#1d4ed8",
            "Shaping": "#c2410c",
            "Finished": "#15803d",
            "Pitch": "#6d28d9",
            "Scheduled": "#b45309",
            "Stub": "#6b7280",
            "Growing": "#1d4ed8",
            "Evergreen": "#15803d",
            "Blocked": "#b91c1c",
            "VO Ready": "#b45309",
            "Shipped": "#15803d",
        },
    },
    "Warm Sepia (Parchment)": {
        "bg_main": "#ede0c9", "bg_panel": "#f6eedc", "bg_bar": "#e2d1b3",
        "border": "#d3be9c", "btn": "#dfd0b4", "btn_hover": "#d1be9b",
        "text": "#524334", "muted": "#7d6955", "accent": "#8c4a27",
        "stages": {
            "In progress": "#2b5b84",
            "First draft completed": "#8c5811",
            "To be edited/revised": "#a63a1e",
            "Done": "#2d6a3e",
            "Researching": "#64417a",
            "Outlining": "#2c6b66",
            "Drafting": "#2b5b84",
            "Editing": "#a63a1e",
            "Submitted": "#2d6a3e",
            "Idea": "#64417a",
            "Prepping": "#2b5b84",
            "Ready to Run": "#8c5811",
            "Played": "#2d6a3e",
            "Archived": "#7d6955",
            "Reflection": "#2b5b84",
            "Gratitude": "#2d6a3e",
            "Milestone": "#8c5811",
            "Pinned": "#a63a1e",
            "Outline": "#2c6b66",
            "First Pass": "#2b5b84",
            "Polish": "#8c5811",
            "Locked": "#2d6a3e",
            "Revising": "#a63a1e",
            "Submitting": "#64417a",
            "Accepted": "#2c6b66",
            "Published": "#2d6a3e",
            "Lit Review": "#64417a",
            "Peer Review": "#a63a1e",
            "Final": "#2d6a3e",
            "Seed": "#64417a",
            "Draft": "#2b5b84",
            "Shaping": "#a63a1e",
            "Finished": "#2d6a3e",
            "Pitch": "#64417a",
            "Scheduled": "#8c5811",
            "Stub": "#7d6955",
            "Growing": "#2b5b84",
            "Evergreen": "#2d6a3e",
            "Blocked": "#9e2a2b",
            "VO Ready": "#8c5811",
            "Shipped": "#2d6a3e",
        },
    },
    "Nordic Slate (Cool Dark)": {
        "bg_main": "#2e3440", "bg_panel": "#242933", "bg_bar": "#1e222a",
        "border": "#3b4252", "btn": "#3b4252", "btn_hover": "#4c566a",
        "text": "#eceff4", "muted": "#d8dee9", "accent": "#ebcb8b",
        "stages": {
            "In progress": "#88c0d0",
            "First draft completed": "#ebcb8b",
            "To be edited/revised": "#d08770",
            "Done": "#a3be8c",
            "Researching": "#b48ead",
            "Outlining": "#8fbcbb",
            "Drafting": "#88c0d0",
            "Editing": "#d08770",
            "Submitted": "#a3be8c",
            "Idea": "#b48ead",
            "Prepping": "#88c0d0",
            "Ready to Run": "#ebcb8b",
            "Played": "#a3be8c",
            "Archived": "#d8dee9",
            "Reflection": "#88c0d0",
            "Gratitude": "#a3be8c",
            "Milestone": "#ebcb8b",
            "Pinned": "#d08770",
            "Outline": "#8fbcbb",
            "First Pass": "#88c0d0",
            "Polish": "#ebcb8b",
            "Locked": "#a3be8c",
            "Revising": "#d08770",
            "Submitting": "#b48ead",
            "Accepted": "#8fbcbb",
            "Published": "#a3be8c",
            "Lit Review": "#b48ead",
            "Peer Review": "#d08770",
            "Final": "#a3be8c",
            "Seed": "#b48ead",
            "Draft": "#88c0d0",
            "Shaping": "#d08770",
            "Finished": "#a3be8c",
            "Pitch": "#b48ead",
            "Scheduled": "#ebcb8b",
            "Stub": "#d8dee9",
            "Growing": "#88c0d0",
            "Evergreen": "#a3be8c",
            "Blocked": "#bf616a",
            "VO Ready": "#ebcb8b",
            "Shipped": "#a3be8c",
        },
    },
    "Solarized Light (Warm Cream)": {
        "bg_main": "#eee8d5", "bg_panel": "#fdf6e3", "bg_bar": "#e4ddc8",
        "border": "#d3cbb8", "btn": "#e4ddc8", "btn_hover": "#d5ceb8",
        "text": "#3c545b", "muted": "#6a8087", "accent": "#b58900",
        "stages": {
            "In progress": "#268bd2",
            "First draft completed": "#b58900",
            "To be edited/revised": "#cb4b16",
            "Done": "#859900",
            "Researching": "#6c71c4",
            "Outlining": "#2aa198",
            "Drafting": "#268bd2",
            "Editing": "#cb4b16",
            "Submitted": "#859900",
            "Idea": "#6c71c4",
            "Prepping": "#268bd2",
            "Ready to Run": "#b58900",
            "Played": "#859900",
            "Archived": "#6a8087",
            "Reflection": "#268bd2",
            "Gratitude": "#859900",
            "Milestone": "#b58900",
            "Pinned": "#cb4b16",
            "Outline": "#2aa198",
            "First Pass": "#268bd2",
            "Polish": "#b58900",
            "Locked": "#859900",
            "Revising": "#cb4b16",
            "Submitting": "#6c71c4",
            "Accepted": "#2aa198",
            "Published": "#859900",
            "Lit Review": "#6c71c4",
            "Peer Review": "#cb4b16",
            "Final": "#859900",
            "Seed": "#6c71c4",
            "Draft": "#268bd2",
            "Shaping": "#cb4b16",
            "Finished": "#859900",
            "Pitch": "#6c71c4",
            "Scheduled": "#b58900",
            "Stub": "#6a8087",
            "Growing": "#268bd2",
            "Evergreen": "#859900",
            "Blocked": "#dc322f",
            "VO Ready": "#b58900",
            "Shipped": "#859900",
        },
    },
}

if not IS_PUBLIC:
    _extra_themes = load_personal_overlay().get("themes") or {}
    if isinstance(_extra_themes, dict):
        for _tk, _tv in _extra_themes.items():
            if isinstance(_tk, str) and isinstance(_tv, dict):
                THEMES[_tk] = _tv

def _hex_luminance(hex_color):
    h = (hex_color or "").lstrip("#")
    if len(h) != 6:
        return 128.0
    try:
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except ValueError:
        return 128.0
    return 0.299 * r + 0.587 * g + 0.114 * b


def _theme_icon_path(kind, color_hex):
    uid = os.getuid() if hasattr(os, "getuid") else "u"
    icon_dir = os.path.join(tempfile.gettempdir(), f"quire_theme_icons_{uid}")
    os.makedirs(icon_dir, exist_ok=True)
    safe_hex = (color_hex or "#ffffff").lstrip("#").lower()
    if kind == "check":
        filename = f"check_{safe_hex}.svg"
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 14 14">'
            f'<path d="M2.5 7.4 L5.8 10.6 L11.5 3.6" fill="none" stroke="{color_hex}" '
            'stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>'
        )
    else:
        filename = f"down_arrow_{safe_hex}.svg"
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 12 12">'
            f'<path d="M2.2 4.0 L6.0 8.2 L9.8 4.0" fill="none" stroke="{color_hex}" '
            'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>'
        )
    path = os.path.join(icon_dir, filename)
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8") as f:
            f.write(svg)
    return path.replace("\\", "/")


def build_stylesheet(t):
    check_ink = "#11111b" if _hex_luminance(t["accent"]) > 140 else "#ffffff"
    check_url = _theme_icon_path("check", check_ink)
    arrow_url = _theme_icon_path("down_arrow", t["text"])
    return f"""
        QMainWindow, QWidget {{ background-color: {t["bg_main"]}; color: {t["text"]}; }}
        QTextEdit {{ background-color: {t["bg_panel"]}; color: {t["text"]}; border: 1px solid {t["border"]}; padding: 18px; border-radius: 6px; }}
        QTextEdit:focus {{ border: 1px solid {t["accent"]}; }}
        QTreeWidget {{ background-color: {t["bg_panel"]}; color: {t["text"]}; border: 1px solid {t["border"]}; border-radius: 6px; }}
        QTreeWidget::item {{ padding: 3px 2px; border-radius: 3px; }}
        QTreeWidget::item:hover {{ background-color: {t["bg_bar"]}; }}
        QTreeWidget::item:selected {{ background-color: {t["btn_hover"]}; color: {t["accent"]}; }}
        QTableWidget, QTableView {{ background-color: {t["bg_panel"]}; color: {t["text"]}; border: 1px solid {t["border"]}; border-radius: 6px; gridline-color: {t["border"]}; selection-background-color: {t["btn_hover"]}; selection-color: {t["text"]}; }}
        QTableCornerButton::section {{ background-color: {t["bg_bar"]}; border: 1px solid {t["border"]}; }}
        QHeaderView::section {{ background-color: {t["bg_bar"]}; color: {t["muted"]}; padding: 4px; border: 1px solid {t["border"]}; }}
        QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{ background-color: {t["bg_panel"]}; color: {t["text"]}; border: 1px solid {t["border"]}; border-radius: 4px; padding: 3px 6px; selection-background-color: {t["accent"]}; selection-color: {t["bg_main"]}; }}
        QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border: 1px solid {t["accent"]}; }}
        QComboBox {{ padding-right: 22px; }}
        QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: top right; border: none; width: 20px; }}
        QComboBox::down-arrow {{ image: url("{arrow_url}"); width: 10px; height: 10px; }}
        QComboBox QAbstractItemView {{ background-color: {t["bg_panel"]}; color: {t["text"]}; border: 1px solid {t["border"]}; selection-background-color: {t["btn_hover"]}; }}
        QTabWidget::pane {{ border: 1px solid {t["border"]}; border-radius: 4px; top: -1px; }}
        QTabBar::tab {{ background-color: {t["bg_bar"]}; color: {t["muted"]}; padding: 5px 10px; border: 1px solid transparent; border-bottom: 2px solid transparent; border-top-left-radius: 4px; border-top-right-radius: 4px; margin-right: 1px; }}
        QTabBar::tab:hover {{ color: {t["text"]}; background-color: {t["btn"]}; }}
        QTabBar::tab:selected {{ color: {t["accent"]}; background-color: {t["bg_panel"]}; border-bottom: 2px solid {t["accent"]}; font-weight: bold; }}
        QCheckBox::indicator {{ width: 14px; height: 14px; border: 1px solid {t["border"]}; border-radius: 3px; background-color: {t["bg_panel"]}; }}
        QCheckBox::indicator:checked {{ background-color: {t["accent"]}; border-color: {t["accent"]}; image: url("{check_url}"); }}
        QPushButton {{ background-color: {t["btn"]}; color: {t["text"]}; border: 1px solid transparent; padding: 6px 12px; border-radius: 4px; font-weight: bold; }}
        QPushButton:hover {{ background-color: {t["btn_hover"]}; }}
        QPushButton:checked {{ background-color: {t["btn_hover"]}; border: 1px solid {t["accent"]}; color: {t["accent"]}; }}
        QPushButton:disabled {{ color: {t["muted"]}; background-color: {t["bg_bar"]}; }}
        QProgressBar {{ background-color: {t["bg_bar"]}; border: 1px solid {t["border"]}; border-radius: 4px; }}
        QProgressBar::chunk {{ background-color: {t["accent"]}; border-radius: 3px; }}
        QToolTip {{ background-color: {t["bg_bar"]}; color: {t["text"]}; border: 1px solid {t["border"]}; padding: 4px 6px; }}
        QMenuBar {{ background-color: {t["bg_bar"]}; color: {t["text"]}; }}
        QMenuBar::item:selected {{ background-color: {t["btn"]}; }}
        QMenu {{ background-color: {t["bg_panel"]}; color: {t["text"]}; border: 1px solid {t["border"]}; }}
        QMenu::item:selected {{ background-color: {t["btn"]}; }}
        QSplitter::handle {{ background-color: {t["border"]}; width: 2px; height: 2px; }}
        QSplitter::handle:hover {{ background-color: {t["accent"]}; }}
        QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
        QScrollBar::handle:vertical {{ background: {t["border"]}; min-height: 28px; border-radius: 4px; }}
        QScrollBar::handle:vertical:hover {{ background: {t["muted"]}; }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical, QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; height: 0px; }}
        QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 2px; }}
        QScrollBar::handle:horizontal {{ background: {t["border"]}; min-width: 28px; border-radius: 4px; }}
        QScrollBar::handle:horizontal:hover {{ background: {t["muted"]}; }}
        QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal, QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{ background: none; width: 0px; }}
    """
