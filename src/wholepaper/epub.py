"""Write the EPUB. `standard` suits most readers; `x4` suits the small Xteink X4 with CrossInk."""
from __future__ import annotations

import hashlib
import io
import re
import uuid
import zipfile
from dataclasses import replace
from datetime import datetime, timezone
from html import escape as html_escape
from itertools import groupby
from typing import NamedTuple

from .book import Book, Para, Pic
from .pictures import Source, make, strip_recipes, x4_recipes
from .text import PICTURE_PAD, clean, for_x4, union

# Characters that CrossInk's built-in fonts can show.
X4_BUILT_IN = [(0x20, 0x17F), (0x1A0, 0x1A1), (0x1AF, 0x1B0), (0x1C4, 0x21F), (0x300, 0x36F), (0x400, 0x4FF),
               (0x1EA0, 0x1EF9), (0x2000, 0x20CF), (0x2190, 0x22FF), (0xFB00, 0xFB06), (0x3BB, 0x3BB), (0x2113, 0x2113)]
GREEK = [(0x370, 0x3FF)]              # added by Literata, Gentium Book Plus and IBM Plex Serif
X4_PICTURES, X4_LETTERS = 12, 15000   # start a new file after this many, because memory is small

CSS = """body { line-height: 1.4; }
h1, h2, h3, h4, h5 { line-height: 1.2; text-align: left; }
p { margin: 0 0 0.7em 0; }
.li { margin-left: 1em; text-indent: -1em; }
.caption, .footnote, .small { font-size: 0.85em; }
.pic { margin: 0.8em 0; text-align: center; }
.pic img { max-width: 100%; height: auto; }
.wp-note { font-size: 0.8em; text-align: right; }
"""
WHAT = {"picture": "Figure", "chart": "Figure", "table": "Table", "formula": "Equation", "word": "Symbol",
        "page": "Page", "document_index": "Contents list"}
HEAD = '<?xml version="1.0" encoding="UTF-8"?>\n'


def escape(text, quote=True) -> str:
    """Markup-safe text, without the characters that XML forbids."""
    return html_escape(re.sub("[^\t\n\r -\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", "", text), quote)


class _Style(NamedTuple):
    text: str
    bold: bool = False
    italic: bool = False
    shift: int = 0
    under: bool = False
    link: str = ""


def _linked(runs) -> str:
    """Markup of neighbouring runs, with one link round those that share an address."""
    out = []
    for link, group in groupby(runs, key=lambda r: r.link):
        html = "".join(_markup(r) for r in group)
        if link and (text := html.rstrip(" ")):
            html = f'<a href="{escape(link)}">{text}</a>{html[len(text):]}'
        out.append(html)
    return "".join(out)


def _markup(run) -> str:
    text = run.text.rstrip(" ")
    after = run.text[len(text):]                # a space after styled text stays outside its tag
    if not text:
        return run.text
    s = escape(text, quote=False)
    s = f"<i>{s}</i>" if run.italic else s
    s = f"<b>{s}</b>" if run.bold else s
    s = f"<u>{s}</u>" if run.under and not run.link else s          # a reader underlines links itself
    return {0: s, 1: f"<sup>{s}</sup>", -1: f"<sub>{s}</sub>"}[run.shift] + after


class _Writer:
    def __init__(self, book, pdf, kind, greek, zipped):
        self.book, self.pdf, self.kind, self.src, self.zip = book, pdf, kind, Source(pdf), zipped
        self.shows = X4_BUILT_IN + (GREEK if greek else [])
        self.files, self.images = {}, {}       # text files by name; pictures go straight into the EPUB
        self.ledger = dict(kind=kind, images=self.images, placed={}, inline={})
        self.chars = {p.index: p.chars for p in book.pages}
        self.targets = set(book.jumps.values())
        self.under = {p.index: p.under for p in book.pages}

    def image(self, recipe, name) -> str:
        src = f"images/{len(self.images) + 1:04}-{name}.png"
        buf = io.BytesIO()
        make(self.src, recipe).save(buf, "PNG", compress_level=6)      # 9 takes five times as long and saves 3%
        self.zip.writestr("OEBPS/" + src, buf.getvalue(), zipfile.ZIP_STORED)
        self.images[src] = recipe
        return src

    def picture(self, number, pic: Pic) -> str:
        if self.kind == "x4":
            recipes = x4_recipes(pic.page, pic.box, pic.size)
        else:
            recipes = [dict(how="crop", page=pic.page, box=pic.box)]
        names = [self.image(r, pic.name) for r in recipes]
        self.ledger["placed"][number] = names
        alt = f"{WHAT.get(pic.name, 'Part')} from page {pic.page + 1}"
        wide = "" if self.kind == "x4" else f' style="width:{(pic.box[2] - pic.box[0]) / pic.size:.1f}em"'
        return "".join(f'<div class="pic"><img src="{n}" alt="{alt}"{wide}/></div>\n' for n in names)

    def fits_as_text(self, para) -> bool:
        if self.kind != "x4":
            return True
        for w in para.words:
            for _, t in w.pieces:
                if t.picture or any(
                        not any(a <= ord(c) <= b for a, b in self.shows) for r in t.runs for x in r.text for c in for_x4(x, r.shift)[0]):
                    return False
        return True

    def picture_text(self, number, para) -> str:
        words = []
        for w in para.words:
            pieces = []
            for k, (n, t) in enumerate(w.pieces):
                box = t.picture
                if not box:
                    x0, y0, x1, y1 = union([b for i in t.ids if not (k == 0 and i == w.dropped)
                                            for b in (self.chars[n][i].box, self.under[n].get(i)) if b])
                    box = x0 - PICTURE_PAD, y0 - PICTURE_PAD, x1 + PICTURE_PAD, y1 + PICTURE_PAD
                pieces.append((n, box, t.base))
            words.append(pieces)
        names = [self.image(r, "text") for r in strip_recipes(self.src, words, para.size)]
        self.ledger["placed"][number] = names
        return "".join(f'<div class="pic"><img src="{n}" alt="Text from page {para.page + 1}"/></div>\n' for n in names)

    def paragraph(self, number, para: Para) -> str:
        if not self.fits_as_text(para):
            return self.picture_text(number, para)
        flow, html = [], []                    # runs of one style, spaces included; then markup

        def flush():
            merged = []
            for r in flow:
                if merged and (r.text == " " or r[1:] == merged[-1][1:]):
                    merged[-1] = merged[-1]._replace(text=merged[-1].text + r.text)
                else:
                    merged.append(r)
            html.append(_linked(merged))
            flow.clear()

        for at, w in enumerate(para.words):
            if at:
                flow.append(_Style(" "))
            for k, (n, t) in enumerate(w.pieces):
                if t.picture:
                    name = self.image(dict(how="crop", page=n, box=t.picture), "word")
                    self.ledger["inline"].setdefault(number, []).append(name)
                    tall, drop = (t.picture[3] - t.picture[1]) / para.size, (t.picture[1] - t.base) / para.size
                    flush()
                    leads = {self.book.jumps.get((n, i)) for i in t.ids} - {None}
                    a, z = (f'<a href="wp:{leads.pop()}">', "</a>") if len(leads) == 1 else ("", "")
                    html.append(f'{a}<img src="{name}" alt="Symbol from page {n + 1}" '
                                f'style="height:{tall:.2f}em;vertical-align:{drop:.2f}em"/>{z}')
                    continue
                runs = list(t.runs)
                if k == 0 and w.dropped is not None:
                    last = runs[-1]
                    runs[-1] = replace(last, text=last.text[:-1])
                behind = iter([i for i in t.ids if not (k == 0 and i == w.dropped) for _ in clean(self.chars[n][i].text)[0]])
                for r in runs:
                    for c in r.text:
                        jump = self.book.jumps.get((n, next(behind)))
                        c, shift = for_x4(c, r.shift) if self.kind == "x4" else (c, r.shift)
                        flow.append(_Style(c, r.bold, r.italic, shift, r.under,
                                           f"wp:{jump}" if jump is not None else t.link if self.kind != "x4" else ""))
        flush()
        tag = f"h{min(6, para.level)}" if para.kind == "h" else "p"
        css = "" if para.kind in ("h", "p") else f' class="{para.kind}"'
        return f"<{tag}{css}>{''.join(html)}</{tag}>\n"


def _sections(w: _Writer):
    """[(heading or None, heading level, html)], {PDF page: number of the section where it starts}, and {item that a link leads to: its section}"""
    book, limit = w.book, w.kind == "x4"
    out, number, begins, where = [["", 0, []]], 0, {}, {}

    def new(title, level):
        if out[-1][2]:
            out.append([title, level, []])
        else:
            out[-1][:2] = title, level

    def put(items, small=False):
        nonlocal number
        for i in items:
            if isinstance(i, Para) and i.kind == "h" and i.level <= (3 if limit else 2):
                new(i.text().replace("\ufffc", "").strip(), i.level)
            elif limit and (sum(h.count("<img") for h in out[-1][2]) >= X4_PICTURES
                            or sum(map(len, out[-1][2])) > X4_LETTERS):
                new("", 0)
            html = w.picture(number, i) if isinstance(i, Pic) else w.paragraph(number, i)
            if small:
                html = html.replace("<p>", '<p class="small">')
            named = number in w.targets            # something in the book leads here
            if named:
                where[number] = len(out) - 1
                html = re.sub(r"^<(\w+)", rf'<\1 id="i{number}"', html)
            if not small:                          # the first thing of each PDF page gets a name, so a page can be found
                new_pages = sorted(({i.page} if isinstance(i, Pic) else {n for q in i.words for n, _ in q.pieces}) - set(begins))
                begins.update(dict.fromkeys(new_pages, len(out) - 1))
                html = "".join(f'<div id="page{n + 1}"></div>' for n in (new_pages if named else new_pages[:-1])) + (
                    re.sub(r"^<(\w+)", rf'<\1 id="page{new_pages[-1] + 1}"', html) if new_pages and not named else html)
            out[-1][2].append(html)
            number += 1

    put(book.items)
    for title, items, note in (
            ("Publication details", book.details, "Lines from above the title or from the edges of the first page."),
            ("Conversion notes", book.notes, "Running headers, footers and page numbers, moved here from the pages.")):
        if items:
            new(title, 2)
            out[-1][2].append(f'<h2 class="wp-note-title">{title}</h2>\n' + (f'<p class="wp-note">{note}</p>\n' if note else ""))
            put(items, small=True)
    remarks = []
    if book.hyphens:
        remarks.append(f'Hyphens removed at line ends: {", ".join(book.hyphens)}')
    if book.unsure:
        fonts = ", ".join(f"{f or 'no name'} ({n} letters)" for f, n in book.unsure.items())
        remarks.append(f"The PDF does not say whether these fonts are bold or italic, so longer text in them is shown plain: {fonts}")
    broken = [str(p.index + 1) for p in book.pages if p.broken]
    if broken:
        remarks.append(f"The PDF contains images that are damaged and cannot be drawn, on page {', '.join(broken)}")
    shaded = [str(p.index + 1) for p in book.pages if p.shading]
    if shaded:
        remarks.append(f"Shading or a frame round text is not shown, on page {', '.join(shaded)}")
    remarks += [f"Comment on page {p.index + 1}: {c}" for p in book.pages for c in p.comments]
    if remarks:
        if not book.notes:
            new("Conversion notes", 2)
            out[-1][2].append('<h2 class="wp-note-title">Conversion notes</h2>\n')
        out[-1][2] += [f'<p class="wp-note">{escape(r)}</p>\n' for r in remarks]
    if limit:
        for s in out:
            pictures = sum(h.count("<img") for h in s[2])
            if pictures:
                s[2].append(f'<p class="wp-note">Pictures in this part: {pictures}</p>\n')
    return out, begins, where


def identifier(pdf, kind) -> str:
    """The same PDF always gives the same identifier, so a new conversion can replace the old one."""
    with open(pdf, "rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    return f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_URL, 'wholepaper:' + kind + digest)}"


def write_epub(book: Book, pdf, path, kind="standard", greek=False, language="en") -> dict:
    """Write the file and return the ledger: what each picture shows and where it was put."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", "application/epub+zip", zipfile.ZIP_STORED)
        return _write(_Writer(book, pdf, kind, greek, z), language)


def _write(w: _Writer, language):
    book = w.book
    sections, begins, where = _sections(w)
    title, lang = escape(book.title), escape(language)
    uid = identifier(w.pdf, w.kind)
    names = [f"part{k + 1:03}.xhtml" for k in range(len(sections))]
    space = 'xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"'
    lead = lambda m: f'<a href="{names[where[int(m[1])]]}#i{m[1]}">'
    for name, (head, _, html) in zip(names, sections):
        html = [re.sub(r'<a href="wp:(\d+)">', lead, h) for h in html]
        w.files[name] = (f'{HEAD}<!DOCTYPE html>\n<html {space} xml:lang="{lang}" lang="{lang}"><head><title>{escape(head) or title}</title>'
                         f'<link rel="stylesheet" type="text/css" href="style.css"/></head>\n<body>\n{"".join(html)}</body></html>').encode()
    listed = [(n, h or book.title) for k, (n, (h, _, _)) in enumerate(zip(names, sections)) if h or k == 0]
    toc = "".join(f'<li><a href="{n}">{escape(h)}</a></li>' for n, h in listed)
    places = "".join(f'<li><a href="{names[s]}#page{n + 1}">{n + 1}</a></li>' for n, s in sorted(begins.items())) or f'<li><a href="{names[0]}">1</a></li>'
    w.files["nav.xhtml"] = (f'{HEAD}<!DOCTYPE html>\n<html {space} xml:lang="{lang}" lang="{lang}"><head><title>Contents</title></head>'
                            f'<body><nav epub:type="toc" id="toc"><h1>Contents</h1><ol>{toc}</ol></nav>'
                            f'<nav epub:type="page-list" id="pages" hidden="hidden"><h1>Pages of the PDF</h1><ol>{places}</ol></nav></body></html>').encode()
    points = "".join(f'<navPoint id="n{k}" playOrder="{k}"><navLabel><text>{escape(h)}</text></navLabel><content src="{n}"/></navPoint>'
                     for k, (n, h) in enumerate(listed, 1))
    w.files["toc.ncx"] = (f'{HEAD}<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1"><head><meta name="dtb:uid" '
                          f'content="{uid}"/></head><docTitle><text>{title}</text></docTitle><navMap>{points}</navMap></ncx>').encode()
    w.files["style.css"] = CSS.encode()
    kinds = {"xhtml": "application/xhtml+xml", "png": "image/png", "css": "text/css", "ncx": "application/x-dtbncx+xml"}
    listing = [*w.files, *w.images]
    ids = {n: "f" + str(k) for k, n in enumerate(listing)}
    manifest = "".join(f'<item id="{ids[n]}" href="{n}" media-type="{kinds[n.rsplit(".", 1)[1]]}"'
                       f'{" properties=" + chr(34) + "nav" + chr(34) if n == "nav.xhtml" else ""}/>' for n in listing)
    spine = "".join(f'<itemref idref="{ids[n]}"/>' for n in names)
    author = f"<dc:creator>{escape(book.authors)}</dc:creator>" if book.authors else ""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    opf = (f'{HEAD}<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id"><metadata '
           f'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="id">{uid}</dc:identifier><dc:title>{title}</dc:title>'
           f'{author}<dc:language>{lang}</dc:language><meta property="dcterms:modified">{now}</meta></metadata>'
           f'<manifest>{manifest}</manifest><spine toc="{ids["toc.ncx"]}">{spine}</spine></package>').encode()
    container = (HEAD + '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile '
                 'full-path="OEBPS/book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>').encode()
    w.zip.writestr("META-INF/container.xml", container)
    w.zip.writestr("OEBPS/book.opf", opf)
    for n, data in w.files.items():
        w.zip.writestr("OEBPS/" + n, data)
    return w.ledger
