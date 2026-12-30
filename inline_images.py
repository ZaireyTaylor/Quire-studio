import datetime
import os
import re
import urllib.parse
from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPen, QPixmap, QTextCursor
from PySide6.QtWidgets import QTextEdit

IMAGE_MD_RE = re.compile(r"!\[([^\]]*)\]\(([^)\n]+)\)")
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".svg", ".gif", ".bmp"}

_PIXMAP_CACHE = {}
_PIXMAP_CACHE_MAX = 64


def _strip_optional_title(raw_target):
    s = raw_target.strip()
    if s.startswith("<") and ">" in s:
        end = s.index(">")
        return s[1:end].strip()
    m = re.match(r'^(.+?)\s+(?:"[^"]*"|\'[^\']*\')\s*$', s)
    if m:
        return m.group(1).strip()
    return s


def resolve_markdown_image_path(raw_target, base_dir=None, root_folder=None):
    """Resolve a local Markdown image target to an absolute file path, or None."""
    if not raw_target:
        return None
    raw = str(raw_target).strip()
    lower = raw.lower()
    if lower.startswith(("http://", "https://", "data:")):
        return None

    candidates_raw = [raw]
    stripped = _strip_optional_title(raw)
    if stripped and stripped != raw:
        candidates_raw.append(stripped)
    stripped_unq = urllib.parse.unquote(stripped) if stripped else ""
    if stripped_unq and stripped_unq not in candidates_raw:
        candidates_raw.append(stripped_unq)
    raw_unq = urllib.parse.unquote(raw)
    if raw_unq and raw_unq not in candidates_raw:
        candidates_raw.append(raw_unq)

    # Check raw as-is first before title-stripped forms
    for p in candidates_raw:
        if not p:
            continue
        pl = p.lower()
        if pl.startswith(("http://", "https://", "data:")):
            return None
        if os.path.isabs(p) and os.path.isfile(p):
            return os.path.abspath(p)
        if base_dir:
            cand = os.path.join(base_dir, p)
            if os.path.isfile(cand):
                return os.path.abspath(cand)
        if root_folder:
            cand = os.path.join(root_folder, p)
            if os.path.isfile(cand):
                return os.path.abspath(cand)
            cand_img = os.path.join(root_folder, "images", os.path.basename(p))
            if os.path.isfile(cand_img):
                return os.path.abspath(cand_img)
    return None


def load_scaled_pixmap(abs_path, max_width, max_height=340):
    """Load and scale down an image file with a bounded stat-keyed cache."""
    if not abs_path or not os.path.isfile(abs_path):
        return None
    try:
        st = os.stat(abs_path)
    except OSError:
        return None
    mw = max(32, int(max_width))
    mh = max(32, int(max_height))
    key = (abs_path, st.st_mtime_ns, st.st_size, mw, mh)
    cached = _PIXMAP_CACHE.get(key)
    if cached is not None:
        return cached

    if abs_path.lower().endswith(".svg"):
        pm = QIcon(abs_path).pixmap(mw, mh)
        if pm.isNull():
            pm = QPixmap(abs_path)
    else:
        pm = QPixmap(abs_path)
    if pm.isNull():
        return None
    if pm.width() > mw or pm.height() > mh:
        pm = pm.scaled(mw, mh, Qt.KeepAspectRatio, Qt.SmoothTransformation)

    if len(_PIXMAP_CACHE) >= _PIXMAP_CACHE_MAX:
        oldest = next(iter(_PIXMAP_CACHE))
        _PIXMAP_CACHE.pop(oldest, None)
    _PIXMAP_CACHE[key] = pm
    return pm


def save_qimage_to_project(qimage, root_folder, base_dir=None, prefix="paste"):
    """Save a QImage as PNG into <root_folder>/images/ and return (dst_path, rel_link)."""
    if qimage is None or qimage.isNull() or not root_folder:
        return None, None
    img_dir = os.path.join(root_folder, "images")
    os.makedirs(img_dir, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    fname = f"{prefix}_{stamp}.png"
    dst_path = os.path.join(img_dir, fname)
    n = 2
    while os.path.exists(dst_path):
        dst_path = os.path.join(img_dir, f"{prefix}_{stamp}_{n}.png")
        n += 1
    if not qimage.save(dst_path, "PNG"):
        return None, None
    rel_base = base_dir if base_dir else root_folder
    rel_link = os.path.relpath(dst_path, rel_base).replace("\\", "/")
    return dst_path, rel_link


class MarkdownImageTextEdit(QTextEdit):
    """QTextEdit that paints inline Markdown image previews and handles clipboard image paste.

    The underlying plain text (toPlainText()) always stays pure Markdown with zero embedded objects.
    """

    inline_margins_needed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._inline_images_enabled = True
        self._img_base_dir = None
        self._img_root_folder = None
        self._img_border_color = QColor("#45475a")
        self._img_bg_color = QColor("#1e1e2e")
        self._img_muted_color = QColor("#9399b2")
        self._image_paste_handler = None
        self._image_file_handler = None
        self._last_vp_width = 0
        self._has_inline_image_margins = False

        self._resize_margin_timer = QTimer(self)
        self._resize_margin_timer.setSingleShot(True)
        self._resize_margin_timer.setInterval(60)
        self._resize_margin_timer.timeout.connect(self.inline_margins_needed.emit)

    def set_image_context(self, base_dir=None, root_folder=None):
        self._img_base_dir = base_dir
        self._img_root_folder = root_folder
        self.viewport().update()

    def set_inline_images_enabled(self, enabled):
        self._inline_images_enabled = bool(enabled)
        self.inline_margins_needed.emit()
        self.viewport().update()

    def set_inline_image_theme(self, border_color, bg_color, muted_color):
        self._img_border_color = QColor(border_color)
        self._img_bg_color = QColor(bg_color)
        self._img_muted_color = QColor(muted_color)
        self.viewport().update()

    def set_image_paste_handlers(self, paste_image_cb=None, paste_file_cb=None):
        self._image_paste_handler = paste_image_cb
        self._image_file_handler = paste_file_cb

    def _max_image_width(self):
        vp_w = self.viewport().width() if self.viewport() is not None else 0
        if vp_w < 160:
            mw = self.maximumWidth()
            if 160 <= mw < 10000:
                return max(120, min(mw - 32, 620))
            return 520
        return max(120, min(vp_w - 32, 620))

    def _block_image_items(self, block):
        if not block or not block.isValid():
            return []
        txt = block.text()
        if "![" not in txt:
            return []
        max_w = self._max_image_width()
        items = []
        for m in IMAGE_MD_RE.finditer(txt):
            alt = m.group(1).strip()
            raw_target = m.group(2).strip()
            lower = raw_target.lower()
            if lower.startswith(("http://", "https://", "data:")):
                continue
            abs_path = resolve_markdown_image_path(raw_target, self._img_base_dir, self._img_root_folder)
            pm = load_scaled_pixmap(abs_path, max_w, 340) if abs_path else None
            items.append((alt, raw_target, abs_path, pm))
        return items

    def inline_image_extra_margin(self, block):
        if not self._inline_images_enabled:
            return 0.0
        items = self._block_image_items(block)
        if not items:
            return 0.0
        total = 0.0
        for idx, (_alt, _raw, _abs, pm) in enumerate(items):
            if idx > 0:
                total += 8.0
            total += (pm.height() + 12.0) if pm is not None else 28.0
        return total + 8.0

    def sync_inline_image_margins(self, base_margin=0.0):
        """Update block bottom margins to reserve room for inline image previews."""
        doc = self.document()
        blk = doc.begin()
        any_img = False
        while blk.isValid():
            extra = self.inline_image_extra_margin(blk)
            if extra > 0.0:
                any_img = True
            target = float(base_margin) + extra
            bf = blk.blockFormat()
            if abs(bf.bottomMargin() - target) > 0.1:
                bf.setBottomMargin(target)
                cur = QTextCursor(blk)
                cur.setBlockFormat(bf)
            blk = blk.next()
        self._has_inline_image_margins = any_img

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self._inline_images_enabled:
            return
        doc = self.document()
        layout = doc.documentLayout()
        vp = self.viewport()
        vp_w = vp.width()
        vp_h = vp.height()
        vscroll = self.verticalScrollBar().value()
        hscroll = self.horizontalScrollBar().value()

        # Find first block near top of viewport, stepping back 1 block for partially scrolled images
        start_blk = self.cursorForPosition(event.rect().topLeft()).block()
        if start_blk.previous().isValid():
            start_blk = start_blk.previous()

        painter = QPainter(vp)
        try:
            painter.setRenderHint(QPainter.Antialiasing, True)
            painter.setRenderHint(QPainter.SmoothPixmapTransform, True)

            blk = start_blk
            while blk.isValid():
                br = layout.blockBoundingRect(blk)
                blk_top = br.top() - vscroll
                if blk_top > vp_h + 24:
                    break
                items = self._block_image_items(blk)
                if items:
                    bl = blk.layout()
                    text_h = bl.boundingRect().height() if bl is not None else br.height()
                    y = blk_top + text_h + 6.0
                    align = blk.blockFormat().alignment()
                    doc_m = doc.documentMargin()
                    left_pad = doc_m - hscroll + 2.0
                    avail_w = max(80.0, vp_w - (doc_m * 2.0) - 4.0)

                    for alt, raw_target, _abs_path, pm in items:
                        if pm is not None:
                            card_w = pm.width() + 12.0
                            card_h = pm.height() + 12.0
                            if align & Qt.AlignHCenter:
                                x = max(left_pad, (vp_w - card_w) / 2.0 - hscroll)
                            elif align & Qt.AlignRight:
                                x = max(left_pad, vp_w - doc_m - card_w - hscroll)
                            else:
                                x = left_pad

                            rect = QRectF(x, y, card_w, card_h)
                            if rect.bottom() >= -8 and rect.top() <= vp_h + 8:
                                painter.setPen(QPen(self._img_border_color, 1))
                                painter.setBrush(self._img_bg_color)
                                painter.drawRoundedRect(rect, 6, 6)
                                painter.drawPixmap(int(x + 6), int(y + 6), pm)
                            y += card_h + 8.0
                        else:
                            label = f"Image not found: {raw_target}"
                            fm = painter.fontMetrics()
                            pill_w = min(avail_w, max(120.0, fm.horizontalAdvance(label) + 20.0))
                            pill_h = 28.0
                            if align & Qt.AlignHCenter:
                                x = max(left_pad, (vp_w - pill_w) / 2.0 - hscroll)
                            elif align & Qt.AlignRight:
                                x = max(left_pad, vp_w - doc_m - pill_w - hscroll)
                            else:
                                x = left_pad
                            rect = QRectF(x, y, pill_w, pill_h)
                            if rect.bottom() >= -8 and rect.top() <= vp_h + 8:
                                painter.setPen(QPen(self._img_border_color, 1, Qt.DashLine))
                                painter.setBrush(self._img_bg_color)
                                painter.drawRoundedRect(rect, 5, 5)
                                painter.setPen(self._img_muted_color)
                                elided = fm.elidedText(label, Qt.ElideMiddle, int(pill_w - 16))
                                painter.drawText(rect.adjusted(8, 0, -8, 0), Qt.AlignVCenter | Qt.AlignLeft, elided)
                            y += pill_h + 8.0
                blk = blk.next()
        finally:
            painter.end()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not self._inline_images_enabled:
            return
        vp_w = self.viewport().width() if self.viewport() is not None else 0
        if abs(vp_w - self._last_vp_width) >= 8:
            self._last_vp_width = vp_w
            self._resize_margin_timer.start()

    def _local_image_urls(self, source):
        if source is None or not source.hasUrls():
            return []
        urls = source.urls()
        if not urls:
            return []
        if source.hasText():
            txt = source.text().strip()
            if txt:
                url_tokens = set()
                for u in urls:
                    url_tokens.add(u.toString().strip())
                    if u.isLocalFile():
                        url_tokens.add(u.toLocalFile().strip())
                lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
                if not all(ln in url_tokens for ln in lines):
                    return []
        img_paths = []
        for u in urls:
            if not u.isLocalFile():
                return []
            lp = u.toLocalFile()
            if not os.path.isfile(lp) or os.path.splitext(lp)[1].lower() not in IMAGE_EXTS:
                return []
            img_paths.append(lp)
        return img_paths

    def canInsertFromMimeData(self, source):
        if source is not None:
            if source.hasImage():
                return True
            if self._local_image_urls(source):
                return True
        return super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source):
        if source is not None and self._image_paste_handler and source.hasImage():
            img_data = source.imageData()
            qimg = None
            if isinstance(img_data, QImage):
                qimg = img_data
            elif isinstance(img_data, QPixmap):
                qimg = img_data.toImage()
            if qimg is not None and not qimg.isNull():
                self._image_paste_handler(qimg)
                return
        if source is not None and self._image_file_handler:
            img_paths = self._local_image_urls(source)
            if img_paths:
                for lp in img_paths:
                    self._image_file_handler(lp)
                return
        super().insertFromMimeData(source)
