import io
import json
import os
import re
import subprocess
import shutil
import tempfile
import zipfile
from PySide6.QtCore import QMarginsF, QSizeF, Qt
from PySide6.QtGui import (
    QColor, QFont, QPageLayout, QPageSize, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument,
    QTextDocumentFragment, QTextFormat
)
from PySide6.QtPrintSupport import QPrintDialog, QPrintPreviewDialog, QPrinter
from edition import PROFILE, atomic_write_text, default_serif_font, read_text_file, subprocess_kwargs
from formatting import DEFAULT_TEXT_STYLES, parse_block, strip_gm_blocks, strip_inline_markers
from inline_images import IMAGE_MD_RE, resolve_markdown_image_path
from tracker import count_words

DEFAULT_EXPORT_PRESETS = {
    PROFILE["academic_preset_pdf"]: {
        "scope": "chapter", "fmt": ".pdf", "page_size": "A4 (Standard)",
        "academic": True, "headings": True, "breaks": True,
    },
    PROFILE["academic_preset_docx"]: {
        "scope": "chapter", "fmt": ".docx", "page_size": "A4 (Standard)",
        "academic": True, "headings": True, "breaks": True,
    },
    "Beta Reader PDF (A5)": {
        "scope": "book", "fmt": ".pdf", "page_size": "A5 (Paperback)",
        "academic": False, "headings": True, "breaks": True,
    },
    "Novel Manuscript (EPUB)": {
        "scope": "book", "fmt": ".epub", "page_size": "A5 (Paperback)",
        "academic": False, "headings": True, "breaks": True,
    },
    "Novel Manuscript (DOCX)": {
        "scope": "book", "fmt": ".docx", "page_size": "A5 (Paperback)",
        "academic": False, "headings": True, "breaks": True,
    },
    "Standard Manuscript (Word .docx)": {
        "scope": "book", "fmt": ".docx", "page_size": "A4 (Standard)",
        "academic": False, "manuscript": True, "headings": True, "breaks": True,
    },
    "Combined Markdown (.md)": {
        "scope": "book", "fmt": ".md", "page_size": "A5 (Paperback)",
        "academic": False, "headings": True, "breaks": False,
    },
}

def _pandoc_bin():
    try:
        import pypandoc
        return pypandoc.get_pandoc_path()
    except Exception:
        return shutil.which("pandoc") or "pandoc"

PB = chr(92) + "pagebreak"

PAGE_SIZES = {
    "A5 (Paperback)": QPageSize(QPageSize.A5),
    "A4 (Standard)": QPageSize(QPageSize.A4),
    "US Trade (6x9 in)": QPageSize(QSizeF(152.4, 228.6), QPageSize.Millimeter),
}

def _build_manuscript_reference(pandoc_bin, out_path, header_text=""):
    """Create a Standard Manuscript Format .docx reference template for Pandoc.

    US Letter, 1-inch margins, 12pt Times New Roman black, double-spaced, left-aligned,
    0.5-inch first-line indent, centered chapter headings, and a right-aligned running
    header with page number starting on page 2.
    """
    from xml.sax.saxutils import escape as xml_escape

    res = subprocess.run([pandoc_bin, "--print-default-data-file", "reference.docx"], capture_output=True, **subprocess_kwargs())
    if res.returncode != 0 or not res.stdout:
        return False

    hdr_xml_body = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:hdr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:p><w:pPr><w:jc w:val="right"/><w:spacing w:before="0" w:after="0"/></w:pPr>'
    )
    safe_hdr = xml_escape((header_text or "").strip())
    if safe_hdr:
        hdr_xml_body += (
            '<w:r><w:rPr>'
            '<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman"/>'
            '<w:color w:val="000000"/><w:sz w:val="24"/><w:szCs w:val="24"/>'
            f'</w:rPr><w:t xml:space="preserve">{safe_hdr} / </w:t></w:r>'
        )
    hdr_xml_body += (
        '<w:fldSimple w:instr="PAGE"><w:r><w:rPr>'
        '<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman"/>'
        '<w:color w:val="000000"/><w:sz w:val="24"/><w:szCs w:val="24"/>'
        '</w:rPr><w:t>1</w:t></w:r></w:fldSimple>'
        '</w:p></w:hdr>'
    )

    tnr_rpr = (
        '<w:rPr>'
        '<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman"/>'
        '<w:color w:val="000000"/>'
        '<w:sz w:val="24"/><w:szCs w:val="24"/>'
        '</w:rPr>'
    )

    def _replace_style_block(styles_xml, style_id, new_ppr, new_rpr=None):
        pat = re.compile(
            rf'(<w:style\b[^>]*w:styleId="{re.escape(style_id)}"[^>]*>)(.*?)(</w:style>)',
            re.DOTALL,
        )
        m = pat.search(styles_xml)
        if not m:
            return styles_xml
        inner = m.group(2)
        if re.search(r"<w:pPr\b.*?</w:pPr>", inner, re.DOTALL):
            inner = re.sub(r"<w:pPr\b.*?</w:pPr>", new_ppr, inner, count=1, flags=re.DOTALL)
        else:
            inner += new_ppr
        if new_rpr is not None:
            if re.search(r"<w:rPr\b.*?</w:rPr>", inner, re.DOTALL):
                inner = re.sub(r"<w:rPr\b.*?</w:rPr>", new_rpr, inner, count=1, flags=re.DOTALL)
            else:
                inner += new_rpr
        return styles_xml[:m.start()] + m.group(1) + inner + m.group(3) + styles_xml[m.end():]

    rid = "rIdQuireMsHdr"
    with zipfile.ZipFile(io.BytesIO(res.stdout), "r") as zin, zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zout:
        has_hdr = False
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "word/styles.xml":
                xml = data.decode("utf-8")
                xml = re.sub(
                    r"<w:rFonts\b[^>]*/>",
                    '<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman"/>',
                    xml,
                    count=1,
                )
                xml = xml.replace('<w:spacing w:after="200" />', '<w:spacing w:before="0" w:after="0" w:line="480" w:lineRule="auto" />')
                xml = xml.replace('w:val="en-US"', 'w:val="en-NZ"')
                xml = _replace_style_block(
                    xml, "Normal",
                    '<w:pPr><w:spacing w:before="0" w:after="0" w:line="480" w:lineRule="auto"/><w:jc w:val="left"/></w:pPr>',
                    tnr_rpr,
                )
                xml = _replace_style_block(
                    xml, "BodyText",
                    '<w:pPr><w:spacing w:before="0" w:after="0" w:line="480" w:lineRule="auto"/><w:ind w:firstLine="720"/><w:jc w:val="left"/></w:pPr>',
                    tnr_rpr,
                )
                xml = _replace_style_block(
                    xml, "FirstParagraph",
                    '<w:pPr><w:spacing w:before="0" w:after="0" w:line="480" w:lineRule="auto"/><w:ind w:firstLine="0"/><w:jc w:val="left"/></w:pPr>',
                    tnr_rpr,
                )
                heading_ppr = (
                    '<w:pPr><w:keepNext/><w:keepLines/>'
                    '<w:spacing w:before="2880" w:after="480" w:line="480" w:lineRule="auto"/>'
                    '<w:jc w:val="center"/><w:outlineLvl w:val="0"/></w:pPr>'
                )
                xml = _replace_style_block(xml, "Heading1", heading_ppr, tnr_rpr)
                xml = _replace_style_block(xml, "Heading2", heading_ppr, tnr_rpr)
                data = xml.encode("utf-8")
            elif item.filename == "word/document.xml":
                xml = data.decode("utf-8")
                sect_xml = (
                    "<w:sectPr>"
                    f'<w:headerReference w:type="default" r:id="{rid}"/>'
                    '<w:pgSz w:w="12240" w:h="15840"/>'
                    '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="720" w:footer="720" w:gutter="0"/>'
                    "<w:titlePg/>"
                    "</w:sectPr>"
                )
                if re.search(r"<w:sectPr\b.*?</w:sectPr>", xml, re.DOTALL):
                    xml = re.sub(r"<w:sectPr\b.*?</w:sectPr>", sect_xml, xml, count=1, flags=re.DOTALL)
                else:
                    xml = xml.replace("</w:body>", sect_xml + "</w:body>", 1)
                data = xml.encode("utf-8")
            elif item.filename == "word/_rels/document.xml.rels":
                xml = data.decode("utf-8")
                if rid not in xml:
                    rel = (
                        f'<Relationship Id="{rid}" '
                        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" '
                        'Target="header_quire.xml"/>'
                    )
                    xml = xml.replace("</Relationships>", rel + "</Relationships>", 1)
                data = xml.encode("utf-8")
            elif item.filename == "[Content_Types].xml":
                xml = data.decode("utf-8")
                if "/word/header_quire.xml" not in xml:
                    ov = (
                        '<Override PartName="/word/header_quire.xml" '
                        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>'
                    )
                    xml = xml.replace("</Types>", ov + "</Types>", 1)
                data = xml.encode("utf-8")
            elif item.filename == "word/header_quire.xml":
                has_hdr = True
                data = hdr_xml_body.encode("utf-8")
            zout.writestr(item, data)
        if not has_hdr:
            zout.writestr("word/header_quire.xml", hdr_xml_body.encode("utf-8"))
    return True


def _build_manuscript_title_page(title, word_count, manuscript_meta, nl):
    m = manuscript_meta or {}
    author = (m.get("author") or "").strip()
    contact = (m.get("contact") or "").strip()
    rounded = int(round(word_count / 100.0) * 100) if word_count >= 100 else int(word_count)
    lines = []
    if author:
        lines.append(author)
    if contact:
        for ln in contact.splitlines():
            if ln.strip():
                lines.append(ln.strip())
    lines.append(f"About {rounded:,} words")
    lines.append("")
    lines.append(f"# {title}")
    if author:
        lines.append("")
        lines.append(f"by {author}")
    return nl.join(lines)


def _normalize_manuscript_scene_breaks(md_text):
    out = []
    for ln in (md_text or "").splitlines():
        if ln.strip() in ("---", "***", "* * *", "— — —"):
            out.append("```{=openxml}")
            out.append('<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:before="240" w:after="240" w:line="480" w:lineRule="auto"/></w:pPr><w:r><w:t>#</w:t></w:r></w:p>')
            out.append("```")
        else:
            out.append(ln)
    return "\n".join(out)


def _build_academic_reference(pandoc_bin, ext, out_path):
    """Create a minimal double-spaced 12pt en-NZ reference doc from Pandoc's built-in template."""
    tmpl_name = "reference.docx" if ext == ".docx" else "reference.odt"
    res = subprocess.run([pandoc_bin, "--print-default-data-file", tmpl_name], capture_output=True, **subprocess_kwargs())
    if res.returncode != 0 or not res.stdout:
        return False
    with zipfile.ZipFile(io.BytesIO(res.stdout), "r") as zin, zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if ext == ".docx" and item.filename == "word/styles.xml":
                xml = data.decode("utf-8")
                xml = xml.replace('<w:spacing w:after="200" />', '<w:spacing w:after="200" w:line="480" w:lineRule="auto" />')
                xml = xml.replace('w:val="en-US"', 'w:val="en-NZ"')
                data = xml.encode("utf-8")
            elif ext == ".odt" and item.filename == "styles.xml":
                xml = data.decode("utf-8")
                xml = xml.replace('style:contextual-spacing="false" />', 'style:contextual-spacing="false" fo:line-height="200%" />')
                data = xml.encode("utf-8")
            zout.writestr(item, data)
    return True

_QT_ALIGNS = {
    "left": Qt.AlignLeft,
    "center": Qt.AlignHCenter,
    "right": Qt.AlignRight,
    "justify": Qt.AlignJustify,
}

def _configure_printer(printer, page_size_name="A5 (Paperback)", academic_style=False):
    ps = PAGE_SIZES.get(page_size_name, QPageSize(QPageSize.A5))
    printer.setPageSize(ps)
    m = 25.4 if academic_style else 18.0
    v_margin = 25.4 if academic_style else 20.0
    printer.setPageMargins(QMarginsF(m, v_margin, m, v_margin), QPageLayout.Millimeter)

_LIGHT_PRINT_THEME = {
    "bg_editor": "#ffffff",
    "bg_panel": "#f4f6fa",
    "text": "#1e293b",
    "accent": "#2563eb",
    "border": "#cbd5e1",
    "muted": "#64748b",
}

_PRINT_CALLOUT_COLORS = {
    "NOTE": ("#2563eb", "#eff6ff"),
    "TIP": ("#16a34a", "#f0fdf4"),
    "IMPORTANT": ("#7c3aed", "#f5f3ff"),
    "WARNING": ("#d97706", "#fffbeb"),
    "CAUTION": ("#dc2626", "#fef2f2"),
}


def _absolute_image_links(md_text, base_dir, root_folder):
    """Point local image links at absolute paths, since chapters in different folders are joined."""
    def _sub(m):
        found = resolve_markdown_image_path(m.group(2), base_dir=base_dir, root_folder=root_folder)
        if not found:
            return m.group(0)
        return f"![{m.group(1)}](<{found.replace(os.sep, '/')}>)"
    return IMAGE_MD_RE.sub(_sub, md_text)


def _relative_image_links(md_text, out_dir):
    """Turn absolute image links back into links relative to an exported Markdown file."""
    def _sub(m):
        target = m.group(2).strip()
        target = target[1:-1] if target.startswith("<") and target.endswith(">") else target
        if not os.path.isabs(target) or not os.path.isfile(target):
            return m.group(0)
        try:
            rel = os.path.relpath(target, out_dir).replace(os.sep, "/")
        except ValueError:  # another Windows drive
            return m.group(0)
        return f"![{m.group(1)}](<{rel}>)" if " " in rel else f"![{m.group(1)}]({rel})"
    return IMAGE_MD_RE.sub(_sub, md_text)


_ODT_BREAK_STYLE = "QuirePageBreak"
_PANDOC_PAGE_BREAKS = {
    ".docx": "```{=openxml}\n<w:p><w:r><w:br w:type=\"page\"/></w:r></w:p>\n```",
    ".odt": f"```{{=opendocument}}\n<text:p text:style-name=\"{_ODT_BREAK_STYLE}\"/>\n```",
    ".epub": "```{=html}\n<div style=\"page-break-after: always; break-after: page;\"></div>\n```",
}


def _define_odt_page_break_style(odt_path):
    """Add the page break style that the raw ODT breaks refer to."""
    style = (
        f'<style:style style:name="{_ODT_BREAK_STYLE}" style:family="paragraph">'
        '<style:paragraph-properties fo:break-before="page"/></style:style>'
    )
    with zipfile.ZipFile(odt_path, "r") as zin:
        items = [(item, zin.read(item.filename)) for item in zin.infolist()]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zout:
        for item, data in items:
            if item.filename == "content.xml":
                xml = data.decode("utf-8")
                if "</office:automatic-styles>" in xml:
                    xml = xml.replace("</office:automatic-styles>", style + "</office:automatic-styles>", 1)
                else:
                    xml = re.sub(
                        r"<office:automatic-styles\s*/>",
                        f"<office:automatic-styles>{style}</office:automatic-styles>", xml, count=1,
                    )
                data = xml.encode("utf-8")
            zout.writestr(item, data)
    with open(odt_path, "wb") as f:
        f.write(buf.getvalue())


def _render_mermaid_to_qimage(raw_code, max_width=560):
    try:
        from PySide6.QtGui import QPixmap
        from flowchart_svg import render_mermaid_flowchart_svg
        svg = render_mermaid_flowchart_svg(raw_code, theme=_LIGHT_PRINT_THEME, max_width=max_width)
        if not svg:
            return None
        pm = QPixmap()
        if pm.loadFromData(svg.encode("utf-8"), "SVG") and not pm.isNull():
            return pm.toImage()
    except Exception:
        pass
    return None


def _replace_mermaid_blocks_with_pngs(md_text, tmp_dir):
    """Replace fenced mermaid/flowchart/graph blocks with local PNG image links for Pandoc."""
    lines = (md_text or "").splitlines()
    out = []
    in_code = False
    code_lang = ""
    buf = []
    counter = 0
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("```"):
            if in_code:
                raw_code = "\n".join(buf)
                replaced = False
                if code_lang in ("mermaid", "flowchart", "graph"):
                    qimg = _render_mermaid_to_qimage(raw_code, max_width=640)
                    if qimg is not None:
                        counter += 1
                        png_p = os.path.join(tmp_dir, f"flowchart_{counter}.png")
                        if qimg.save(png_p, "PNG"):
                            out.append(f"![Flowchart {counter}]({png_p})")
                            replaced = True
                if not replaced:
                    out.append(f"```{code_lang}")
                    out.extend(buf)
                    out.append("```")
                in_code = False
                code_lang = ""
                buf = []
            else:
                info = stripped[3:].strip()
                code_lang = info.split()[0].lower() if info else ""
                in_code = True
            continue
        if in_code:
            buf.append(line)
        else:
            out.append(line)
    if in_code and buf:
        out.append(f"```{code_lang}")
        out.extend(buf)
    return "\n".join(out)


def _build_print_document(md_text, academic_style=False, text_styles=None, book_paragraph_style="gap"):
    styles = text_styles or DEFAULT_TEXT_STYLES
    doc = QTextDocument()
    serif = default_serif_font()
    if academic_style:
        base_font = QFont(serif, 12)
        base_font.setStyleHint(QFont.Serif)
    else:
        b = styles.get("body", DEFAULT_TEXT_STYLES["body"])
        base_font = QFont(b["family"], int(b["size"]))
    doc.setDefaultFont(base_font)

    style_fonts = {}
    for key in ("title", "subtitle", "body"):
        if academic_style:
            f = QFont(serif, 12 if key == "body" else (14 if key == "title" else 13))
            f.setStyleHint(QFont.Serif)
            f.setBold(key == "title")
            f.setItalic(key == "subtitle")
        else:
            sc = styles.get(key, DEFAULT_TEXT_STYLES[key])
            f = QFont(sc["family"], int(sc["size"]))
            f.setBold(bool(sc.get("bold", False)))
            f.setItalic(bool(sc.get("italic", False)))
        style_fonts[key] = f

    sections = [s.strip() for s in md_text.split(PB)]
    sections = [s for s in sections if s] or [""]
    cursor = QTextCursor(doc)
    first_block = True

    lh_type = QTextBlockFormat.LineHeightTypes.ProportionalHeight.value
    scene_breaks = {"***", "---", "* * *", "— — —", "###"}
    for idx, section_md in enumerate(sections):
        lines = section_md.splitlines() or [""]
        prev_was_break = True
        l_idx = 0
        while l_idx < len(lines):
            raw_line = lines[l_idx]
            stripped_raw = raw_line.strip()
            # Fenced Mermaid / flowchart blocks -> embed rendered SVG image
            if stripped_raw.startswith("```"):
                info = stripped_raw[3:].strip()
                lang = info.split()[0].lower() if info else ""
                end_i = l_idx + 1
                code_lines = []
                while end_i < len(lines) and not lines[end_i].strip().startswith("```"):
                    code_lines.append(lines[end_i])
                    end_i += 1
                if lang in ("mermaid", "flowchart", "graph"):
                    qimg = _render_mermaid_to_qimage("\n".join(code_lines), max_width=540)
                    if qimg is not None:
                        bf = QTextBlockFormat()
                        bf.setAlignment(Qt.AlignHCenter)
                        bf.setTopMargin(8.0)
                        bf.setBottomMargin(10.0)
                        if idx > 0 and l_idx == 0:
                            bf.setPageBreakPolicy(QTextFormat.PageBreak_AlwaysBefore)
                        if first_block:
                            cursor.setBlockFormat(bf)
                            first_block = False
                        else:
                            cursor.insertBlock(bf)
                        cursor.insertImage(qimg)
                        prev_was_break = True
                        l_idx = end_i + 1
                        continue
            # Callout blocks (> [!NOTE|TIP|IMPORTANT|WARNING|CAUTION])
            co_m = re.match(r"^>\s*\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*(.*)$", stripped_raw, re.IGNORECASE)
            if co_m:
                kind = co_m.group(1).upper()
                title_txt = co_m.group(2).strip() or kind.title()
                fg_hex, bg_hex = _PRINT_CALLOUT_COLORS.get(kind, ("#2563eb", "#eff6ff"))
                body_lines = []
                end_i = l_idx + 1
                while end_i < len(lines) and lines[end_i].strip().startswith(">"):
                    body_lines.append(lines[end_i].strip()[1:].lstrip())
                    end_i += 1
                bf = QTextBlockFormat()
                bf.setLeftMargin(18.0)
                bf.setRightMargin(14.0)
                bf.setTopMargin(8.0)
                bf.setBottomMargin(8.0)
                bf.setBackground(QColor(bg_hex))
                if idx > 0 and l_idx == 0:
                    bf.setPageBreakPolicy(QTextFormat.PageBreak_AlwaysBefore)
                if first_block:
                    cursor.setBlockFormat(bf)
                    first_block = False
                else:
                    cursor.insertBlock(bf)
                hdr_cf = QTextCharFormat()
                hf = QFont(base_font)
                hf.setBold(True)
                hdr_cf.setFont(hf)
                hdr_cf.setForeground(QColor(fg_hex))
                cursor.setCharFormat(hdr_cf)
                cursor.insertText(title_txt)
                if body_lines:
                    body_cf = QTextCharFormat()
                    body_cf.setFont(base_font)
                    body_cf.setForeground(QColor("#1e293b"))
                    cursor.setCharFormat(body_cf)
                    cursor.insertText("\n" + "\n".join(body_lines))
                prev_was_break = True
                l_idx = end_i
                continue

            style, align, inner, pre_len, suf_len = parse_block(raw_line)
            has_align_tag = bool(pre_len and suf_len)
            is_scene = (not academic_style) and (raw_line.strip() in scene_breaks)
            bf = QTextBlockFormat()
            bf.setAlignment(Qt.AlignHCenter if is_scene else _QT_ALIGNS.get(align, Qt.AlignLeft))
            if academic_style:
                bf.setLineHeight(200.0, lh_type)
            else:
                bf.setLineHeight(135.0, lh_type)
                if style == "title":
                    bf.setTopMargin(14.0)
                    bf.setBottomMargin(10.0)
                    prev_was_break = True
                elif style == "subtitle":
                    bf.setTopMargin(10.0)
                    bf.setBottomMargin(6.0)
                    prev_was_break = True
                elif is_scene:
                    bf.setTopMargin(10.0)
                    bf.setBottomMargin(10.0)
                    prev_was_break = True
                elif not raw_line.strip():
                    bf.setTopMargin(6.0)
                    bf.setBottomMargin(6.0)
                    prev_was_break = True
                elif book_paragraph_style == "indent":
                    bf.setTopMargin(0.0)
                    bf.setBottomMargin(2.0)
                    s_in = inner.lstrip()
                    special = (
                        align in ("center", "right")
                        or s_in.startswith(("> ", "- ", "* "))
                        or (len(s_in) > 2 and s_in[0].isdigit() and s_in[1] in (".", ")"))
                    )
                    bf.setTextIndent(0.0 if (prev_was_break or special) else 20.0)
                    prev_was_break = False
                else:
                    bf.setTopMargin(0.0)
                    bf.setBottomMargin(10.0)
                    bf.setTextIndent(0.0)
                    prev_was_break = False
            if idx > 0 and l_idx == 0:
                bf.setPageBreakPolicy(QTextFormat.PageBreak_AlwaysBefore)

            if first_block:
                cursor.setBlockFormat(bf)
                first_block = False
            else:
                cursor.insertBlock(bf)

            if has_align_tag or style in ("title", "subtitle"):
                cf = QTextCharFormat()
                cf.setFont(style_fonts[style])
                cursor.setCharFormat(cf)
                cursor.insertText(inner)
            elif raw_line.lstrip().startswith("> "):
                bf.setLeftMargin(22.0)
                bf.setRightMargin(14.0)
                bf.setTopMargin(6.0)
                bf.setBottomMargin(6.0)
                bf.setBackground(QColor(246, 241, 227))
                cursor.setBlockFormat(bf)
                cf = QTextCharFormat()
                ra_f = QFont(base_font)
                ra_f.setItalic(True)
                cf.setFont(ra_f)
                cursor.setCharFormat(cf)
                cursor.insertText(raw_line.lstrip()[2:].strip())
            else:
                line_doc = QTextDocument()
                line_doc.setDefaultFont(base_font)
                line_doc.setMarkdown(raw_line)
                cursor.insertFragment(QTextDocumentFragment(line_doc))
            l_idx += 1

    return doc

def _render_pdf(md_text, output_path, page_size_name="A5 (Paperback)", academic_style=False, text_styles=None, book_paragraph_style="gap"):
    printer = QPrinter(QPrinter.HighResolution)
    printer.setOutputFormat(QPrinter.PdfFormat)
    printer.setOutputFileName(output_path)
    _configure_printer(printer, page_size_name, academic_style)
    doc = _build_print_document(md_text, academic_style, text_styles=text_styles, book_paragraph_style=book_paragraph_style)
    doc.print_(printer)

def preview_print(parent, md_text, page_size_name="A4 (Standard)", academic_style=False, text_styles=None, book_paragraph_style="gap"):
    printer = QPrinter(QPrinter.HighResolution)
    _configure_printer(printer, page_size_name, academic_style)
    doc = _build_print_document(md_text, academic_style, text_styles=text_styles, book_paragraph_style=book_paragraph_style)
    dlg = QPrintPreviewDialog(printer, parent)
    dlg.setWindowTitle("Print Preview")
    dlg.resize(900, 700)
    dlg.paintRequested.connect(lambda p: doc.print_(p))
    dlg.exec()

def print_document(parent, md_text, page_size_name="A4 (Standard)", academic_style=False, text_styles=None, book_paragraph_style="gap"):
    printer = QPrinter(QPrinter.HighResolution)
    _configure_printer(printer, page_size_name, academic_style)
    dlg = QPrintDialog(printer, parent)
    dlg.setWindowTitle("Print Document")
    if dlg.exec() == QPrintDialog.Accepted:
        doc = _build_print_document(md_text, academic_style, text_styles=text_styles, book_paragraph_style=book_paragraph_style)
        doc.print_(printer)
        return True
    return False

def export_markdown_to_doc(
    md_text, output_path, page_size_name="A5 (Paperback)", academic_style=False,
    text_styles=None, book_paragraph_style="gap", epub_cover_path=None, reference_doc_path=None,
    manuscript_style=False, manuscript_header="",
):
    low = output_path.lower()
    if low.endswith(".pdf"):
        _render_pdf(md_text, output_path, page_size_name, academic_style, text_styles=text_styles, book_paragraph_style=book_paragraph_style)
        return
    if low.endswith(".md"):
        out_dir = os.path.dirname(os.path.abspath(output_path))
        atomic_write_text(output_path, _relative_image_links(md_text.replace(PB, "---"), out_dir))
        return
    clean_md = md_text
    ref_path = None
    with tempfile.TemporaryDirectory() as media_tmp:
        if "```" in clean_md:
            clean_md = _replace_mermaid_blocks_with_pngs(clean_md, media_tmp)
        page_break = _PANDOC_PAGE_BREAKS.get(os.path.splitext(low)[1], "---")
        has_breaks = PB in clean_md
        clean_md = clean_md.replace(PB, f"\n\n{page_break}\n\n")
        tmp_path = os.path.join(media_tmp, "export_input.md")
        with open(tmp_path, "w", encoding="utf-8") as tmp:
            tmp.write(clean_md)
        try:
            pandoc_bin = _pandoc_bin()
            cmd = [pandoc_bin, tmp_path, "-o", output_path]
            if low.endswith(".docx") or low.endswith(".odt"):
                if reference_doc_path and os.path.isfile(reference_doc_path):
                    cmd.extend(["--reference-doc", reference_doc_path])
                elif manuscript_style and low.endswith(".docx"):
                    with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as rtmp:
                        ref_path = rtmp.name
                    if _build_manuscript_reference(pandoc_bin, ref_path, header_text=manuscript_header):
                        cmd.extend(["--reference-doc", ref_path])
                elif academic_style:
                    ext = ".docx" if low.endswith(".docx") else ".odt"
                    with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as rtmp:
                        ref_path = rtmp.name
                    if _build_academic_reference(pandoc_bin, ext, ref_path):
                        cmd.extend(["--reference-doc", ref_path])
            elif low.endswith(".epub"):
                title = os.path.splitext(os.path.basename(output_path))[0]
                cmd.extend(["--metadata", f"title={title}"])
                if epub_cover_path and os.path.isfile(epub_cover_path):
                    cmd.extend(["--epub-cover-image", epub_cover_path])
            res = subprocess.run(cmd, capture_output=True, text=True, **subprocess_kwargs())
            if res.returncode != 0:
                raise RuntimeError(res.stderr or "Pandoc export failed")
            if has_breaks and low.endswith(".odt"):
                _define_odt_page_break_style(output_path)
        finally:
            if ref_path and os.path.exists(ref_path):
                os.remove(ref_path)

def _get_ignored(root_folder):
    log_p = os.path.join(root_folder, ".project_wordlog.json")
    if os.path.exists(log_p):
        try:
            with open(log_p, "r", encoding="utf-8", errors="replace") as f:
                data = json.load(f)
            return set(data.get("ignored_files", [])) | set(data.get("lecture_notes", []))
        except Exception:
            pass
    return set()

def _sort_by_project_order(root_folder, file_paths):
    log_p = os.path.join(root_folder, ".project_wordlog.json")
    order_map = {}
    if os.path.exists(log_p):
        try:
            with open(log_p, "r", encoding="utf-8", errors="replace") as f:
                order = json.load(f).get("chapter_order", [])
            order_map = {p: idx for idx, p in enumerate(order)}
        except Exception:
            pass
    return sorted(file_paths, key=lambda fp: (order_map.get(os.path.relpath(fp, root_folder), 999999), fp))

def _build_massey_cover(title, word_cnt, massey_meta, nl):
    m = massey_meta
    inst = (m.get("institution") if "institution" in m else PROFILE["default_institution"]).strip()
    cover_lines = [f"# {inst.upper()}", ""] if inst else []
    if m.get("paper"):
        cover_lines.append(f"**Paper:** {m['paper']}  ")
    cover_lines.append(f"**Assignment:** {title}  ")
    if m.get("name"):
        cover_lines.append(f"**Student Name:** {m['name']}  ")
    if m.get("student_id"):
        cover_lines.append(f"**Student ID:** {m['student_id']}  ")
    if m.get("lecturer"):
        cover_lines.append(f"**Lecturer / Tutor:** {m['lecturer']}  ")
    cover_lines.append(f"**Assessable Word Count:** {word_cnt:,} words (excluding cover page & references)  ")
    return nl.join(cover_lines)

def _collect_md_sections(root_folder, base_dir, ignored, include_headings, academic_style, nl, strip_gm=False):
    sections = []
    total_words = 0
    for dirpath, dirnames, filenames in os.walk(base_dir):
        dirnames[:] = sorted([d for d in dirnames if not d.startswith(".")])
        rel_dir = os.path.relpath(dirpath, root_folder)
        dir_files = _sort_by_project_order(
            root_folder,
            [os.path.join(dirpath, fn) for fn in filenames if os.path.isfile(os.path.join(dirpath, fn))],
        )
        dir_heading_added = False
        for full_p in dir_files:
            fn = os.path.basename(full_p)
            if not (fn.lower().endswith(".md") and not fn.startswith(".") and fn != "worldbuilding_notes.md"):
                continue
            rel_p = os.path.relpath(full_p, root_folder)
            if rel_p in ignored:
                continue
            if "lecture notes" in [p.lower() for p in rel_p.replace("\\", "/").split("/")[:-1]]:
                continue
            title = os.path.splitext(fn)[0]
            raw_body = read_text_file(full_p)
            if raw_body.lstrip().startswith("QUIRE-ENC-V1:"):
                continue
            if strip_gm:
                raw_body = strip_gm_blocks(raw_body)
            body = strip_inline_markers(raw_body).strip()
            body = _absolute_image_links(body, dirpath, root_folder)
            total_words += count_words(body, exclude_references=academic_style, exclude_cover=academic_style)
            chunk = []
            if include_headings and not dir_heading_added and rel_dir != "." and not rel_dir.startswith("."):
                chunk.append(f"# {rel_dir}" + nl + nl)
                dir_heading_added = True
            if include_headings:
                chunk.append((f"# {title}" if academic_style else f"## {title}") + nl + nl)
            chunk.append(body)
            sections.append("".join(chunk))
    return sections, total_words

def compile_export_markdown(root_folder, scope="book", arc_name="", chapter_rel="", page_breaks=True, include_headings=True, academic_style=False, references_text="", massey_meta=None, strip_gm=False, manuscript_style=False, manuscript_meta=None):
    nl = chr(10)
    ignored = _get_ignored(root_folder)
    sep = (nl + nl + PB + nl + nl) if page_breaks else (nl + nl + "---" + nl + nl)
    sections = []
    total_words = 0

    if scope == "chapter" and chapter_rel:
        full_p = os.path.join(root_folder, chapter_rel)
        title = os.path.splitext(os.path.basename(chapter_rel))[0]
        raw_body = read_text_file(full_p)
        if raw_body.lstrip().startswith("QUIRE-ENC-V1:"):
            raise ValueError("This file is encrypted. Unlock it before exporting.")
        if strip_gm:
            raw_body = strip_gm_blocks(raw_body)
        body = strip_inline_markers(raw_body).strip()
        if manuscript_style:
            body = _normalize_manuscript_scene_breaks(body)
        body = _absolute_image_links(body, os.path.dirname(full_p), root_folder)
        total_words = count_words(body, exclude_references=academic_style, exclude_cover=academic_style)
        heading = ((f"# {title}" if (academic_style or manuscript_style) else f"## {title}") + nl + nl) if include_headings else ""
        sections.append(heading + body)
        cover_title = title
    elif scope == "arc" and arc_name:
        arc_dir = os.path.join(root_folder, arc_name)
        sections, total_words = _collect_md_sections(root_folder, arc_dir, ignored, include_headings, academic_style, nl, strip_gm=strip_gm)
        if manuscript_style:
            sections = [_normalize_manuscript_scene_breaks(s) for s in sections]
        cover_title = arc_name
    else:
        sections, total_words = _collect_md_sections(root_folder, root_folder, ignored, include_headings, academic_style, nl, strip_gm=strip_gm)
        if manuscript_style:
            sections = [_normalize_manuscript_scene_breaks(s) for s in sections]
        cover_title = os.path.basename(os.path.abspath(root_folder))
        if include_headings and sections and not academic_style and not manuscript_style:
            sections[0] = f"# {cover_title}" + nl + nl + sections[0]

    body_md = sep.join(sections)
    parts = []
    if manuscript_style:
        parts.append(_build_manuscript_title_page(cover_title, total_words, manuscript_meta, nl))
        parts.append(nl + nl + PB + nl + nl)
        parts.append(body_md)
        parts.append(
            nl + nl
            + "```{=openxml}" + nl
            + '<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:before="480" w:after="0" w:line="480" w:lineRule="auto"/></w:pPr><w:r><w:t># # #</w:t></w:r></w:p>' + nl
            + "```"
        )
        return "".join(parts)
    if academic_style and massey_meta:
        parts.append(_build_massey_cover(cover_title, total_words, massey_meta, nl))
        parts.append(nl + nl + PB + nl + nl)
    parts.append(body_md)
    if academic_style and references_text.strip():
        parts.append(nl + nl + PB + nl + nl + "## References" + nl + nl + references_text.strip())
    return "".join(parts)


def _format_manuscript_header(root_folder, manuscript_meta=None):
    m = manuscript_meta or {}
    author = (m.get("author") or "").strip()
    surname = author.split()[-1] if author else ""
    short_title = (m.get("short_title") or "").strip()
    if not short_title:
        short_title = os.path.basename(os.path.abspath(root_folder)).upper()
    if surname:
        return f"{surname.upper()} / {short_title.upper()}"
    return short_title.upper()


def export_custom(
    root_folder, output_path, scope="book", arc_name="", chapter_rel="",
    page_size_name="A5 (Paperback)", page_breaks=True, include_headings=True,
    academic_style=False, references_text="", massey_meta=None, text_styles=None,
    book_paragraph_style="gap", strip_gm=False, epub_cover_path=None, reference_doc_path=None,
    manuscript_style=False, manuscript_meta=None,
):
    md_text = compile_export_markdown(
        root_folder, scope=scope, arc_name=arc_name, chapter_rel=chapter_rel,
        page_breaks=page_breaks, include_headings=include_headings,
        academic_style=academic_style, references_text=references_text, massey_meta=massey_meta,
        strip_gm=strip_gm, manuscript_style=manuscript_style, manuscript_meta=manuscript_meta,
    )
    ms_header = _format_manuscript_header(root_folder, manuscript_meta) if manuscript_style else ""
    export_markdown_to_doc(
        md_text, output_path, page_size_name, academic_style,
        text_styles=text_styles, book_paragraph_style=book_paragraph_style,
        epub_cover_path=epub_cover_path, reference_doc_path=reference_doc_path,
        manuscript_style=manuscript_style, manuscript_header=ms_header,
    )

IMPORTABLE_EXTS = {
    ".docx": "docx",
    ".odt": "odt",
    ".rtf": "rtf",
    ".html": "html",
    ".htm": "html",
    ".epub": "epub",
    ".txt": "txt",
    ".org": "org",
    ".rst": "rst",
    ".tex": "latex",
    ".adoc": "asciidoc",
}
_MEDIA_CAPABLE_EXTS = {".docx", ".odt", ".epub", ".rtf", ".html", ".htm"}
_PANDOC_MD_TARGET = (
    "markdown-simple_tables-multiline_tables-grid_tables"
    "+pipe_tables+strikeout+footnotes+fenced_code_blocks"
)


def _rewrite_extracted_media_links(md_path, media_dir):
    if not media_dir or not os.path.isfile(md_path):
        return
    try:
        with open(md_path, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return
    media_abs = os.path.abspath(media_dir).rstrip(os.sep)
    md_dir = os.path.dirname(os.path.abspath(md_path))
    if media_abs not in text:
        return

    def _rel(m):
        raw = m.group(1)
        rel = os.path.relpath(raw, md_dir).replace("\\", "/")
        return f"({rel})"

    pat = re.compile(r"\((" + re.escape(media_abs) + r"[^)\n]*)\)")
    updated = pat.sub(_rel, text)
    if updated != text:
        atomic_write_text(md_path, updated)


def import_document_to_md(src_path, dest_dir=None, media_dir=None, overwrite=False):
    """Convert a supported document (.docx, .odt, .rtf, .html, .epub, .txt, .org, .rst, .tex, .adoc) to Markdown."""
    if not src_path or not os.path.isfile(src_path):
        return None
    stem, ext = os.path.splitext(os.path.basename(src_path))
    ext_low = ext.lower()
    fmt = IMPORTABLE_EXTS.get(ext_low)
    if not fmt:
        return None

    if dest_dir is None:
        md_path = os.path.splitext(src_path)[0] + ".md"
        if os.path.exists(md_path) and not overwrite:
            return None
    else:
        os.makedirs(dest_dir, exist_ok=True)
        md_path = os.path.join(dest_dir, f"{stem}.md")
        if os.path.exists(md_path) and not overwrite:
            n = 2
            while os.path.exists(os.path.join(dest_dir, f"{stem}_{n}.md")):
                n += 1
            md_path = os.path.join(dest_dir, f"{stem}_{n}.md")

    if fmt == "txt":
        try:
            with open(src_path, "r", encoding="utf-8", errors="replace") as f:
                txt = f.read().replace("\r\n", "\n").replace("\r", "\n")
            atomic_write_text(md_path, txt)
            return md_path
        except OSError:
            return None

    cmd = [
        _pandoc_bin(), src_path,
        "-f", fmt,
        "-t", _PANDOC_MD_TARGET,
        "--wrap=none",
        "-o", md_path,
    ]
    use_media = bool(media_dir and ext_low in _MEDIA_CAPABLE_EXTS)
    if use_media:
        cmd.append(f"--extract-media={media_dir}")
    res = subprocess.run(cmd, capture_output=True, text=True, **subprocess_kwargs())
    if res.returncode == 0 and os.path.isfile(md_path):
        if use_media:
            _rewrite_extracted_media_links(md_path, media_dir)
        return md_path
    return None


def scan_and_import_folder(root_folder):
    """Scan root_folder recursively and convert importable documents to sibling .md files."""
    imported, skipped, failed = [], 0, []
    if not root_folder or not os.path.isdir(root_folder):
        return (imported, skipped, failed)
    media_dir = os.path.join(root_folder, "images")
    for dp, dns, fns in os.walk(root_folder):
        dns[:] = sorted([d for d in dns if not d.startswith(".")])
        for fn in sorted(fns):
            if fn.startswith("."):
                continue
            ext = os.path.splitext(fn)[1].lower()
            if ext not in IMPORTABLE_EXTS:
                continue
            src = os.path.join(dp, fn)
            sib_md = os.path.splitext(src)[0] + ".md"
            if os.path.exists(sib_md):
                skipped += 1
                continue
            out = import_document_to_md(src, media_dir=media_dir)
            if out:
                imported.append(out)
            else:
                failed.append(src)
    return (imported, skipped, failed)


def import_odt_to_md(odt_path):
    return import_document_to_md(odt_path)


def extract_pdf_text_to_md(pdf_path, dest_dir=None, overwrite=False):
    """Extract plain text from a PDF using pypdf (if installed) or pdftotext."""
    if not pdf_path or not os.path.isfile(pdf_path):
        return None
    stem, ext = os.path.splitext(os.path.basename(pdf_path))
    if ext.lower() != ".pdf":
        return None

    raw_text = None
    try:
        import pypdf
        reader = pypdf.PdfReader(pdf_path)
        pages = [(pg.extract_text() or "").strip() for pg in reader.pages]
        raw_text = "\x0c".join(pages)
    except Exception:
        raw_text = None

    if raw_text is None:
        pdftotext_bin = shutil.which("pdftotext")
        if not pdftotext_bin:
            raise RuntimeError("Install poppler-utils (pdftotext) or pypdf to extract text from PDFs.")
        res = subprocess.run([pdftotext_bin, pdf_path, "-"], capture_output=True, text=True, **subprocess_kwargs())
        if res.returncode != 0:
            raise RuntimeError(res.stderr.strip() or "pdftotext failed to read the PDF.")
        raw_text = res.stdout

    pages_clean = [p.replace("\r\n", "\n").replace("\r", "\n").strip() for p in raw_text.split("\x0c")]
    pages_clean = [p for p in pages_clean if p]
    body = "\n\n---\n\n".join(pages_clean)
    md_out = f"# {stem}\n\n{body}\n" if body else f"# {stem}\n"

    if dest_dir is None:
        md_path = os.path.splitext(pdf_path)[0] + ".md"
        if os.path.exists(md_path) and not overwrite:
            return None
    else:
        os.makedirs(dest_dir, exist_ok=True)
        md_path = os.path.join(dest_dir, f"{stem}.md")
        if os.path.exists(md_path) and not overwrite:
            n = 2
            while os.path.exists(os.path.join(dest_dir, f"{stem}_{n}.md")):
                n += 1
            md_path = os.path.join(dest_dir, f"{stem}_{n}.md")
    atomic_write_text(md_path, md_out)
    return md_path


def _sanitize_section_filename(raw_title, fallback="Section"):
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", str(raw_title or "")).strip()
    clean = re.sub(r"\s+", " ", clean).strip(" .")
    return (clean[:64].strip() if clean else fallback)


def split_markdown_by_headings(md_text, dest_dir, split_level=1, fallback_stem="Chapter"):
    """Split Markdown on # (or # and ##) headings outside fenced code blocks into numbered .md files."""
    os.makedirs(dest_dir, exist_ok=True)
    lvl = 2 if int(split_level) >= 2 else 1
    heading_re = re.compile(rf"^#{{1,{lvl}}}\s+(.+)$")

    preamble = []
    sections = []  # list of (title, [lines])
    cur_title = None
    cur_lines = []
    in_code = False

    for line in (md_text or "").splitlines():
        if line.strip().startswith("```"):
            in_code = not in_code
        m = heading_re.match(line) if not in_code else None
        if m:
            if cur_title is not None:
                sections.append((cur_title, cur_lines))
            cur_title = m.group(1).strip()
            cur_lines = [line]
        else:
            if cur_title is None:
                preamble.append(line)
            else:
                cur_lines.append(line)
    if cur_title is not None:
        sections.append((cur_title, cur_lines))

    def _unique_path(base_name):
        p = os.path.join(dest_dir, f"{base_name}.md")
        n = 2
        while os.path.exists(p):
            p = os.path.join(dest_dir, f"{base_name}_{n}.md")
            n += 1
        return p

    if len(sections) < 2:
        out_p = _unique_path(_sanitize_section_filename(fallback_stem, "Chapter"))
        atomic_write_text(out_p, md_text or "")
        return [out_p]

    created = []
    pre_txt = "\n".join(preamble).strip()
    if pre_txt:
        pre_p = _unique_path("00_Frontmatter")
        atomic_write_text(pre_p, pre_txt + "\n")
        created.append(pre_p)

    for idx, (title, lines) in enumerate(sections, 1):
        safe_t = _sanitize_section_filename(title, f"Section {idx}")
        out_p = _unique_path(f"{idx:02d}_{safe_t}")
        atomic_write_text(out_p, "\n".join(lines).rstrip() + "\n")
        created.append(out_p)
    return created


def export_project_zip(root_folder, zip_path):
    """Create a compressed .zip backup of the entire project (docs, images, .notes, metadata)."""
    root_abs = os.path.abspath(root_folder)
    zip_abs = os.path.abspath(zip_path)
    parent = os.path.dirname(zip_abs)
    if parent:
        os.makedirs(parent, exist_ok=True)
    count = 0
    skip_dirs = {".git", "__pycache__"}
    with zipfile.ZipFile(zip_abs, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for dp, dns, fns in os.walk(root_abs):
            dns[:] = sorted([d for d in dns if d not in skip_dirs])
            for fn in sorted(fns):
                if fn.endswith(".tmp"):
                    continue
                fp = os.path.join(dp, fn)
                if os.path.abspath(fp) == zip_abs:
                    continue
                arcname = os.path.relpath(fp, root_abs)
                zf.write(fp, arcname)
                count += 1
    return count
