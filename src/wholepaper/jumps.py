"""Find where a citation or a mention such as "Fig. 2" leads, so that a reader can jump there.

Two sources are used: the words themselves, compared with the reference list and the captions, and the links
that many PDFs already contain. A wrong link is worse than none, so nothing is linked if two targets are possible.
"""
from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from itertools import groupby

from .checks import inside
from .text import clean

LIST_HEADING = re.compile(r"\W*(?:[\dIVX]+[.:]?\s+)?(?:references?(?: and notes| cited)?|bibliography|literature(?: cited)?|works cited|reference list|notes and references)\W*", re.I)
ENTRY_NUMBER = re.compile(r"\W{0,2}(\d{1,4})[\].:)]*(?=\s|$)")
YEAR = r"(?:1[6-9]|20)\d\d[a-z]?(?![\d-])"
NAME = r"(?:(?:[Vv]an|[Vv]on|[Dd]e|[Dd]er|[Dd]en|[Dd]el|[Dd]i|[Dd]u|[Dd]a|[Ll]a|[Ll]e|[Tt]en|[Tt]er)\s+){0,3}(?<!\w)[^\W\d_a-z][\w\u2019'\u2010\u00b4\u00a8-]{0,40}(?<=[a-z\u00df-\u00ff\u00b4\u00a8])(?![\w\u2019\u00b4\u00a8-])"      # limits keep a hostile file from taking forever
CITED = re.compile(rf"({NAME})(\s+et\s+al\.?|(?:,\s+{NAME}){{0,12}},?\s+(?:and|&)\s+{NAME})?(?:[\u2019']s?)?\s*,?\s*[(\[]?({YEAR})((?:\s*(?:,|;|and|&)\s*(?:{YEAR}|[a-z](?!\w)))*)")
BRACKETS = re.compile(r"\[([^\[\]]{1,80})\]")
NUMBERS = re.compile(r"\s*\d{1,4}(?:\s*[,;\u2013\u2014\u2212-]\s*\d{1,4})*\s*")
_ITEM = r"[A-Z]?\.?\d+(?:[.\u2010-]\d+)*[a-zA-Z]?(?![\w%])"
ITEM = rf"(?:\({_ITEM}\)|{_ITEM})(?:\s?\([a-z](?:[,\u2013-]\s?[a-z])*\))?"
MENTION = re.compile(rf"\b(Fig(?:ure)?s?|FIG(?:URE)?S?|Tables?|TABLES?|Tabs?|Schemes?|Algorithms?|Box(?:es)?|Eqs?|Eqns?|Equations?|Sections?|Sects?|Secs?|Appendix|Appendices)"
                     rf"(?:\.\s*|\s+)({ITEM}(?:\s*(?:,\s*and|,|and|&|\u2013|to|-)\s*{ITEM})*|[A-Z](?![\w.]))")
ELSEWHERE = re.compile(r"\s*(?:,\s*)?(?:of|in|from)\s+(?:the\s+)?(?:Refs?\b|\[|[A-Z]\w+(?:\s+et\s+al|\s+and\s+[A-Z]\w+|\s*\(\d{4}|\s*\[))")
LABEL = re.compile(r"\W*(fig(?:ure)?|table|tab|scheme|algorithm|box)\b\.?\s*([A-Z]?\.?\d+(?:[.\u2010-]\d+)*|[IVX]+)(?![\w])\s*([.:|\u2013\u2014]?)", re.I)
SECTION = re.compile(r"\s*(?:(Appendix)\s+([A-Z])\b|(\d+(?:\.\d+)*|[A-Z]\.\d+(?:\.\d+)*)\.?\s+\S)", re.I)
EQUATION = re.compile(r"[(\u00f0]([A-Z]?[.:\ufffd]?\d+(?:[.:\ufffd\u2010-]\d+)*[a-z]?)[)\u00de]")     # some fonts store ( . ) as other signs
SUPPLEMENT = re.compile(r"\b(S\d+)[A-Z]?\s+(Fig|Table|Text|File|Data|Dataset|Movie|Video|Appendix)\b")
SPACED = re.compile(r"(?<=\b\w) (?=\w\b)")
MONTHS = "january february march april may june july august september october november december".split()
FAR = 40.0           # points between the place a PDF link names and the thing it means
NUMBER = re.compile(r"[A-Z]?\.?\d+(?:[.\u2010-]\d+)*[a-zA-Z]?")


def _kind(word: str) -> str:
    w = word.lower()
    return next((k for k in ("fig", "tab", "scheme", "algorithm", "box", "eq", "sec", "app") if w.startswith(k)), w)


def _plain(s: str) -> str:
    s = s.replace("\u00f8", "o").replace("\u00d8", "O").replace("\u0142", "l").replace("\u0141", "L").replace("\u00b4", "").replace("\u00a8", "")
    return re.sub(r"[^a-z]", "", unicodedata.normalize("NFKD", s).lower())


def _key(number: str) -> str:
    return re.sub(r"[:\ufffd]", ".", number.strip("(). ").replace("\u2010", "-")).upper()


def _lines(chars):
    """The characters of each printed line, in the order of the PDF."""
    out = []
    for c in chars:
        if out and abs(c.origin[1] - out[-1][-1].origin[1]) < 0.6 * max(c.size, out[-1][-1].size):
            out[-1].append(c)
        else:
            out.append([c])
    return out


@dataclass
class _Text:
    """The letters of one paragraph, and the character of the PDF behind each."""
    text: str = ""
    ids: list = field(default_factory=list)            # (page, character number) or None for a space


def _spell(para, pages) -> _Text:
    out, parts = _Text(), []
    for at, w in enumerate(para.words):
        if at:
            parts.append(" ")
            out.ids.append(None)
        for k, (n, t) in enumerate(w.pieces):
            for i in t.ids:
                if k == 0 and i == w.dropped:
                    continue
                for c in clean(pages[n].chars[i].text)[0]:
                    parts.append(c)
                    out.ids.append((n, i))
    out.text = "".join(parts)
    return out


def _start(item, pages):
    """(page, left, top) of the first letters of a paragraph or of a picture."""
    if not hasattr(item, "words"):
        return item.page, item.box[0], item.box[3]
    n, first = item.words[0].pieces[0]
    boxes = [pages[n].chars[i].box for i in first.ids] or [first.picture]      # a drawn mark has no letters
    return n, min(b[0] for b in boxes), max(b[3] for b in boxes)


class _Index:
    """Everything in the book that can be a target."""

    def __init__(self, items, pages):
        self.items, self.pages = items, pages
        self.texts = {k: _spell(i, pages) for k, i in enumerate(items) if hasattr(i, "words")}
        self.starts = defaultdict(list)
        for k, i in enumerate(items):
            page, left, top = _start(i, pages)
            self.starts[page].append((k, left, top))
        self.things = defaultdict(set)                 # (kind, number) -> items
        self.entries = self._references()
        self._captions()
        self._equations()
        self._sections()

    def _references(self) -> list[int]:
        heads = [k for k, i in enumerate(self.items) if k in self.texts and len(self.texts[k].text) < 40 and LIST_HEADING.fullmatch(SPACED.sub("", self.texts[k].text))]
        out = []
        for head in heads[-1:]:
            for k in range(head + 1, len(self.items)):
                if k not in self.texts:
                    continue
                if self.items[k].kind == "h" and not re.search(YEAR, self.texts[k].text) and not ENTRY_NUMBER.match(self.texts[k].text):
                    break
                if self.items[k].kind != "caption":
                    out.append(k)
        numbers = {k: int(m[1]) for k in out if (m := ENTRY_NUMBER.match(self.texts[k].text)) and int(m[1]) < 1500}
        self.numbered = len(numbers) >= max(2, 0.5 * len(out))
        self.people = {}                               # item -> how many surnames stand before the year
        self.names = {}                                # item -> words of the first author's name
        self.authors = defaultdict(list)               # year -> [(item, words of the first author's name, start of the entry)]
        for k in out:
            text = self.texts[k].text
            if self.numbered and k in numbers:
                self.things["ref", str(numbers[k])].add(k)
                text = text[ENTRY_NUMBER.match(text).end():]
            year = re.search(rf"(?<![\d.:/-]){YEAR}", text)
            if year:
                before = text[:year.start()]
                first = re.split(r"[,;]|\s(?:and|&)\s|\(", before.strip(" ,;"))
                names = {_plain(w) for part in first[:2] for w in part.split() if not re.fullmatch(r"(?:[A-Z]\.?-?){1,3}", w)} - {""}
                self.names[k] = {n for n in names if len(n) > 1}
                self.people[k] = sum(bool(re.fullmatch(rf"\s*{NAME}(?:\s+[A-Z]{{1,3}})?\s*", p)) for p in re.split(r"[,;&.]|\sand\s", before))
                self.authors[year[0]].append((k, self.names[k], {_plain(w) for w in re.split(r"[\s,;]+", before)}))
        return out

    def _captions(self):
        listed = set(self.entries)
        for k, t in self.texts.items():
            if k in listed:
                continue
            m, extra = LABEL.match(t.text), SUPPLEMENT.match(t.text)
            beside = any(0 <= j < len(self.items) and j not in self.texts for j in (k - 1, k + 1))
            if m and (self.items[k].kind == "caption" or m[3] or beside and not re.match(r"[a-z(]", t.text[m.end():])):
                key = _kind(m[1]), _key(m[2])
            elif extra and re.match(r"\s*[.:|]", t.text[extra.end():]):
                key = _kind(extra[2]), extra[1]
            else:
                continue
            if key not in self.things:                     # a caption that goes on is often repeated: the first counts
                self.things[key].add(self.home(k))
        for k, i in enumerate(self.items):                 # captions that are part of the picture
            if k not in self.texts and i.name != "formula":
                for line in _lines([c for c in self.pages[i.page].chars if c.visible and inside(c.box, i.box)]):
                    m = LABEL.match("".join(" " * bool(c.space_before) + c.text for c in line).strip())
                    if m and (_kind(m[1]), _key(m[2])) not in self.things:
                        self.things[_kind(m[1]), _key(m[2])].add(k)

    def _equations(self):
        for k, i in enumerate(self.items):
            if k in self.texts:
                text = self.texts[k].text
                numbers = [m[1] for m in EQUATION.finditer(text) if m.end() == len(text)] if len(text) < 60 and i.kind == "p" else []
            elif i.name == "formula":                      # each line may have its number at the right edge
                chars = [c for c in self.pages[i.page].chars if c.visible and inside(c.box, i.box)]
                text = "".join(c.text[0] for c in chars)
                numbers = [m[1] for m in EQUATION.finditer(text) if chars[m.end() - 1].box[2] > i.box[2] - 1.5 * i.size]
            else:
                continue
            for number in numbers:
                self.things["eq", _key(number)].add(k)

    def _sections(self):
        for k, t in self.texts.items():
            if self.items[k].kind == "h" and (m := SECTION.match(t.text)):
                self.things[("app", m[2].upper()) if m[1] else ("sec", m[3].upper())].add(k)

    def home(self, k) -> int:
        """The first of the pictures that a caption stands under, else the item itself."""
        item, best = self.items[k], k
        label = LABEL.match(self.texts[k].text) if k in self.texts else None
        if label and item.kind in ("caption", "p"):
            wanted = ("table",) if _kind(label[1]) == "tab" else ("picture", "chart", "rescue")
            page, _, top = _start(item, self.pages)
            j = k - 1
            while j >= 0 and j not in self.texts and self.items[j].name in wanted and self.items[j].page == page and self.items[j].box[1] > top - 5:
                best, j = j, j - 1
        return best

    def one(self, kind, number):
        found = self.things.get((kind, _key(number)), ())
        return next(iter(found)) if len(found) == 1 else None

    def works(self, name, others, year) -> list[int]:
        """The entries by this first author from this year."""
        name = re.sub(r"['\u2019]s$", "", name)
        first = _plain(re.split(r"\s", name)[-1])
        found = [(k, words) for k, names, words in self.authors.get(year, ()) if first in names or _plain(name) in names]
        if len(found) > 1 and others and "al" not in others.split()[-1][:2]:
            second = _plain(others.split()[-1])
            found = [f for f in found if second in f[1]] or found
        if len(found) > 1:                               # one name, two names, or more
            fits = (lambda n: n == 1) if not others else (lambda n: n > 2) if "al" in others.split()[-1][:2] else (lambda n: n == 2)
            found = [f for f in found if fits(self.people[f[0]])] or found
        return [k for k, _ in found]

    def at(self, place) -> int | None:
        """The item that starts where a link in the PDF leads."""
        if place.top is None:
            return None
        best = None
        for k, left, top in self.starts[place.page]:
            off = place.top - top if place.top >= top else 2 * (top - place.top)
            if place.left:
                off += 0.3 * max(0.0, abs(left - place.left) - 30)
            if off < FAR and (best is None or off < best[0]):
                best = off, k
        return None if best is None else self.home(best[1])


def _confirmed(index, words, place, raised) -> int | None:
    """What a link in the PDF leads to, if the words of the target agree with those of the link.

    The places in PDFs are often a line or a column off, or name no more than a page, so they are never enough.
    """
    words = words.strip(" ,;:.()[]\u2013-")
    here = [(k, abs(place.top - top) if place.top is not None else 0.0) for k, _, top in index.starts[place.page]]
    on_page = {k for k, _ in here}
    mark = {k for k, off in here if off < 15 and k in index.texts and re.match(rf"{re.escape(words)}(?:\s*[A-Z]|\s)", index.texts[k].text)}
    if raised and words:                                  # a citation, a footnote or an address, but never an equation
        found = mark | {k for k in index.things.get(("ref", _key(words)), ()) if k in on_page}
        return found.pop() if len(found) == 1 else None
    if NUMBER.fullmatch(words):
        for number in dict.fromkeys((_key(words), _key(re.sub(r"(?<=\d)[a-zA-Z]$", "", words)))):
            found = {k for (_, n), ks in index.things.items() if n == number for k in ks if k in on_page}
            if len(found) > 1 and place.top is not None:           # such as Table 2 and entry 2 on one page
                found = {k for k, off in here if k in found and off < FAR}
            if found:
                return found.pop() if len(found) == 1 else None
        return None
    year = re.search(YEAR, words)
    if year:
        said = {_plain(w) for w in words[:year.start()].split()} - {""}
        found = {k for k, names, _ in index.authors.get(year[0], ()) if k in on_page and names & said}
        return found.pop() if len(found) == 1 else None
    if not words:
        return None
    if len(words) < 3:                                    # the mark of an address or a footnote: it stands right there
        found = mark
    else:
        same = re.sub(r"\W+", " ", words).strip().lower()
        found = {k for k in on_page if k in index.texts and index.items[k].kind == "h"
                 and re.sub(r"^[\d. ]+", "", re.sub(r"\W+", " ", index.texts[k].text).strip().lower()) == same}
    return found.pop() if len(found) == 1 else None


def _mentions(index, k):
    """(start, end, possible targets) of every citation and mention in one paragraph."""
    text, out = index.texts[k].text, []
    if k not in index.entries:
        for m in BRACKETS.finditer(text) if index.numbered else ():
            if NUMBERS.fullmatch(m[1]):
                spots = list(re.finditer(r"\d+", m[1]))
                targets = [index.one("ref", str(int(s[0]))) for s in spots]
                if None in targets:                      # an interval such as [0, 1]
                    continue
                for j, (s, target) in enumerate(zip(spots, targets)):
                    a, b = m.start(1) + s.start(), m.start(1) + s.end()
                    out.append((m.start() if j == 0 else a, m.end() if j == len(spots) - 1 else b, [target]))
        for m in CITED.finditer(text):
            name, others, year = m[1], m[2] or "", m[3]
            if name.lower() in MONTHS and re.fullmatch(rf"{name}\s+{year}", text[m.start():m.end(3)]):
                continue
            works, start = index.works(name, others, year), m.start()
            before = re.search(r"([^\W\d_a-z][\w\u2019'\u2010-]*)\s+$", text[max(0, start - 60):start])
            if before and len(works) == 1 and _plain(before[1]) in index.names[works[0]]:         # a name of two words
                start -= len(before[0])
            out.append((start, m.end(3), works))
            for s in re.finditer(rf"{YEAR}|[a-z](?!\w)", re.sub(r"and", "   ", m[4])):
                full = s[0] if len(s[0]) > 1 else year[:4] + s[0]
                out.append((m.start(4) + s.start(), m.start(4) + s.end(), index.works(name, others, full)))
        label = LABEL.match(text)
        for m in SUPPLEMENT.finditer(text):
            target = index.one(_kind(m[2]), m[1])
            if target is not None:
                out.append((m.start(), m.end(), [target]))
        for m in MENTION.finditer(text):
            if ELSEWHERE.match(text, m.end()) or re.search(r"\[\d[^\]]*$", text[max(0, m.start() - 200):m.start()]) or label and m.start() < label.end() and index.items[k].kind == "caption":
                continue
            kind = _kind(m[1])
            spots = list(re.finditer(ITEM, m[2])) or [re.match(r"[A-Z]", m[2])]
            for j, s in enumerate(spots):
                number = re.sub(r"\s?\([a-z].*\)$", "", s[0]).strip("()")
                tries = [number, re.sub(r"(?<=\d)[a-zA-Z]$", "", number)]
                target = next((t for n in tries if (t := index.one(kind, n)) is not None), None)
                out.append((m.start() if j == 0 else m.start(2) + s.start(), m.start(2) + s.end(), [] if target is None else [target]))
    return out


def find_jumps(book) -> dict[tuple[int, int], int]:
    """{(page, character number): number of the item in items + details + notes that it leads to}"""
    index = _Index(book.items + book.details + book.notes, {p.index: p for p in book.pages})
    stored = {}                                          # what the PDF itself links
    for p in book.pages:
        for box, place in p.places:
            for c in p.chars:
                if c.visible and inside(c.box, box):
                    stored[p.index, c.id] = place
    out = {}
    for k, t in index.texts.items():
        said = {}
        for a, b, targets in _mentions(index, k):
            places = {stored[i] for i in t.ids[a:b] if i in stored}
            if len(targets) > 1 and places:              # two works of one year: the PDF knows which
                pages = {p.page for p in places}
                near = {index.at(p) for p in places}
                targets = [x for x in targets if x in near] or [x for x in targets if _start(index.items[x], index.pages)[0] in pages]
            if len(targets) == 1 and targets[0] != k:
                said.update(dict.fromkeys((i for i in t.ids[a:b] if i and i not in said), targets[0]))
        out.update(said)
        for place, part in groupby((at for at, i in enumerate(t.ids) if i in stored and i not in said), lambda at: stored[t.ids[at]]):
            part = list(part)
            a, b = part[0], part[-1] + 1
            if any(i in said for i in t.ids[a:b]):
                continue
            letters = [index.pages[t.ids[at][0]].chars[t.ids[at][1]] for at in part]
            target = _confirmed(index, t.text[a:b], place, all(c.size < 0.85 * index.items[k].size for c in letters))
            if target is not None and target != k:
                out.update((t.ids[at], target) for at in part)
    return out
