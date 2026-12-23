"""Join pages into one book: reading order, paragraphs, headings, running headers."""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from .checks import is_furniture
from .inventory import Box
from .jumps import find_jumps
from .order import reading_order
from .pages import PageData, unsure_letters
from .text import Token

HEADINGS = {"section_header", "title"}
KINDS = {"list_item": "li", "caption": "caption", "footnote": "footnote"}
FLOATS = {"picture", "chart", "table", "page_header", "sideways"}      # may interrupt a sentence that runs on
ENDS = tuple(".!?:;")
CLOSERS = "\"'”’)]"


@dataclass
class Word:
    """Usually one token. Two when a word was split over a line, column or page."""
    pieces: list[tuple[int, Token]]
    dropped: int | None = None        # id of the line-end hyphen left out, on the first piece's page

    def text(self) -> str:
        out = []
        for k, (_, t) in enumerate(self.pieces):
            s = "\ufffc" if t.picture else "".join(r.text for r in t.runs)
            out.append(s[:-1] if k == 0 and self.dropped is not None else s)
        return "".join(out)


@dataclass
class Para:
    kind: str                         # p, h, li, caption or footnote
    words: list[Word]
    page: int
    box: Box
    size: float
    level: int = 0

    def text(self) -> str:
        return " ".join(w.text() for w in self.words)


@dataclass
class Pic:
    name: str
    page: int
    box: Box
    size: float = 10.0                # letter size of the text around it


@dataclass
class Book:
    title: str
    authors: str
    items: list
    details: list = field(default_factory=list)     # first-page notes such as received dates
    notes: list = field(default_factory=list)       # running headers, footers, page numbers
    hyphens: list[str] = field(default_factory=list)
    unsure: dict[str, int] = field(default_factory=dict)      # letters in fonts of unknown style
    pages: list[PageData] = field(default_factory=list)
    jumps: dict = field(default_factory=dict)       # letters that lead to another item of the book, see jumps.py

    def paras(self):
        return [i for i in self.items + self.details + self.notes if isinstance(i, Para)]

    def pics(self):
        """Every picture, including those inside a line of text."""
        inline = [Pic("word", n, t.picture, p.size) for p in self.paras() for w in p.words for n, t in w.pieces if t.picture]
        return [i for i in self.items + self.details + self.notes if isinstance(i, Pic)] + inline


def plain(tokens) -> str:
    return " ".join("".join(r.text for r in t.runs) for t in tokens)


LABEL = re.compile(r"(figure|fig\.?|table|scheme|chart|box)\s*[\dIVX]+[a-z]?\s*[.:|]?", re.I)
ADDRESS_PART = re.compile(r"doi:|https?:|www\.|10\.\d{4,}/", re.I)
ADDRESS = re.compile(r"(doi:|https?:|www\.|10\.\d{4,}/)\S*[/._:=?&-]$", re.I)


NUMBERED = re.compile(r"^[A-Z]?(\d{1,4})(?=\s|$)|(?:^|\s)[A-Z]?(\d{1,4})$")


def _counted(pages):
    """{(page, block number)} of lines at the edge of the page with a number that counts the pages, and what stands beside them."""
    found, votes = [], {}
    sizes = sorted(b.size for p in pages for b in p.texts for _ in b.tokens)
    usual = sizes[len(sizes) // 2] if sizes else 10.0
    for p in pages:
        for k, b in enumerate(p.texts):
            top, bottom = b.box[1] > 0.86 * p.height, b.box[3] < 0.14 * p.height
            others = [o.box for j, o in enumerate(p.texts) if j != k and not (o.box[1] < b.box[3] and o.box[3] > b.box[1])]
            if not (top or bottom) or any(o[3] > b.box[3] if top else o[1] < b.box[1] for o in others):
                continue                                 # not the outermost line
            m = NUMBERED.search(plain(b.tokens))
            if b.name == "footnote" or b.tokens[0].runs and b.tokens[0].runs[0].shift > 0:
                continue                                 # notes 1, 2, 3 at the foot of three pages count like pages
            if m and len(b.tokens) < 25 and b.name not in HEADINGS and not LABEL.match(plain(b.tokens)) and b.size < 1.1 * usual:
                off = int(m[1] or m[2]) - p.index
                found.append((p, k, b, off))
                votes.setdefault(off, set()).add(p.index)
    out = set()
    for p, k, b, off in found:
        if len(votes[off]) >= 3:
            out.add((p.index, k))
            for j, o in enumerate(p.texts):              # the authors or the journal on the same line, but not a line of the text
                if (o.name in ("page_header", "page_footer") or abs(o.size - usual) > 0.6 or b.box[1] > p.height / 2) and o.box[3] - o.box[1] < 2 * b.size and abs(o.box[1] + o.box[3] - b.box[1] - b.box[3]) < b.size:
                    out.add((p.index, j))
    return out


def _furniture(pages):
    """{(page, block number)} of running headers, footers and page numbers."""
    shape = lambda b: re.sub(r"\d+", "#", plain(b.tokens))
    seen = Counter((shape(b), b.box[1] > p.height / 2) for p in pages for b in p.texts)
    out = _counted(pages)
    for p in pages:
        for k, b in enumerate(p.texts):
            if LABEL.match(plain(b.tokens)):             # "Table 2" at the top of a page is not a running header
                continue
            others = [o.box for j, o in enumerate(p.texts) if j != k
                      and not (o.box[1] < b.box[3] and o.box[3] > b.box[1])       # not on the same line
                      and o.name not in ("page_header", "page_footer")]
            if is_furniture(plain(b.tokens), b.box, others, seen[shape(b), b.box[1] > p.height / 2], p.height, b.size):
                out.add((p.index, k))
    return out


def _split(block, page):
    """Paragraphs inside one text block, found by an indented line after a full stop."""
    tokens = block.tokens
    starts = [k for k, t in enumerate(tokens) if t.first]
    left = min(tokens[k].left for k in starts)
    indented = lambda k: 0.8 * block.size < tokens[k].left - left < 4 * block.size
    hanging = len(starts) > 1 and not indented(starts[0]) and 2 * sum(map(indented, starts[1:])) >= len(starts) - 1 \
        and (len(starts) > 3 or not plain([tokens[starts[1]]])[:1].isupper() or bool(ENTRY.match(plain(tokens))))     # a reference: later lines stand further in
    cuts = [0]
    for k in starts[1:]:
        before = plain([tokens[k - 1]]).rstrip(CLOSERS)
        if indented(k) != hanging and (before.endswith(ENDS[:4]) or hanging and ENTRY.match(plain(tokens[k:k + 8]))):
            cuts.append(k)
    kind = "h" if block.name in HEADINGS else KINDS.get(block.name, "p")
    if kind == "h" and NOT_HEADING.match(plain(tokens)):
        kind = "p"
    if kind != "p" and not hanging:
        cuts = [0]
    if kind == "p" and page == 0 and SIDE_NOTE.match(plain(tokens)):
        kind = "footnote"
    return [Para(kind, [Word([(page, t)]) for t in tokens[a:b]], page, block.box, block.size)
            for a, b in zip(cuts, cuts[1:] + [len(tokens)])]


NOT_HEADING = re.compile(r"(algorithm|step)\s*\d|.{1,40}\d\s?:$", re.I)
SIDE_NOTE = re.compile(r"\u00a9|\S+@\S+\.\w+|e-?mail\b|available online|received\b.{0,40}\d|corresponding author|\*\s*corresponding", re.I)
ENTRY = re.compile(r"\[\d+\]|\d+\.\s|[A-Z][\w\u2019'-]+,? (?:[A-Z]\.?[-,]?\s?)+(?:[,.(&]|and\b)")        # how a reference begins


PARTICLES = re.compile(r"^((van|von|de|der|den|del|di|da|la|le|ten|ter)\s)+")


def _runs_on(a: Para, b: Para) -> bool:
    """True if paragraph b carries on the unfinished sentence of paragraph a."""
    if a.kind not in ("p", "li") or b.kind not in ("p", "li"):
        return False
    end, start = a.words[-1].text().rstrip(CLOSERS), b.words[0].text()
    if end.endswith(ENDS):
        return False
    if abs(a.size - b.size) >= 0.6:
        return False
    if a.kind == b.kind == "li" and ENTRY.match(PARTICLES.sub("", b.text())) or re.match(r"key\s?words", a.text(), re.I):
        return False
    moved = b.page != a.page or b.box[3] > a.box[3] or b.box[0] > a.box[2] - 5        # next column or page
    return start[:1].islower() or end.endswith("-") or moved and a.kind == b.kind == "p" and not ENTRY.match(b.text())


def _join(items):
    out = []
    for item in items:
        if isinstance(item, Para) and item.kind == "h" and LABEL.fullmatch(item.text()):
            item.kind = "caption"                       # a label such as "FIGURE 4" on its own line
        before = out[-1] if out else None
        if isinstance(item, Para) and item.kind in ("caption", "p") and isinstance(before, Para) \
                and before.kind == "caption" and before.page == item.page and LABEL.fullmatch(before.text()):
            before.words += item.words
            continue
        if isinstance(item, Para) and item.kind in ("p", "li"):
            k = len(out) - 1
            while k >= 0 and (out[k].name in FLOATS or out[k].name == "rescue" and (out[k].page != item.page or item.words[0].text()[:1].islower())
                              if isinstance(out[k], Pic) else out[k].kind in ("caption", "footnote")):
                k -= 1
            if k >= 0 and isinstance(out[k], Para) and _runs_on(out[k], item):
                a = out[k]
                a.words += item.words
                a.page, a.box = item.page, item.box         # where it now ends
                continue
        out.append(item)
    return out


def _hyphens(paras, log):
    split = lambda w: w.pieces[-1][1].last and w.text().endswith(("-", "\u00ad", "\u2010"))
    known = Counter(re.sub(r"^\W+|\W+$", "", w.text()).lower() for p in paras for before, w in zip([None] + p.words, p.words)
                    if not w.pieces[-1][1].last and not (before and split(before)))        # whole words only
    for p in paras:
        k = 0
        while k < len(p.words) - 1:
            a, b = p.words[k], p.words[k + 1]
            token = a.pieces[-1][1]
            s, t = a.text(), b.text()
            if token.last and re.search(r"\w[-\u00ad\u2010]$", s) and t[:1].isalnum() and not b.pieces[0][1].picture:
                whole = re.sub(r"^\W+|\W+$", "", s + t).lower()
                joined = re.sub(r"^\W+|\W+$", "", s[:-1] + t).lower()
                first = re.sub(r"^\W+", "", s[:-1])
                keep = ADDRESS_PART.search(s) or not known[joined] and (
                    len(t) > 3 and known[re.sub(r"\W+$", "", t).lower()] or             # "plane-stress": a word of its own
                    not (t[0].islower() and s[-2].isalpha()) or known[whole] or "-" in first or first.isupper()
                    or len(first) == 1 or not first.isascii()            # t-test, \u03b1-helix
                    or first.lower() in ("well", "self")
                    or known[first.lower()])                             # perhaps two words: keep it
                word = Word(a.pieces + b.pieces)
                if not keep and len(a.pieces) == 1:
                    word.dropped = token.ids[-1]
                    log.append(re.sub(r"^\W+|\W+$", "", s + t))
                p.words[k:k + 2] = [word]
            elif token.last and ADDRESS.search(s) and (t[:1].islower() or t[:1].isdigit()):
                p.words[k:k + 2] = [Word(a.pieces + b.pieces, a.dropped)]
            else:
                k += 1


BANNER = re.compile(r"home\s?page|contents lists available|locate/|sciencedirect", re.I)


def _title(meta, items):
    title = (meta.get("Title") or "").strip()
    try:
        title = title.encode("cp1252").decode("utf8")          # stored in the wrong code: "\u00e2\u20ac\u00af" for a thin space
    except UnicodeError:
        pass
    if len(title.split(" | ")[0]) > 15:                        # "... | Journal | Vol. 3"
        title = title.split(" | ")[0].strip()
    if len(title) > 8 and not re.search(r"\.(docx?|indd|pdf|tex|dvi|qxd)$|^(untitled|microsoft|pii|doi)|^(unbekannt|unknown|no title|sans titre|sin t.tulo)\W*$", title, re.I):
        return title
    first = [i for i in items if isinstance(i, Para) and i.page == 0 and i.kind in ("h", "p")]
    if not first:
        return "Untitled paper"
    short = lambda i: len(i.words) < 12
    journal = {id(a) for a, b in zip(first, first[1:]) if short(b) and re.search(r"journal home\s?page|locate/", b.text(), re.I)} | {
        id(a) for a in first if short(a) and BANNER.search(a.text()) or re.match(r"(international |european )?journal of\b", a.text(), re.I)}
    first = [i for i in first if id(i) not in journal] or first
    best = max((i for i in first), key=lambda i: (round(i.size, 1), i.kind == "h", i.box[3]))
    text = best.text().replace("\ufffc", "").strip()
    if len(text) > 300:                                  # a page without a title: its first words will do
        text = text[:80].rsplit(" ", 1)[0] + "…"
    return text or "Untitled paper"


def _title_first(items, title):
    """What stands before the title on the first page (journal banner, side panel) moves to the details."""
    same = lambda s: re.sub(r"\W+", "", s).lower()[:40]
    at = next((k for k, i in enumerate(items) if isinstance(i, Para) and i.page == 0 and same(i.text()) == same(title)), 0)
    count = lambda part: sum(len(i.words) for i in part if isinstance(i, Para))
    first_page = [i for i in items if i.page == 0]
    sizes = sorted(i.size for i in first_page if isinstance(i, Para) for _ in i.words)
    if not at or items[at].size < 1.15 * sizes[len(sizes) // 2] or count(items[:at]) > 0.45 * count(first_page):
        return items, []
    return items[at:], items[:at]


def _stamps(pages) -> set[tuple[int, int]]:
    """(page, number) of pictures that stand at the same place in the margin of three pages or more: logos, download stamps."""
    seen = {}
    for p in pages:
        for k, c in enumerate(p.crops):
            x0, y0, x1, y1 = c.box
            if y0 > 0.88 * p.height or y1 < 0.12 * p.height or x0 > 0.92 * p.width or x1 < 0.08 * p.width:
                seen.setdefault(tuple(round(v / 2) for v in c.box), set()).add((p.index, k))
    return {one for same in seen.values() if len(same) >= 3 for one in same}


def _small_print(body, size, height):
    """On the first page, a few lines in smaller type at the foot of a column are notes, such as the authors' addresses."""
    paras = [q for _, group in body for q in group if isinstance(q, Para)]
    for q in paras:
        if q.kind == "p" and q.size < size - 0.7 and q.box[3] < 0.5 * height and q.box[3] - q.box[1] < 0.12 * height and not any(
                o.size >= size - 0.7 and o.box[3] < q.box[3] and o.box[0] < q.box[2] and o.box[2] > q.box[0] for o in paras) \
                and any(o.size >= size - 0.7 and o.box[1] > q.box[1] and o.box[0] < q.box[2] and o.box[2] > q.box[0] for o in paras):
            q.kind = "footnote"


def make_book(pages: list[PageData], meta=None, title=None, authors=None) -> Book:
    meta = meta or {}
    margins, stamps = _furniture(pages), _stamps(pages)
    items, details, notes, rules = [], [], [], []
    for p in pages:
        body = []
        for k, b in enumerate(p.texts):
            paras = _split(b, p.index)
            if (p.index, k) in margins:
                notes.append((b, paras))
            elif p.index == 0 and b.name in ("page_header", "page_footer"):
                details += paras
            else:
                body.append((b.box, paras))
        near = sorted(b.size for b in p.texts for _ in b.tokens)
        size = near[len(near) // 2] if near else 10.0
        if p.index == 0:
            _small_print(body, size, p.height)
        for k, c in enumerate(p.crops):
            pic = Pic(c.name, p.index, c.box, size)
            edge = c.box[1] > 0.86 * p.height or c.box[3] < 0.14 * p.height
            if c.name in ("rescue", "rule") and edge and c.box[3] - c.box[1] < 14 and c.box[2] - c.box[0] > 10 * (c.box[3] - c.box[1]):
                rules.append(pic)                        # the line under a running header
            elif (p.index, k) in stamps:
                rules.append(pic)
            else:
                body.append((c.box, [pic]))
        within = lambda c, a: a[0] <= (c.box[0] + c.box[2]) / 2 <= a[2] and a[1] <= (c.box[1] + c.box[3]) / 2 <= a[3]
        starts = [min((i for w in q[0].words for _, t in w.pieces for i in t.ids) if isinstance(q[0], Para)
                      else (c.id for c in p.chars if c.visible and within(c, box)), default=None) for box, q in body]
        for k in reading_order([box for box, _ in body], starts):
            items += body[k][1]
    lines = {}                                          # one line of notes for each page
    for b, paras in sorted(notes, key=lambda n: (n[1][0].page, -n[0].box[3], n[0].box[0])):
        for q in paras:
            lines.setdefault(q.page, q)
            if lines[q.page] is not q:
                lines[q.page].words += q.words
    notes = list(lines.values()) + rules
    items, front = _title_first(items, title or _title(meta, items))
    details = front + details
    items = _join(items)
    book = Book("", authors or (meta.get("Author") or "").strip(), items, details, notes, pages=pages)
    _hyphens(book.paras(), book.hyphens)
    for p in pages:
        for font, count in unsure_letters(p.chars).items():
            book.unsure[font] = book.unsure.get(font, 0) + count
    book.title = title or _title(meta, items)
    for i in details:
        if isinstance(i, Para) and i.kind == "h":
            i.level = 4
    for i in items:
        if isinstance(i, Para) and i.kind == "h":
            number = re.match(r"(\d+(?:\.\d+)*)\.?\s", i.text())
            i.level = 1 if i.text() == book.title else min(5, 2 + number[1].count(".")) if number else 2
    book.jumps = find_jumps(book)
    return book
