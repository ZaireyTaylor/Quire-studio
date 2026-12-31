import copy
import re
from edition import default_mono_font, default_serif_font

_SERIF_FONT = default_serif_font()
_MONO_FONT = default_mono_font()

VALID_ALIGNS = ("left", "center", "right", "justify")

DEFAULT_TEXT_STYLES = {
    "title": {"family": "Georgia", "size": 22, "bold": True, "italic": False},
    "subtitle": {"family": "Georgia", "size": 15, "bold": False, "italic": True},
    "heading3": {"family": "Georgia", "size": 13, "bold": True, "italic": False},
    "body": {"family": "Georgia", "size": 13, "bold": False, "italic": False},
}

STYLE_PRESETS = {
    "Novel Serif": {
        "title": {"family": "Georgia", "size": 22, "bold": True, "italic": False},
        "subtitle": {"family": "Georgia", "size": 15, "bold": False, "italic": True},
        "heading3": {"family": "Georgia", "size": 13, "bold": True, "italic": False},
        "body": {"family": "Georgia", "size": 13, "bold": False, "italic": False},
        "line_spacing": 1.5,
    },
    "Clean Sans": {
        "title": {"family": "Sans", "size": 21, "bold": True, "italic": False},
        "subtitle": {"family": "Sans", "size": 15, "bold": True, "italic": False},
        "heading3": {"family": "Sans", "size": 12, "bold": True, "italic": False},
        "body": {"family": "Sans", "size": 11, "bold": False, "italic": False},
        "line_spacing": 1.35,
    },
    "Academic 12pt": {
        "title": {"family": _SERIF_FONT, "size": 16, "bold": True, "italic": False},
        "subtitle": {"family": _SERIF_FONT, "size": 14, "bold": True, "italic": False},
        "heading3": {"family": _SERIF_FONT, "size": 12, "bold": True, "italic": True},
        "body": {"family": _SERIF_FONT, "size": 12, "bold": False, "italic": False},
        "line_spacing": 2.0,
    },
    "Typewriter Mono": {
        "title": {"family": _MONO_FONT, "size": 18, "bold": True, "italic": False},
        "subtitle": {"family": _MONO_FONT, "size": 14, "bold": True, "italic": False},
        "heading3": {"family": _MONO_FONT, "size": 12, "bold": True, "italic": False},
        "body": {"family": _MONO_FONT, "size": 11, "bold": False, "italic": False},
        "line_spacing": 1.5,
    },
}

_TAG_RE = re.compile(
    r'^(?P<pre><(?P<tag>h1|h2|h3|p|div)\s+align="(?P<align>left|center|right|justify)">)(?P<inner>.*?)(?P<suf></(?P=tag)>)\s*$',
    re.IGNORECASE,
)
_HEADING_RE = re.compile(r'^(?P<pre>#{1,3}\s+)(?P<inner>.*)$')

def normalize_text_styles(saved=None, fallback_family="Georgia", fallback_size=13):
    styles = copy.deepcopy(DEFAULT_TEXT_STYLES)
    styles["body"]["family"] = fallback_family
    styles["body"]["size"] = int(fallback_size)
    if isinstance(saved, dict):
        for key in ("title", "subtitle", "heading3", "body"):
            src = saved.get(key)
            if isinstance(src, dict):
                if isinstance(src.get("family"), str) and src["family"].strip():
                    styles[key]["family"] = src["family"].strip()
                if isinstance(src.get("size"), (int, float)):
                    styles[key]["size"] = max(8, min(72, int(src["size"])))
                if isinstance(src.get("bold"), bool):
                    styles[key]["bold"] = src["bold"]
                if isinstance(src.get("italic"), bool):
                    styles[key]["italic"] = src["italic"]
    return styles

def parse_block(line):
    """Return (style, align, inner_text, prefix_len, suffix_len) for a single Markdown line."""
    m = _TAG_RE.match(line)
    if m:
        tag = m.group("tag").lower()
        align = m.group("align").lower()
        inner = m.group("inner")
        pre_len = len(m.group("pre"))
        suf_len = len(line) - m.end("inner")
        if tag == "h1":
            return ("title", align, inner, pre_len, suf_len)
        if tag == "h2":
            return ("subtitle", align, inner, pre_len, suf_len)
        if tag == "h3":
            return ("heading3", align, inner, pre_len, suf_len)
        if tag == "div":
            hm = _HEADING_RE.match(inner)
            if hm:
                pre_h = hm.group("pre")
                style = "heading3" if pre_h.startswith("### ") else ("subtitle" if pre_h.startswith("## ") else "title")
                return (style, align, hm.group("inner"), pre_len + len(pre_h), suf_len)
        return ("body", align, inner, pre_len, suf_len)

    hm = _HEADING_RE.match(line)
    if hm:
        pre = hm.group("pre")
        style = "heading3" if pre.startswith("### ") else ("subtitle" if pre.startswith("## ") else "title")
        return (style, "left", hm.group("inner"), len(pre), 0)

    return ("body", "left", line, 0, 0)

def format_block(style, align, inner_text):
    """Format inner text into portable Markdown / HTML alignment syntax."""
    if style not in ("title", "subtitle", "heading3", "body"):
        style = "body"
    if align not in VALID_ALIGNS:
        align = "left"
    if align == "left":
        if style == "title":
            return f"# {inner_text}"
        if style == "subtitle":
            return f"## {inner_text}"
        if style == "heading3":
            return f"### {inner_text}"
        return inner_text
    tag = "h1" if style == "title" else "h2" if style == "subtitle" else "h3" if style == "heading3" else "p"
    return f'<{tag} align="{align}">{inner_text}</{tag}>'

_STRIP_TAG_RE = re.compile(
    r'</?(?:h1|h2|h3|p|div)(?:\s+align="(?:left|center|right|justify)")?>',
    re.IGNORECASE,
)

def strip_alignment_tags(text):
    """Remove HTML alignment wrapper tags so word counts stay accurate."""
    return _STRIP_TAG_RE.sub(" ", text)

INLINE_MARKER_RE = re.compile(r"\[\[([^\[\]\n]+)\]\]")
GM_BLOCK_RE = re.compile(r"\[\[(?:GM|SECRET)\s*:.*?\]\]", re.DOTALL | re.IGNORECASE)

def strip_gm_blocks(text):
    """Remove [[GM: ...]] and [[SECRET: ...]] blocks for player-facing handouts."""
    out_lines = []
    cleaned_full = GM_BLOCK_RE.sub("", text)
    for line in cleaned_full.splitlines():
        if re.match(r"^\s*$", line) and out_lines and not out_lines[-1].strip():
            continue
        out_lines.append(line)
    return "\n".join(out_lines)

def extract_inline_markers(text):
    """Return list of (line_no, col, full_match, inner_text) for [[...]] draft markers."""
    markers = []
    for line_no, line in enumerate(text.splitlines(), 1):
        for m in INLINE_MARKER_RE.finditer(line):
            markers.append((line_no, m.start() + 1, m.group(0), m.group(1).strip()))
    return markers

def strip_inline_markers(text):
    """Remove [[TAG: ...]] draft/GM markers, converting plain [[Wiki-Link]] into 'Wiki-Link' text."""
    def _repl(m):
        inner = m.group(1).strip()
        return "" if ":" in inner else inner

    out_lines = []
    for line in text.splitlines():
        if INLINE_MARKER_RE.search(line):
            cleaned = INLINE_MARKER_RE.sub(_repl, line)
            if not cleaned.strip():
                continue
            cleaned = re.sub(r"[ \t]{2,}", " ", cleaned).strip()
            out_lines.append(cleaned)
        else:
            out_lines.append(line)
    return "\n".join(out_lines)

_REF_HEADING_RE = re.compile(
    r"^\s*(?:#{1,3}\s+References\s*$|<h[12][^>]*>\s*References\s*</h[12]>\s*$)",
    re.IGNORECASE | re.MULTILINE,
)
_FRONTMATTER_RE = re.compile(r"^---\s*\n.*?\n---\s*(?:\n|$)", re.DOTALL)
_MASSEY_COVER_RE = re.compile(r"^\s*#\s+MASSEY UNIVERSITY\b.*?(?:\\pagebreak|^---)\s*(?:\n|$)", re.DOTALL | re.IGNORECASE | re.MULTILINE)
_GENERIC_COVER_RE = re.compile(r"^\s*#\s+[^\n]+\n(?=(?:(?!\\pagebreak|^---).)*\*\*(?:Assignment|Student(?: Name| ID)?|Paper|Course):\*\*).*?(?:\\pagebreak|^---)\s*(?:\n|$)", re.DOTALL | re.IGNORECASE | re.MULTILINE)

def strip_non_assessable_sections(text, exclude_references=True, exclude_cover=False):
    """Strip optional leading cover/frontmatter and trailing ## References section for word counts."""
    out = text
    if exclude_cover:
        fm = _FRONTMATTER_RE.match(out)
        if fm:
            out = out[fm.end():]
        else:
            mc = _MASSEY_COVER_RE.match(out) or _GENERIC_COVER_RE.match(out)
            if mc:
                out = out[mc.end():]
    if exclude_references:
        rm = _REF_HEADING_RE.search(out)
        if rm:
            out = out[:rm.start()]
    return out

def _author_surname(raw):
    s = raw.strip()
    if not s:
        return ""
    if "," in s:
        return s.split(",", 1)[0].strip()
    return s.split()[-1]

def format_apa7_intext(authors_str, year, page=""):
    """Format a compact APA 7th in-text citation stub."""
    raw = authors_str.strip()
    if ";" in raw:
        parts = [p.strip() for p in raw.split(";") if p.strip()]
    elif "&" in raw:
        parts = [p.strip() for p in raw.split("&") if p.strip()]
    elif " and " in raw:
        parts = [p.strip() for p in re.split(r"\s+and\s+", raw) if p.strip()]
    else:
        parts = [raw] if raw else []
    surnames = [s for s in (_author_surname(p) for p in parts) if s]
    if not surnames:
        author_part = "Unknown"
    elif len(surnames) == 1:
        author_part = surnames[0]
    elif len(surnames) == 2:
        author_part = f"{surnames[0]} & {surnames[1]}"
    else:
        author_part = f"{surnames[0]} et al."
    yr = year.strip() or "n.d."
    pg = page.strip()
    if pg:
        return f"({author_part}, {yr}, p. {pg})"
    return f"({author_part}, {yr})"

def format_apa7_reference(source_type, author, year, title, container="", volume="", issue="", pages="", doi_or_url=""):
    """Format a lightweight APA 7th reference list entry."""
    au = author.strip()
    yr = year.strip() or "n.d."
    ti = title.strip().rstrip(".")
    co = container.strip().rstrip(".")
    vol = volume.strip()
    iss = issue.strip()
    pg = pages.strip().rstrip(".")
    link = doi_or_url.strip()

    head = f"{au} ({yr}). " if au else f"({yr}). "
    if source_type == "Journal Article":
        body = f"{ti}. " if ti else ""
        if co:
            journal_part = f"*{co}*"
            if vol:
                journal_part += f", *{vol}*"
                if iss:
                    journal_part += f"({iss})"
            if pg:
                journal_part += f", {pg}"
            body += journal_part + "."
    elif source_type == "Edited Book Chapter":
        body = f"{ti}. " if ti else ""
        if co:
            ch_part = f"In *{co}*"
            if pg:
                ch_part += f" (pp. {pg})"
            body += ch_part + "."
    elif source_type == "Book":
        body = f"*{ti}*. " if ti else ""
        if co:
            body += f"{co}."
    else:  # Website / Report
        body = f"*{ti}*. " if ti else ""
        if co:
            body += f"{co}."

    out = (head + body).strip()
    if link:
        if re.match(r"^10\.\d{4,}/", link):
            link = f"https://doi.org/{link}"
        out = f"{out} {link}"
    return out


CITATION_STYLES = ("APA 7th", "MLA 9th", "Chicago (Author-Date)", "IEEE")


def _split_authors_list(authors_str):
    raw = (authors_str or "").strip()
    if ";" in raw:
        return [p.strip() for p in raw.split(";") if p.strip()]
    if "&" in raw:
        return [p.strip() for p in raw.split("&") if p.strip()]
    if " and " in raw:
        return [p.strip() for p in re.split(r"\s+and\s+", raw) if p.strip()]
    return [raw] if raw else []


def format_intext_citation(style, authors_str, year, page="", ref_num=1):
    """Format an in-text citation in APA 7th, MLA 9th, Chicago (Author-Date), or IEEE."""
    st = (style or "APA 7th").strip()
    if st == "APA 7th":
        return format_apa7_intext(authors_str, year, page)
    pg = (page or "").strip()
    if st == "IEEE":
        try:
            num = max(1, int(ref_num))
        except Exception:
            num = 1
        return f"[{num}, p. {pg}]" if pg else f"[{num}]"
    surnames = [s for s in (_author_surname(p) for p in _split_authors_list(authors_str)) if s]
    if not surnames:
        author_part = "Unknown"
    elif len(surnames) == 1:
        author_part = surnames[0]
    elif len(surnames) == 2:
        author_part = f"{surnames[0]} and {surnames[1]}"
    else:
        author_part = f"{surnames[0]} et al."
    if st == "MLA 9th":
        return f"({author_part} {pg})" if pg else f"({author_part})"
    # Chicago (Author-Date)
    yr = (year or "").strip() or "n.d."
    return f"({author_part} {yr}, {pg})" if pg else f"({author_part} {yr})"


def format_reference_entry(
    style, source_type, author, year, title, container="", volume="", issue="",
    pages="", doi_or_url="", ref_num=1,
):
    """Format a reference list entry in APA 7th, MLA 9th, Chicago (Author-Date), or IEEE."""
    st = (style or "APA 7th").strip()
    if st == "APA 7th":
        return format_apa7_reference(source_type, author, year, title, container, volume, issue, pages, doi_or_url)
    au = (author or "").strip().rstrip(".")
    yr = (year or "").strip() or "n.d."
    ti = (title or "").strip().rstrip(".")
    co = (container or "").strip().rstrip(".")
    vol = (volume or "").strip()
    iss = (issue or "").strip()
    pg = (pages or "").strip().rstrip(".")
    link = (doi_or_url or "").strip()
    if link and re.match(r"^10\.\d{4,}/", link):
        link = f"https://doi.org/{link}"

    if st == "MLA 9th":
        parts = []
        if au:
            parts.append(f"{au}.")
        if ti:
            parts.append(f"*{ti}*." if source_type == "Book" else f'"{ti}."')
        if co:
            c_bits = [f"*{co}*"]
            if vol:
                c_bits.append(f"vol. {vol}")
            if iss:
                c_bits.append(f"no. {iss}")
            c_bits.append(yr)
            if pg:
                c_bits.append(f"pp. {pg}")
            parts.append(", ".join(c_bits) + ".")
        else:
            parts.append(f"{yr}.")
        if link:
            parts.append(f"{link}.")
        return " ".join(parts).strip()

    if st == "Chicago (Author-Date)":
        parts = []
        if au:
            parts.append(f"{au}.")
        parts.append(f"{yr}.")
        if ti:
            parts.append(f"*{ti}*." if source_type == "Book" else f'"{ti}."')
        if co:
            seg = f"*{co}*"
            if source_type == "Journal Article":
                if vol:
                    seg += f" {vol}"
                if iss:
                    seg += f" ({iss})"
                if pg:
                    seg += f": {pg}"
            elif pg:
                seg += f", {pg}"
            parts.append(seg + ".")
        if link:
            parts.append(f"{link}.")
        return " ".join(parts).strip()

    # IEEE
    try:
        num = max(1, int(ref_num))
    except Exception:
        num = 1
    chunks = [f"[{num}]"]
    if au:
        chunks.append(f"{au},")
    if ti:
        chunks.append(f"*{ti}*," if source_type == "Book" else f'"{ti},"')
    if co:
        c_bits = [f"*{co}*"]
        if vol:
            c_bits.append(f"vol. {vol}")
        if iss:
            c_bits.append(f"no. {iss}")
        if pg:
            c_bits.append(f"pp. {pg}")
        c_bits.append(yr)
        chunks.append(", ".join(c_bits) + ".")
    else:
        chunks.append(f"{yr}.")
    if link:
        chunks.append(link)
    return " ".join(chunks).strip()


def render_markdown_preview_html(
    text, root_folder="", theme=None, font_family="Georgia, serif", font_size="13pt",
    padding="12px 18px", existing_pages=None, include_toc=False, enable_dice_links=False,
):
    """Render Markdown to clean themed HTML for Reading / Preview Mode (QTextBrowser)."""
    import html as _html
    import os as _os
    from urllib.parse import quote as _quote

    t = theme or {}
    bg = t.get("bg_editor", "#1e1e2e")
    fg = t.get("text", "#cdd6f4")
    muted = t.get("muted", "#6c7086")
    accent = t.get("accent", "#89b4fa")
    border = t.get("border", "#45475a")
    quote_bg = t.get("btn_hover", "rgba(137,180,250,0.08)")

    def _resolve_img(raw_path):
        p = raw_path.strip()
        if p.startswith(("http://", "https://", "file://", "data:")):
            return p
        if not _os.path.isabs(p) and root_folder:
            cand = _os.path.normpath(_os.path.join(root_folder, p))
            if _os.path.isfile(cand):
                return "file://" + _quote(cand)
        if _os.path.isfile(p):
            return "file://" + _quote(p)
        return p

    def _inline(raw):
        # Preserve code spans first
        code_tokens = []
        def _stash_code(m):
            code_tokens.append(f"<code style='background:{quote_bg}; padding:1px 4px; border-radius:3px;'>{_html.escape(m.group(1))}</code>")
            return f"\x00CODE{len(code_tokens) - 1}\x00"
        s = re.sub(r"`([^`]+)`", _stash_code, raw)
        # Images before links
        img_tokens = []
        def _stash_img(m):
            alt = _html.escape(m.group(1))
            src = _html.escape(_resolve_img(m.group(2)), quote=True)
            img_tokens.append(f"<img src='{src}' alt='{alt}' style='max-width:100%; border-radius:4px;' />")
            return f"\x00IMG{len(img_tokens) - 1}\x00"
        s = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", _stash_img, s)
        # Escape remaining HTML
        s = _html.escape(s)
        # Markdown links [text](url)
        s = re.sub(
            r"\[([^\]]+)\]\((https?://[^)\s]+)\)",
            lambda m: f"<a href='{m.group(2)}' style='color:{accent};'>{m.group(1)}</a>",
            s,
        )
        # [[Wiki-Link]] vs [[TAG: ...]]
        def _wiki(m):
            inner = m.group(1).strip()
            if ":" in inner:
                return f"<span style='color:{muted}; font-size:90%;'>[{inner}]</span>"
            href = "wikilink:" + _quote(inner)
            if existing_pages is not None:
                norm_key = inner.replace("\\", "/").lower()
                stem_key = norm_key.removesuffix(".md")
                base_key = stem_key.rsplit("/", 1)[-1]
                if norm_key not in existing_pages and stem_key not in existing_pages and base_key not in existing_pages:
                    return (
                        f"<a href='{href}' style='color:{muted}; text-decoration:underline;' "
                        f"title='Click to create page'>{inner}<sup>+</sup></a>"
                    )
            return f"<a href='{href}' style='color:{accent}; text-decoration:underline;'>{inner}</a>"
        s = re.sub(r"\[\[([^\[\]\n]+)\]\]", _wiki, s)
        # Footnote references [^1]
        s = re.sub(
            r"\[\^([^\]]+)\]",
            lambda m: f"<sup><a href='#fn-{m.group(1)}' style='color:{accent};'>[{m.group(1)}]</a></sup>",
            s,
        )
        # Bold, italic, strikethrough
        s = re.sub(r"\*\*([^*\n]+)\*\*", r"<b>\1</b>", s)
        s = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<i>\1</i>", s)
        s = re.sub(r"~~([^~\n]+)~~", r"<s>\1</s>", s)
        if enable_dice_links:
            _dice_re = re.compile(
                r"(?<![A-Za-z0-9_/])(\d{1,2}d(?:\d{1,3}|[fF])!?(?:(?:kh|kl)\d+)?(?:[+-]\d{1,3})?)(?![A-Za-z0-9_])"
            )
            parts = re.split(r"(<[^>]+>)", s)
            for idx_p in range(0, len(parts), 2):
                parts[idx_p] = _dice_re.sub(
                    lambda m: (
                        f"<a href='dice:{_quote(m.group(1))}' "
                        f"style='color:{accent}; text-decoration:underline; font-weight:bold;' "
                        f"title='Click to roll {m.group(1)}'>{m.group(1)}</a>"
                    ),
                    parts[idx_p],
                )
            s = "".join(parts)
        for i, tok in enumerate(img_tokens):
            s = s.replace(f"\x00IMG{i}\x00", tok)
        for i, tok in enumerate(code_tokens):
            s = s.replace(f"\x00CODE{i}\x00", tok)
        return s

    lines = (text or "").splitlines()
    out = []
    footnotes = []
    headings = []  # list of (level, anchor_name, plain_title)
    first_h1_out_idx = None
    i = 0
    in_code = False
    code_lang = ""
    code_buf = []
    list_type = None  # "ul" or "ol"

    _callout_colors = {
        "NOTE": accent,
        "TIP": "#a6e3a1",
        "IMPORTANT": "#cba6f7",
        "WARNING": "#f9e2af",
        "CAUTION": "#f38ba8",
    }

    def _emit_code_block(lang, lines_buf):
        raw_code = "\n".join(lines_buf)
        if lang in ("mermaid", "flowchart", "graph"):
            from flowchart_svg import render_mermaid_flowchart_html
            chart_html = render_mermaid_flowchart_html(raw_code, theme=t)
            if chart_html:
                return chart_html
        return (
            f"<pre style='background:{quote_bg}; padding:8px 10px; border-radius:4px; "
            f"white-space:pre-wrap; word-wrap:break-word;'>{_html.escape(raw_code)}</pre>"
        )

    def _close_list():
        nonlocal list_type
        if list_type:
            out.append(f"</{list_type}>")
            list_type = None

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith("```"):
            _close_list()
            if in_code:
                out.append(_emit_code_block(code_lang, code_buf))
                code_buf = []
                code_lang = ""
                in_code = False
            else:
                info = stripped[3:].strip()
                code_lang = info.split()[0].lower() if info else ""
                in_code = True
            i += 1
            continue
        if in_code:
            code_buf.append(line)
            i += 1
            continue

        # Footnote definitions [^1]: ...
        fn_m = re.match(r"^\[\^([^\]]+)\]:\s*(.*)$", stripped)
        if fn_m:
            _close_list()
            footnotes.append((fn_m.group(1), fn_m.group(2)))
            i += 1
            continue

        # Horizontal rules / scene breaks
        if stripped in ("---", "***", "* * *", "— — —"):
            _close_list()
            out.append(f"<hr style='border:0; border-top:1px solid {border}; margin:14px 0;' />")
            i += 1
            continue

        # Markdown table
        if "|" in stripped and i + 1 < len(lines) and re.match(r"^\|?[\s:|\-]+\|[\s:|\-]*$", lines[i + 1].strip()):
            _close_list()
            def _split_row(r_str):
                rs = r_str.strip().strip("|")
                return [c.strip() for c in rs.split("|")]
            hdr_cells = _split_row(line)
            out.append(f"<table style='border-collapse:collapse; width:100%; margin:10px 0;'><tr>")
            for hc in hdr_cells:
                out.append(f"<th style='border:1px solid {border}; padding:6px 8px; text-align:left; background:{quote_bg};'>{_inline(hc)}</th>")
            out.append("</tr>")
            i += 2
            while i < len(lines) and "|" in lines[i]:
                cells = _split_row(lines[i])
                out.append("<tr>")
                for cc in cells:
                    out.append(f"<td style='border:1px solid {border}; padding:6px 8px;'>{_inline(cc)}</td>")
                out.append("</tr>")
                i += 1
            out.append("</table>")
            continue

        # Headings & aligned blocks via parse_block
        style, align, inner, _pre, _suf = parse_block(line)
        align_css = f"text-align:{align};" if align in ("center", "right", "justify") else ""
        if style in ("title", "subtitle", "heading3"):
            _close_list()
            lvl = 1 if style == "title" else (2 if style == "subtitle" else 3)
            anchor = f"hd-{len(headings)}"
            plain_hd = strip_inline_markers(inner).strip() or "(Untitled)"
            headings.append((lvl, anchor, plain_hd))
            if lvl == 1:
                out.append(f"<a name='{anchor}'></a><h1 style='{align_css} margin:14px 0 8px 0;'>{_inline(inner)}</h1>")
                if first_h1_out_idx is None:
                    first_h1_out_idx = len(out)
            elif lvl == 2:
                out.append(f"<a name='{anchor}'></a><h2 style='{align_css} margin:12px 0 6px 0;'>{_inline(inner)}</h2>")
            else:
                out.append(f"<a name='{anchor}'></a><h3 style='{align_css} margin:10px 0 4px 0;'>{_inline(inner)}</h3>")
            i += 1
            continue

        # Callout box / admonition (> [!NOTE] ...)
        co_m = re.match(r"^>\s*\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*(.*)$", stripped, re.IGNORECASE)
        if co_m:
            _close_list()
            kind = co_m.group(1).upper()
            title_txt = co_m.group(2).strip() or kind.title()
            c_col = _callout_colors.get(kind, accent)
            body_lines = []
            i += 1
            while i < len(lines) and lines[i].strip().startswith(">"):
                b_raw = lines[i].strip()[1:].lstrip()
                body_lines.append(_inline(b_raw) if b_raw else "<br/>")
                i += 1
            body_html = "<br/>".join(body_lines) if body_lines else ""
            out.append(
                f"<table width='100%' cellspacing='0' cellpadding='0' style='margin:10px 0; border-collapse:collapse;'>"
                f"<tr>"
                f"<td width='4' style='background:{c_col};'></td>"
                f"<td style='background:{quote_bg}; padding:8px 12px;'>"
                f"<p style='margin:0 0 2px 0; color:{c_col}; font-weight:bold; font-size:92%;'>{_html.escape(title_txt)}</p>"
                + (f"<p style='margin:0; color:{fg}; line-height:1.5;'>{body_html}</p>" if body_html else "")
                + f"</td></tr></table>"
            )
            continue

        # Blockquote
        if stripped.startswith("> "):
            _close_list()
            out.append(f"<blockquote style='border-left:3px solid {accent}; margin:8px 0; padding:4px 12px; color:{fg}; background:{quote_bg};'>{_inline(stripped[2:])}</blockquote>")
            i += 1
            continue

        # Bullet / numbered list
        ul_m = re.match(r"^[-*+]\s+(.*)$", stripped)
        ol_m = re.match(r"^\d+[.)]\s+(.*)$", stripped)
        if ul_m:
            if list_type != "ul":
                _close_list()
                out.append("<ul>")
                list_type = "ul"
            item_txt = ul_m.group(1)
            chk_m = re.match(r"^\[( |x|X)\]\s+(.*)$", item_txt)
            if chk_m:
                if chk_m.group(1).lower() == "x":
                    out.append(
                        f"<li style='list-style-type:none;'>"
                        f"<a href='togglechk:{i}' style='text-decoration:none; color:{accent};'>&#9745;</a> "
                        f"<span style='color:{muted}; text-decoration:line-through;'>{_inline(chk_m.group(2))}</span></li>"
                    )
                else:
                    out.append(
                        f"<li style='list-style-type:none;'>"
                        f"<a href='togglechk:{i}' style='text-decoration:none; color:{muted};'>&#9744;</a> "
                        f"{_inline(chk_m.group(2))}</li>"
                    )
            else:
                out.append(f"<li>{_inline(item_txt)}</li>")
            i += 1
            continue
        if ol_m:
            if list_type != "ol":
                _close_list()
                out.append("<ol>")
                list_type = "ol"
            out.append(f"<li>{_inline(ol_m.group(1))}</li>")
            i += 1
            continue

        _close_list()
        if not stripped:
            out.append("<div style='height:8px;'></div>")
        else:
            out.append(f"<p style='{align_css} margin:0 0 10px 0; line-height:1.55;'>{_inline(inner)}</p>")
        i += 1

    if in_code and code_buf:
        out.append(_emit_code_block(code_lang, code_buf))
    _close_list()

    if include_toc and len(headings) >= 3:
        toc_items = []
        for lvl, anchor, plain_hd in headings:
            pad_left = 0 if lvl == 1 else (14 if lvl == 2 else 28)
            toc_items.append(
                f"<p style='margin:2px 0; padding-left:{pad_left}px;'>"
                f"<a href='#{anchor}' style='color:{accent}; text-decoration:none;'>{_html.escape(plain_hd)}</a>"
                f"</p>"
            )
        toc_html = (
            f"<table width='100%' cellspacing='0' cellpadding='0' style='margin:10px 0 14px 0; border-collapse:collapse;'>"
            f"<tr>"
            f"<td style='background:{quote_bg}; border:1px solid {border}; padding:8px 12px; font-size:90%;'>"
            f"<p style='margin:0 0 4px 0; color:{muted}; font-weight:bold;'>On This Page</p>"
            + "".join(toc_items)
            + f"</td></tr></table>"
        )
        ins_idx = first_h1_out_idx if first_h1_out_idx is not None else 0
        out.insert(ins_idx, toc_html)

    if footnotes:
        out.append(f"<hr style='border:0; border-top:1px solid {border}; margin:18px 0 8px 0;' />")
        out.append(f"<ol style='color:{muted}; font-size:90%;'>")
        for fid, ftxt in footnotes:
            out.append(f"<li id='fn-{_html.escape(fid)}'><b>[{_html.escape(fid)}]</b> {_inline(ftxt)}</li>")
        out.append("</ol>")

    return (
        f"<html><body style='background:{bg}; color:{fg}; font-family:{font_family}; "
        f"font-size:{font_size}; padding:{padding};'>{''.join(out)}</body></html>"
    )
