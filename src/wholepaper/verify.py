"""Reopen the finished EPUB and compare it with the PDF (check 6), and check its structure (check 7)."""
from __future__ import annotations

import io
import posixpath
import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field

import numpy as np
from PIL import Image

from .book import Book, Pic
from .inventory import read_characters
from .pictures import Source, make
from .text import union

X = "{http://www.w3.org/1999/xhtml}"
OPF = "{http://www.idpf.org/2007/opf}"
# Written out again here on purpose: a check must not share a mistake with the code it checks.
X4_SIGNS = {"\u02da": "\u00b0", "\u03bc": "\u00b5", "\u0394": "\u2206"}


def _letters(ch):
    """(text, bold, italic) that a reader should get for this character."""
    if "\ufb00" <= ch <= "\ufb06":
        return unicodedata.normalize("NFKC", ch), False, False
    if "\U0001d400" <= ch <= "\U0001d7ff":
        name = unicodedata.name(ch, "")
        if not re.search("SCRIPT|FRAKTUR|DOUBLE-STRUCK|SANS-SERIF|MONOSPACE", name):
            return unicodedata.normalize("NFKC", ch), "BOLD" in name, "ITALIC" in name
    return ch, False, False


def _wrong_height(a, b, size, shift_a, shift_b) -> bool:
    """True if two neighbours of one word are written at heights that do not fit the page."""
    if max(a.size, b.size) > 1.7 * size:
        return False                                    # a large first letter hangs below its line
    rise = (b.origin[1] - a.origin[1]) / size
    if shift_a == shift_b:
        return abs(rise) > (0.25 if min(a.size, b.size) < 0.85 * max(a.size, b.size) else 0.45)
    return rise * (shift_b - shift_a) <= 0


@dataclass
class Result:
    problems: list[str] = field(default_factory=list)
    characters: int = 0           # visible characters in the PDF
    as_text: int = 0
    pictures: int = 0


def _structure(z, problems):
    """Check 7. Returns {name: parsed page} in reading order."""
    names = z.namelist()
    if names[:1] != ["mimetype"] or z.read("mimetype") != b"application/epub+zip" \
            or z.infolist()[0].compress_type != zipfile.ZIP_STORED:
        problems.append("the first entry must be an uncompressed mimetype")
    if len(names) != len(set(names)):
        problems.append("a file name is used twice")
    if z.testzip():
        problems.append(f"damaged file: {z.testzip()}")
    try:
        opf = ET.fromstring(z.read("OEBPS/book.opf"))
        ET.fromstring(z.read("META-INF/container.xml"))
    except (KeyError, ET.ParseError) as e:
        problems.append(f"package file: {e}")
        return {}
    items = {i.get("id"): i for i in opf.iter(OPF + "item")}
    files = {posixpath.join("OEBPS", i.get("href")) for i in items.values()}
    have = {n for n in names if n not in ("mimetype", "META-INF/container.xml", "OEBPS/book.opf")}
    problems += [f"listed but missing: {n}" for n in sorted(files - have)]
    problems += [f"present but not listed: {n}" for n in sorted(have - files)]
    if sum("nav" in (i.get("properties") or "") for i in items.values()) != 1:
        problems.append("there must be one navigation page")
    spine = [items[r.get("idref")] for r in opf.iter(OPF + "itemref") if r.get("idref") in items]
    pages = {}
    for n in sorted(have):
        if n.endswith((".xhtml", ".ncx")):
            try:
                tree = ET.fromstring(z.read(n))
            except ET.ParseError as e:
                problems.append(f"broken markup in {n}: {e}")
                continue
            for e in tree.iter():
                link = e.get("src") or e.get("href")
                if link and not re.match(r"https?://|mailto:", link, re.I) and posixpath.join("OEBPS", link.split("#")[0]) not in have:
                    problems.append(f"{n} points to a missing file: {link}")
                if e.tag == X + "img" and not e.get("alt"):
                    problems.append(f"{n} has a picture without a description")
            pages[n] = tree
    order = [posixpath.join("OEBPS", i.get("href")) for i in spine]
    ids = {n: {e.get("id") for e in t.iter()} for n, t in pages.items()}
    for n, tree in pages.items():
        for e in tree.iter():
            file, _, place = (e.get("href") or "").partition("#")
            target = posixpath.join("OEBPS", file)
            if place and target in ids and place not in ids[target]:
                problems.append(f"{n} points to a missing place: {file}#{place}")
    unread = {n for n in pages if n.endswith(".xhtml")} - set(order) - {"OEBPS/nav.xhtml"}
    problems += [f"not in the reading list: {n}" for n in sorted(unread)]
    return {n: pages[n] for n in order if n in pages}


def _stream(pages):
    """Every letter (text, bold, italic, shift) and picture in the EPUB, in reading order,
    the positions in that list that have a space in front, and the positions of underlined letters."""
    out, spaces, lined = [], set(), set()

    def walk(e, bold, italic, shift, under=False):
        if "wp-note" in (e.get("class") or ""):        # the program's own remarks
            return
        tag = e.tag.removeprefix(X)
        bold, italic, under = bold or tag == "b", italic or tag == "i", under or tag in ("u", "a")
        shift = {"sup": 1, "sub": -1}.get(tag, shift)
        if tag == "img":
            out.append(e.get("src"))
        add(under, e.text, bold, italic, shift)
        for child in e:
            walk(child, bold, italic, shift, under)
            add(under, child.tail, bold, italic, shift)

    def add(under, text, *style):
        for c in text or "":
            if c.isspace():
                spaces.add(len(out))
            else:
                if under:
                    lined.add(len(out))
                out.append((c, *style))

    for tree in pages.values():
        walk(tree.find(X + "body"), False, False, 0)
    return out, spaces, lined


def _expected(book, ledger, fresh, problems):
    """What the EPUB should contain, from a second reading of the PDF."""
    out, written, spaced, lined = [], {p.index: set() for p in book.pages}, {}, set()
    under = {p.index: p.under for p in book.pages}
    for number, item in enumerate(book.items + book.details + book.notes):
        placed = ledger["placed"].get(number)
        if isinstance(item, Pic):
            shown = [ledger["images"][n] for n in placed or ()]
            if not shown or shown[0]["box"] != item.box or any(union([s["box"], item.box]) != item.box or s["page"] != item.page for s in shown):
                problems.append(f"no picture of the {item.name} on page {item.page + 1}")
            out += placed or []
            continue
        if placed:                                       # this paragraph is picture text
            areas = [p for w in ledger["images"][placed[0]]["words"] for p in w]
            pieces = [(n, t, w.dropped if k == 0 else None) for w in item.words for k, (n, t) in enumerate(w.pieces)]
            for (n, t, dropped), (m, box, _) in zip(pieces, areas, strict=True):
                ids = [i for i in t.ids if i != dropped]
                if n != m or (ids and union([box, *[fresh[n][i].box for i in ids]]) != box):
                    problems.append(f"a word on page {n + 1} is cut in picture text")
                if dropped is not None:
                    _check_dropped(fresh[n], dropped, n, problems)
                written[n] |= {i for i in t.ids if i == dropped}
            out += placed
            continue
        inline = iter(ledger["inline"].get(number, []))
        last = None
        for w in item.words:
            for k, (n, t) in enumerate(w.pieces):
                if t.picture:
                    last = None
                    name = next(inline, None)
                    if name is None or ledger["images"][name]["box"] != t.picture or ledger["images"][name]["page"] != n:
                        problems.append(f"no picture of a word on page {n + 1}")
                    out.append(name)
                    continue
                shifts = [r.shift for r in t.runs for _ in r.text]
                at, before = 0, None
                for i in t.ids:
                    c = fresh[n][i]
                    text, bold, italic = _letters(c.text)
                    written[n].add(i)
                    if k == 0 and i == w.dropped:
                        _check_dropped(fresh[n], i, n, problems)
                    if at + len(text) > len(shifts):
                        problems.append(f"letters of a word on page {n + 1} are missing")
                        break
                    if before and _wrong_height(before[0], c, size=max(x.size for x in (fresh[n][j] for j in t.ids)), shift_a=before[1], shift_b=shifts[at]):
                        problems.append(f"'{before[0].text}{c.text}' on page {n + 1} is written at the wrong height")
                    before = c, shifts[at]
                    if last and last[0] == (n, i - 1) and abs(last[1].origin[1] - c.origin[1]) < 0.6 * c.size \
                            and c.origin[0] > last[1].origin[0]:       # neighbours on one line
                        gap = (c.box[0] - last[1].box[2]) / min(c.size, last[1].size)
                        level = abs(last[1].origin[1] - c.origin[1]) < 0.01 * c.size
                        clear = gap > 0.06 if level else c.box[0] - last[1].box[2] > 0.15 * max(c.size, last[1].size)
                        if c.space_before == 2 or c.space_before == 1 and clear:
                            spaced[len(out)] = True
                        elif c.space_before == 0 and gap < 0.25:       # maths leaves wide gaps
                            spaced[len(out)] = False
                    last = (n, i), c
                    if not (k == 0 and i == w.dropped):
                        for x in text:
                            shift = shifts[at]
                            if ledger["kind"] == "x4":
                                x, shift = ("TM", 1) if x == "\u2122" and not shift else (X4_SIGNS.get(x, x), shift)
                            if i in under[n]:
                                lined |= set(range(len(out), len(out) + len(x)))
                            out += [(y, bold or c.bold, italic or c.italic, shift) for y in x]
                    at += len(text)
    return out, written, spaced, lined


def _check_dropped(chars, i, page, problems):
    """Only a hyphen at the end of a line may be left out."""
    c, after = chars[i], chars[i + 1] if i + 1 < len(chars) else None
    same_line = after and abs(after.origin[1] - c.origin[1]) < 0.3 * c.size and 0 <= after.box[0] - c.box[2] < 0.3 * c.size
    if c.text not in "-\u2010\u00ad" or same_line:
        problems.append(f"'{c.text}' on page {page + 1} was left out")


def _say(x):
    return "nothing" if x is None else x if isinstance(x, str) else repr(x[0])


def read_again(doc, indexes) -> dict:
    """A second reading of the PDF's characters, by page. It must never be taken from the first one."""
    return {k: read_characters(doc, k)[0] for k in indexes if k < len(doc)}


def verify(path, book: Book, ledger, pdf, pages_wanted=None, fresh=None) -> Result:
    """`fresh` is the result of read_again, if another kind of this book needed it too."""
    r, src = Result(), Source(pdf)
    wanted = min(len(src.doc), pages_wanted or len(src.doc))
    if [p.index for p in book.pages] != list(range(wanted)):
        r.problems.append(f"the book has {len(book.pages)} pages, the PDF {wanted}")
        return r
    try:
        z = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile) as e:
        r.problems.append(f"cannot open the EPUB: {e}")
        return r
    with z:
        pages = _structure(z, r.problems)
        got, spaces, got_lined = _stream(pages)
        if fresh is None:
            fresh = read_again(src.doc, [p.index for p in book.pages])
        want, written, spaced, lined = _expected(book, ledger, fresh, r.problems)
        if got != want:
            k = next((k for k, (a, b) in enumerate(zip(got, want)) if a != b), min(len(got), len(want)))
            near = "".join(x if len(x) == 1 else "" for x in (w[0] for w in want[max(0, k - 25):k]))
            r.problems.append(f"the EPUB differs from the PDF after '{near}': expected {_say(want[k] if k < len(want) else None)}, "
                              f"found {_say(got[k] if k < len(got) else None)}")
        else:
            if lined - got_lined:
                r.problems.append(f"{len(lined - got_lined)} letters have lost their underline")
            wrong = [k for k, space in spaced.items() if space != (k in spaces)]
            if wrong:
                near = lambda k: "".join(("_" if j == k else "") + (w if isinstance(w, str) else w[0])
                                         for j, w in enumerate(want[max(0, k - 12):k + 12], max(0, k - 12)))
                r.problems.append(f"{len(wrong)} spaces between words differ, such as at '{near(wrong[0])}'")
        used, areas = {g for g in got if isinstance(g, str)}, {p.index: [] for p in book.pages}
        for name, recipe in ledger["images"].items():
            try:
                img = Image.open(io.BytesIO(z.read("OEBPS/" + name)))
                same = np.array_equal(np.asarray(img), np.asarray(make(src, recipe)))
            except (KeyError, OSError):
                same = False
            if not same or name not in used:
                r.problems.append(f"{name} {'is not shown' if same else 'does not match the page'}")
                continue
            r.pictures += 1
            places = [p for w in recipe["words"] for p in w] if recipe["how"] == "lines" else [(recipe["page"], recipe["box"])]
            for place in places:
                areas[place[0]].append(place[1])
    for p in book.pages:
        boxes = np.array(areas[p.index]).reshape(-1, 4)
        lost = []
        for old, c in zip(p.chars, fresh[p.index], strict=True):
            if not old.visible and not c.visible:
                continue
            r.characters += 1
            if c.id in written[p.index]:
                r.as_text += 1
                continue
            x = (max(c.box[0], 0) + min(c.box[2], p.width)) / 2       # the part that lies on the page
            y = (max(c.box[1], 0) + min(c.box[3], p.height)) / 2
            if not ((boxes[:, 0] <= x) & (x <= boxes[:, 2]) & (boxes[:, 1] <= y) & (y <= boxes[:, 3])).any():
                lost.append(c.text)
        if lost:
            r.problems.append(f"{len(lost)} characters of page {p.index + 1} are missing: {''.join(lost)[:60]}")
    return r
