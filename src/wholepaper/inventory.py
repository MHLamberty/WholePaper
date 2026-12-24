"""Record every character and every mark on a page, before any layout detection."""
from __future__ import annotations

import ctypes
import math
import re
from dataclasses import dataclass, field, replace
from typing import NamedTuple

import numpy as np
import pypdfium2 as pdfium
import pypdfium2.raw as raw
from scipy import ndimage

from .looks import misdrawn

DPI = 150
S = DPI / 72
INK_STEP = 3       # smallest brightness step (0-255) that counts as a mark
EIGHT = np.ones((3, 3), bool)
Box = tuple[float, float, float, float]      # left, bottom, right, top in points

BOLD = re.compile(r"bold|black|heavy|semibold|demi|medi(?!um|a|c|t|e)|bx\d|cmb\d|cmbsy|cmmib|-[6-9]00\b", re.I)
ITALIC = re.compile(r"ital|obli|slant|cmmi|cmti|cmsl|cmmib|^AdvSPSMI|(?<=[-,.])it\b|(?<=[a-z\d])It\b", re.I)


@dataclass(frozen=True)
class Char:
    id: int
    text: str
    box: Box
    visible: bool
    owner: int | None        # number of the text object that draws it
    font: str = ""
    size: float = 0.0        # as shown on the page, in points
    bold: bool = False
    italic: bool = False
    origin: tuple[float, float] = (0.0, 0.0)     # left end of its baseline
    upright: bool = True
    space_before: int = 0    # 2 for a space stored in the PDF, 1 for one the PDF library inferred


@dataclass
class Inventory:
    width: float
    height: float
    chars: list[Char]
    ink: np.ndarray          # True where brightness changes: outlines of every mark
    doc: object = None
    index: int = 0
    scan: bool = False       # one image covers the page
    images: list = field(default_factory=list)      # boxes of the image objects
    cache: dict = field(default_factory=dict)
    under: dict | None = None                       # parts of underlines by character, once they were looked for


_passwords = {}


def unlock(path, password):
    """Remember the password of this PDF for every later reading in this process."""
    if password:
        _passwords[str(path)] = password


def open_pdf(path):
    doc = pdfium.PdfDocument(str(path), password=_passwords.get(str(path)))
    if raw.FPDF_GetFormType(doc.raw):
        doc.init_forms()                 # draws what was typed into form fields
    return doc


def render(page, dpi=DPI) -> np.ndarray:
    return page.render(scale=dpi / 72).to_numpy()[:, :, :3]


def marks(rgb: np.ndarray, step=INK_STEP) -> np.ndarray:
    """Local contrast, so a flat tint is not ink but its text and edges are."""
    def window(pick):                      # highest or lowest value in each 3 x 3 window
        a = rgb
        for axis in (0, 1):
            first, rest = [slice(None)] * 2, [slice(None)] * 2
            first[axis], rest[axis] = slice(None, -1), slice(1, None)
            first, rest, out = tuple(first), tuple(rest), a.copy()
            pick(out[rest], a[first], out=out[rest])
            pick(out[first], a[rest], out=out[first])
            a = out
        return a
    return (window(np.maximum) - window(np.minimum)).max(axis=2) >= step


def px(box, height, shape, pad=0, s=S):
    """Pixel box, kept inside the page: a negative end would select most of the page."""
    x0, y0, x1, y1 = box
    h, w = shape[:2]
    return (min(w, max(0, int(np.floor(x0 * s)) - pad)), min(h, max(0, int(np.floor((height - y1) * s)) - pad)),
            max(0, min(w, int(np.ceil(x1 * s)) + pad)), max(0, min(h, int(np.ceil((height - y0) * s)) + pad)))


def address(ptr):
    return ctypes.cast(ptr, ctypes.c_void_p).value


def text_objects(page):
    """Every text object in drawing order, with the form that holds it."""
    found = []

    def walk(count, get, form):
        for i in range(count):
            obj = get(i)
            kind = raw.FPDFPageObj_GetType(obj)
            if kind == raw.FPDF_PAGEOBJ_TEXT:
                found.append((obj, form))
            elif kind == raw.FPDF_PAGEOBJ_FORM:
                walk(raw.FPDFFormObj_CountObjects(obj),
                     lambda k, o=obj: raw.FPDFFormObj_GetObject(o, k), obj)

    walk(raw.FPDFPage_CountObjects(page.raw), lambda k: raw.FPDFPage_GetObject(page.raw, k), None)
    return found


def on_page(page, x, y):
    """A point from the PDF's own coordinates to the page as shown (cropped and rotated)."""
    width, height = page.get_size()
    fine = 100            # the call returns whole numbers, so ask for hundredths of a point
    a, b = ctypes.c_int(), ctypes.c_int()
    raw.FPDF_PageToDevice(page.raw, 0, 0, round(width * fine), round(height * fine), 0, x, y, a, b)
    return a.value / fine, height - b.value / fine


def box_on_page(page, box) -> Box:
    (a, b), (c, d) = on_page(page, box[0], box[1]), on_page(page, box[2], box[3])
    return min(a, c), min(b, d), max(a, c), max(b, d)


def font_name(tp, i):
    flags = ctypes.c_int()
    n = raw.FPDFText_GetFontInfo(tp.raw, i, None, 0, flags)
    buf = ctypes.create_string_buffer(n + 1)
    raw.FPDFText_GetFontInfo(tp.raw, i, buf, n, flags)
    return buf.value.decode("utf8", "replace"), flags.value


def style(name, flags, weight) -> tuple[bool, bool]:
    """(bold, italic), from the font's name, its flags and its weight."""
    code = re.search(r"[-.](BI|B|I)$", re.sub(r"\+[0-9a-f]{2}$", "", name))      # AdvGulliv-B, AdvOT1ef757c0.I+fb
    code = code[1] if code else ""
    # The PDF library guesses the weight from the width of stems and calls plain fonts 630, so only a clear case counts.
    return (bool("B" in code or BOLD.search(name) or flags & 1 << 18 or 700 <= weight <= 900),
            bool("I" in code or ITALIC.search(name) or flags & 1 << 6))


def whole_letter(first, second) -> str:
    """Join the two halves in which the PDF library returns letters such as a maths italic x."""
    if not first:
        return "\ufffd"
    return chr(0x10000 + ((ord(first) - 0xD800) << 10) + ord(second) - 0xDC00)


def scanned(page, chars) -> bool:
    """One image covers nearly the whole page and no text is drawn over it."""
    width, height = page.get_size()
    if any(c.visible for c in chars):
        shown = sum(c.visible for c in chars)
        if shown > 0.2 * len(chars) or shown > 200:
            return False
    for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=3):
        x0, y0, x1, y1 = box_on_page(page, obj.get_bounds())
        w, h = min(x1, width) - max(x0, 0), min(y1, height) - max(y0, 0)
        if w > 0 and h > 0 and w * h > 0.8 * width * height:
            return True
    return False


def _blank_with_ink(tp, i, count, page, ink) -> bool:
    """True if something is drawn where the PDF claims there is only a space: a sign stored under a wrong code."""
    box = lambda k, pad=0: px(box_on_page(page, tp.get_charbox(k)), page.get_height(), ink.shape, pad)
    a, b, c, d = tp.get_charbox(i)
    x, y, m = ctypes.c_double(), ctypes.c_double(), raw.FS_MATRIX()
    raw.FPDFText_GetCharOrigin(tp.raw, i, x, y)
    raw.FPDFText_GetMatrix(tp.raw, i, m)
    size = raw.FPDFText_GetFontSize(tp.raw, i) * math.hypot(m.c, m.d)
    if m.a > 0 and abs(m.b) < 0.05 * m.a:             # the PDF gives a space no height, and perhaps a wrong width
        after = tp.get_charbox(i + 1) if i + 1 < count else (a, b, c, d)
        if a < after[0] < a + 2 * size and abs(after[1] - y.value) < size:
            c = max(c, after[0])
        b, d = min(b, y.value - 0.15 * size), max(d, y.value + 0.7 * size)
    x0, y0, x1, y1 = px(box_on_page(page, (a, b, c, d)), page.get_height(), ink.shape)
    if x1 - x0 < 1 or y1 - y0 < 1:
        return False
    part = ink[y0:y1, x0:x1].copy()
    if 1 < x0 and x1 + 1 < ink.shape[1]:                 # an underline runs on to both sides
        part[ink[y0:y1, x0 - 2] & ink[y0:y1, x1 + 1] & part.all(axis=1)] = False
    under = px(box_on_page(page, (a, b, c, y.value - 0.05 * size)), page.get_height(), ink.shape)
    reach = round(0.3 * size * S)
    if m.a > 0 and under[1] < under[3] and reach < x0:   # or it comes from the word before and ends here, at the end of a line
        low = part[max(0, under[1] - y0):under[3] - y0]
        before = ink[y0:y1, x0 - reach:x0][max(0, under[1] - y0):under[3] - y0].all(axis=1)
        low[before[:, None] & np.logical_and.accumulate(low, axis=1)] = False
    for step in (-1, 1):
        k = i + step
        while 0 <= k < count and raw.FPDFText_IsGenerated(tp.raw, k) == 1:      # pdfium's own line breaks are no neighbours
            k += step
        if 0 <= k < count:
            a, _, b, _ = box(k, 2)
            part[:, max(0, a - x0):max(0, b - x0)] = False
    return part.sum() >= 6


def image_objects(page):
    """[(image object, its box on the page)] of every image large enough to see."""
    width, height = page.get_size()
    out = []
    for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=5):
        try:
            x0, y0, x1, y1 = box_on_page(page, obj.get_bounds())
        except pdfium.PdfiumError:
            continue
        box = max(x0, 0.0), max(y0, 0.0), min(x1, width), min(y1, height)
        if box[2] - box[0] > 3 and box[3] - box[1] > 3:
            out.append((obj, box))
    return out


def image_state(inv, number) -> str:
    """'flat' for an image of one colour, 'broken' if it cannot be decoded, else 'picture'."""
    if ("image", number) not in inv.cache:
        page = inv.doc[inv.index]
        try:
            a = image_objects(page)[number][0].get_bitmap().to_numpy()
            a = a.reshape(-1, a.shape[2] if a.ndim > 2 else 1)
            state = "flat" if int((a.max(axis=0).astype(int) - a.min(axis=0)).max()) < INK_STEP else "picture"
        except (pdfium.PdfiumError, ValueError):
            state = "broken"
        inv.cache["image", number] = state
        page.close()
    return inv.cache["image", number]


class Place(NamedTuple):
    """Where a link inside the PDF leads. The height is missing if the PDF names only the page."""
    page: int
    left: float | None
    top: float | None


def _place(doc, dest) -> Place | None:
    index = raw.FPDFDest_GetDestPageIndex(doc.raw, dest)
    if not 0 <= index < len(doc):
        return None
    count, params = ctypes.c_ulong(), (ctypes.c_float * 4)()
    view = raw.FPDFDest_GetView(dest, count, params)
    left = top = None
    if view == raw.PDFDEST_VIEW_XYZ:
        has_x, has_y, has_zoom, x, y, zoom = *(ctypes.c_int() for _ in range(3)), *(ctypes.c_float() for _ in range(3))
        if raw.FPDFDest_GetLocationInPage(dest, has_x, has_y, has_zoom, x, y, zoom):
            left, top = x.value if has_x.value else None, y.value if has_y.value else None
    elif view in (raw.PDFDEST_VIEW_FITH, raw.PDFDEST_VIEW_FITBH) and count.value:
        top = params[0]
    elif view == raw.PDFDEST_VIEW_FITR and count.value == 4:
        left, top = params[0], params[3]
    if top is None:
        return Place(index, None, None)
    page = doc[index]
    x, y = on_page(page, left or 0.0, top)
    page.close()
    return Place(index, x if left else None, y)


def _web_address(doc, action) -> str | None:
    size = raw.FPDFAction_GetURIPath(doc.raw, action, None, 0)
    if not 1 < size < 2000:
        return None
    buf = ctypes.create_string_buffer(size)
    raw.FPDFAction_GetURIPath(doc.raw, action, buf, size)
    target = buf.value.decode("utf8", "replace").strip()
    return target if re.fullmatch(r"(https?://|mailto:)[^\s<>\"\\\x00-\x1f\x7f\ufffd]+", target, re.I) else None


def links(page, doc) -> list[tuple[Box, str | Place]]:
    """Web and mail addresses, and places in this PDF, behind parts of the page. Any other kind of link is left out."""
    out, at, link = [], ctypes.c_int(0), raw.FPDF_LINK()
    while raw.FPDFLink_Enumerate(page.raw, at, link):
        action = raw.FPDFLink_GetAction(link)
        dest = raw.FPDFLink_GetDest(doc.raw, link)
        if dest:
            target = _place(doc, dest)
        else:
            target = _web_address(doc, action) if action and raw.FPDFAction_GetType(action) == raw.PDFACTION_URI else None
        if target is None:
            continue
        areas, quad, rect = [], raw.FS_QUADPOINTSF(), raw.FS_RECTF()
        for k in range(raw.FPDFLink_CountQuadPoints(link)):
            if raw.FPDFLink_GetQuadPoints(link, k, quad):
                xs, ys = (quad.x1, quad.x2, quad.x3, quad.x4), (quad.y1, quad.y2, quad.y3, quad.y4)
                areas.append((min(xs), min(ys), max(xs), max(ys)))
        if not areas and raw.FPDFLink_GetAnnotRect(link, rect):
            areas.append((min(rect.left, rect.right), min(rect.top, rect.bottom), max(rect.left, rect.right), max(rect.top, rect.bottom)))
        out += [(box_on_page(page, a), target) for a in areas]
    return out


def characters(page, ink) -> list[Char]:
    """Every character, in the PDF's own order."""
    height = page.get_height()
    numbers = {address(o): i for i, (o, _) in enumerate(text_objects(page))}
    tp = page.get_textpage()
    chars, space, styles = [], 1, {}
    x, y, m, stroke = ctypes.c_double(), ctypes.c_double(), raw.FS_MATRIX(), ctypes.c_float()
    count = tp.count_chars()
    turn = on_page(page, 0, 0)
    half = ""
    for i in range(count):
        ch = chr(raw.FPDFText_GetUnicode(tp.raw, i) or 0xFFFD)
        if ch == "\x02" and raw.FPDFText_IsHyphen(tp.raw, i) == 1:
            ch = "-"                     # pdfium's own code for a hyphen at a line end
        if "\ud800" <= ch <= "\udbff":        # first half of a letter beyond the basic range
            if i + 1 < count and 0xDC00 <= raw.FPDFText_GetUnicode(tp.raw, i + 1) <= 0xDFFF:
                half = ch
                continue
            ch = "\ufffd"
        if "\udc00" <= ch <= "\udfff":
            ch = whole_letter(half, ch)
        half = ""
        if raw.FPDFText_HasUnicodeMapError(tp.raw, i) == 1:
            ch = "\ufffd"                # the font does not say which sign this is, so the code is only a guess
        if ch == "\u00ad":
            ch = "-"                     # drawn as a hyphen; readers would hide the original sign
        if ch.isspace() or raw.FPDFText_IsGenerated(tp.raw, i) == 1:
            made_up = raw.FPDFText_IsGenerated(tp.raw, i) == 1
            if made_up or not _blank_with_ink(tp, i, count, page, ink):
                if ch.isspace():
                    space = max(space, 1 if made_up else 2)
                continue
            ch = "\ufffd"
        box = box_on_page(page, tp.get_charbox(i))
        obj = raw.FPDFText_GetTextObject(tp.raw, i)
        mode = raw.FPDFTextObj_GetTextRenderMode(obj) if obj else 0
        name, flags = font_name(tp, i)
        if (name, flags) not in styles:
            weight = raw.FPDFText_GetFontWeight(tp.raw, i)
            styles[name, flags] = style(name, flags, weight)
        raw.FPDFText_GetMatrix(tp.raw, i, m)
        raw.FPDFText_GetCharOrigin(tp.raw, i, x, y)
        along = on_page(page, m.a * 100, m.b * 100)      # writing direction as shown
        dx, dy = along[0] - turn[0], along[1] - turn[1]
        shown = False
        if mode != 3:
            x0, y0, x1, y1 = px(box, height, ink.shape)
            shown = bool(ink[y0:y1, x0:x1].any())
        size = raw.FPDFText_GetFontSize(tp.raw, i) * math.hypot(m.c, m.d)
        slant = abs(m.a * m.c + m.b * m.d) / (math.hypot(m.a, m.b) * math.hypot(m.c, m.d) or 1)
        thick = mode in (1, 2) and raw.FPDFPageObj_GetStrokeWidth(obj, stroke) and stroke.value > 0.015 * size
        chars.append(Char(
            id=len(chars), text=ch, box=box, visible=shown,
            owner=numbers.get(address(obj)) if obj else None, font=name, size=size,
            bold=bool(styles[name, flags][0] or thick), italic=styles[name, flags][1] or slant > 0.1,
            origin=on_page(page, x.value, y.value), upright=dx > 0 and abs(dy) < 0.05 * dx, space_before=space))
        space = 0
    return chars


def _stacked(chars) -> dict[int, list[Char]]:
    """Visible characters that lie on a character of another text object, with those they lie on."""
    cells, out = {}, {}
    for c in chars:
        if not c.visible or c.owner is None:
            continue
        x, y = (c.box[0] + c.box[2]) / 2, (c.box[1] + c.box[3]) / 2
        cell = int(x // 8), int(y // 8)
        for other in (o for a in (-1, 0, 1) for b in (-1, 0, 1) for o in cells.get((cell[0] + a, cell[1] + b), ())):
            wide = min(c.box[2], other.box[2]) - max(c.box[0], other.box[0])
            high = min(c.box[3], other.box[3]) - max(c.box[1], other.box[1])
            if other.owner != c.owner and wide > 0 and high > 0 and wide * high > 0.3 * min(
                    (c.box[2] - c.box[0]) * (c.box[3] - c.box[1]), (other.box[2] - other.box[0]) * (other.box[3] - other.box[1])):
                out.setdefault(c.id, []).append(other)
                out.setdefault(other.id, []).append(c)
        cells.setdefault(cell, []).append(c)
    return out


def _uncover(doc, index, chars) -> list[Char]:
    """Mark as hidden what lies unseen under other text, such as an older version or a layer that is switched off."""
    stacked = _stacked(chars)
    owners = sorted({chars[i].owner for i in stacked})
    if not owners or len(owners) > 60:
        return chars
    hidden, removed = set(), frozenset()
    page = doc[index]
    height = page.get_height()
    page.close()
    now = picture_without(doc, index, removed)
    for owner in owners:
        mine = [c for c in chars if c.owner == owner and c.visible]
        without = picture_without(doc, index, removed | {owner})
        changed = (np.abs(now.astype(np.int16) - without) >= INK_STEP).any(axis=2)

        def seen(c):
            x0, y0, x1, y1 = px(c.box, height, changed.shape)
            return changed[y0:y1, x0:x1].any()
        unseen = {c.id for c in mine if not seen(c)}
        if len(unseen) == len(mine):
            hidden |= unseen
            removed, now = removed | {owner}, without
        else:                    # part of this object stays, so what lies on its letters may be a second copy of them
            hidden |= {i for i in unseen if not any(o.id in hidden for o in stacked.get(i, ()))}
    return [replace(c, visible=False) if c.id in hidden else c for c in chars]


def read_characters(doc, index):
    """(characters, marks) of one page."""
    page = doc[index]
    ink = marks(render(page))
    chars = _uncover(doc, index, characters(page, ink))
    wrong = misdrawn(page, chars)
    page.close()
    return [replace(c, text="\ufffd") if c.id in wrong else c for c in chars], ink


def comments(page) -> list[str]:
    """Remarks that readers of the PDF attached to it. Boxes of free text are already part of the page's picture."""
    out = []
    for k in range(raw.FPDFPage_GetAnnotCount(page.raw)):
        a = raw.FPDFPage_GetAnnot(page.raw, k)
        if a and raw.FPDFAnnot_GetSubtype(a) not in (raw.FPDF_ANNOT_LINK, raw.FPDF_ANNOT_WIDGET, raw.FPDF_ANNOT_POPUP, raw.FPDF_ANNOT_FREETEXT):
            size = raw.FPDFAnnot_GetStringValue(a, b"Contents", None, 0)
            if 2 < size < 100_000:
                buf = ctypes.create_string_buffer(size)
                raw.FPDFAnnot_GetStringValue(a, b"Contents", ctypes.cast(buf, ctypes.POINTER(raw.FPDF_WCHAR)), size)
                if text := " ".join(buf.raw[:size].decode("utf-16-le", "replace").rstrip("\0").split()):
                    out.append(text)
        if a:
            raw.FPDFPage_CloseAnnot(a)
    return out


def metadata(doc) -> dict[str, str]:
    """The PDF's own title and author. Damaged letters are replaced."""
    out = {}
    for key in ("Title", "Author"):
        size = raw.FPDF_GetMetaText(doc.raw, key.encode(), None, 0)
        if 2 < size < 100_000:
            buf = ctypes.create_string_buffer(size)
            raw.FPDF_GetMetaText(doc.raw, key.encode(), buf, size)
            out[key] = buf.raw[:size].decode("utf-16-le", "replace").rstrip("\0")
    return out


def inventory(doc, index) -> Inventory:
    chars, ink = read_characters(doc, index)
    page = doc[index]
    width, height = page.get_size()
    return Inventory(width, height, chars, ink, doc, index, scanned(page, chars), [box for _, box in image_objects(page)])


def picture_without(doc, index, numbers) -> np.ndarray:
    """A fresh picture of the page after deleting these text objects."""
    page = doc[index]
    for i, (obj, form) in enumerate(text_objects(page)):
        if i in numbers:
            ok = (raw.FPDFFormObj_RemoveObject(form, obj) if form
                  else raw.FPDFPage_RemoveObject(page.raw, obj))
            if not ok:
                raise RuntimeError(f"could not remove text object {i}")
    rgb = render(page)
    page.close()
    return rgb


def ink_without(inv: Inventory, numbers: frozenset) -> np.ndarray:
    """Marks left after deleting these text objects from a fresh copy of the page."""
    if numbers not in inv.cache:
        inv.cache[numbers] = marks(picture_without(inv.doc, inv.index, numbers))
    return inv.cache[numbers]
