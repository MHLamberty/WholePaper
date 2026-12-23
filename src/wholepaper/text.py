"""Turn the characters of one text block into words.

A word that text cannot show exactly (a fraction, an accent drawn separately, an
unknown symbol) becomes a small picture instead of being guessed at.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, replace
from statistics import median

from .inventory import Box, Char

SHIFT = 0.08          # baseline change, in letter sizes, that counts as raised or lowered
PICTURE_PAD = 0.7     # points of space kept round a word picture


@dataclass(frozen=True)
class Run:
    text: str
    bold: bool = False
    italic: bool = False
    shift: int = 0          # 1 raised, -1 lowered
    under: bool = False


@dataclass(frozen=True)
class Token:
    """One word, or one picture standing in a line of text."""
    ids: tuple[int, ...]
    runs: tuple[Run, ...] = ()
    picture: Box | None = None
    base: float = 0.0        # height of the line's baseline on the page
    first: bool = False      # first or last on its line
    last: bool = False
    left: float = 0.0
    glue: bool = False       # joined to the previous word without a space
    link: str = ""           # web or mail address behind this word


def clean(ch: str) -> tuple[str, bool, bool]:
    """Letters as a reader should store them: (text, bold, italic). Nothing else is changed."""
    if "\ufb00" <= ch <= "\ufb06":                     # joined letters such as fi
        return unicodedata.normalize("NFKC", ch), False, False
    if "\U0001d400" <= ch <= "\U0001d7ff":            # maths letters few fonts contain
        name = unicodedata.name(ch, "")
        if not any(k in name for k in ("SCRIPT", "FRAKTUR", "DOUBLE-STRUCK", "SANS-SERIF", "MONOSPACE")):
            return unicodedata.normalize("NFKC", ch), "BOLD" in name, "ITALIC" in name
    return ch, False, False


# Symbol fonts known to store signs under the codes of other characters.
ODD_FONT = re.compile(r"^Adv(PS?(MP|MMM|Sym|MSAM|MSBM|EU)|Pi|MathPi|MT|Els-?ent|MacMth|TA\d)|MarVoSym|MathematicalPi|Universal.?Math|"
                      r"MT.?Extra|Wingdings|Webdings|Dingbats", re.I)
CODED_FONT = re.compile(r"^AdvP[0-9A-F]{4,}")       # the same maker's text and symbol fonts share this style
PLAIN_FONT = re.compile(r"^AdvPSMPT?-(R|I|B|BI)$")   # named like a symbol font, but its styles are those of a text font
TEX_FONT = re.compile(r"^(CM|LM|MSAM|MSBM|EU|rsfs|SF)", re.I)      # odd codes here do not spoil the letters


def odd_fonts(chars) -> set[str]:
    """Fonts whose text cannot be believed, because some of it is plainly wrong."""
    total, bad = Counter(c.font for c in chars), Counter(c.font for c in chars if unknown(c.text))
    spells, run, before = set(), 0, None                  # fonts that write runs of four letters
    for c in chars:
        same = before and c.font == before.font and c.id == before.id + 1 and not c.space_before
        run = (run + 1 if same else 1) if c.text.isalpha() and c.text.isascii() else 0
        if run >= 4:
            spells.add(c.font)
        before = c
    doubtful = {f for f in total if CODED_FONT.match(f) or PLAIN_FONT.match(f)}
    return {f for f in total if ODD_FONT.search(f) and f not in doubtful or f in doubtful and f not in spells
            or bad[f] > 0.05 * total[f] and not TEX_FONT.match(f)}


def unstyled_fonts(chars) -> set[str]:
    """Fonts with no name, or a coded one that says nothing about bold or italic (the main font aside)."""
    total = Counter(c.font for c in chars)
    main = max(total, key=total.get, default="")
    return {c.font for c in chars if not (c.bold or c.italic)
            and (not c.font or c.font != main and CODED_FONT.match(c.font))}


def _lone_symbols(row, unsure) -> set[int]:
    """Letters of one to three letter symbols set in a font of unknown style, within a line of other text."""
    row, out, k = sorted(row, key=lambda c: c.id), set(), 0
    while k < len(row):
        j = k
        while j < len(row) and row[j].font == row[k].font:
            j += 1
        letters = [c for c in row[k:j] if c.text.isalpha()]
        if row[k].font in unsure and 0 < len(letters) <= 3 and j - k < len(row):
            out |= {c.id for c in letters}
        k = j
    return out


def misread(c: Char) -> bool:
    """No usable text, or a sign this font maker is known to store under the wrong code."""
    return unknown(c.text) or c.font.startswith("Adv") and c.text in "\u00bc\u00bd\u00be\u00fe\u00f0\u00de"


# Signs missing from the X4's built-in fonts, and the same-looking sign it does have.
X4_SAME = {"\u02da": "\u00b0", "\u03bc": "\u00b5", "\u0394": "\u2206"}


def for_x4(ch: str, shift: int) -> tuple[str, int]:
    return ("TM", 1) if ch == "\u2122" and not shift else (X4_SAME.get(ch, ch), shift)


def unknown(ch: str) -> bool:
    return ch == "\ufffd" or unicodedata.category(ch) in ("Cc", "Cf", "Co", "Cs", "Cn")


def right_to_left(ch: str) -> bool:
    return unicodedata.bidirectional(ch) in ("R", "AL", "AN")


def columns(chars) -> list[list[Char]]:
    """The text columns inside one box: layout models sometimes draw one box round two columns."""
    size = median(c.size for c in chars)
    left, right = min(c.box[0] for c in chars), max(c.box[2] for c in chars)
    if right - left < 21 * size:
        return [list(chars)]
    used = [False] * (int(right - left) + 2)
    for c in chars:
        for x in range(max(0, int(c.box[0] - left)), int(c.box[2] - left) + 1):
            used[x] = True
    k = 0
    while k < len(used):
        j = k
        while j < len(used) and not used[j]:
            j += 1
        if j - k >= 0.8 * size:
            sides = [c for c in chars if c.box[0] - left < k], [c for c in chars if c.box[0] - left >= k]
            if all(sides) and all(_wide_lines(s, 10 * size) >= 4 for s in sides):
                return [sides[0], *columns(sides[1])]
        k = max(j, k + 1)
    return [list(chars)]


def written_downwards(chars) -> bool:
    """Upright letters one under the other, as in traditional Chinese or a label on an axis."""
    size = median(c.size for c in chars)
    down = sum(abs(a.origin[0] - b.origin[0]) < 0.5 * size and 0.5 * size < a.origin[1] - b.origin[1] < 2 * size for a, b in zip(chars, chars[1:]))
    return len(chars) >= 5 and down > 0.6 * (len(chars) - 1)


def _wide_lines(chars, width) -> int:
    rows = {}
    for c in chars:
        rows.setdefault(round(c.origin[1]), []).append(c)
    return sum(max(c.box[2] for c in r) - min(c.box[0] for c in r) > width for r in rows.values())


def union(boxes) -> Box:
    a = list(zip(*boxes))
    return min(a[0]), min(a[1]), max(a[2]), max(a[3])


def _side_by_side(a, b) -> bool:
    """Two short groups at one height, such as a tall integral sign and its limit."""
    if min(len(a), len(b)) > 3:
        return False
    a, b = union([c.box for c in a]), union([c.box for c in b])
    return min(a[3], b[3]) - max(a[1], b[1]) > 0.5 * min(a[3] - a[1], b[3] - b[1])


def _hangs(c) -> bool:
    """A tall sign drawn far from its own baseline. TeX stores the place of large brackets, roots and integrals at their top."""
    tall = (c.box[3] - c.box[1]) / c.size if c.size else 0
    return 0.8 < tall < 4 and abs((c.box[1] + c.box[3]) / 2 - c.origin[1] - 0.25 * c.size) > 0.35 * c.size


def _root_bars(chars) -> list[tuple[Char, list[Char]]]:
    """Root signs whose bar is built from flat signs of a font: [(root, the signs of its bar)]."""
    flat = sorted((c for c in chars if c.box[3] - c.box[1] < 0.15 * c.size), key=lambda c: c.box[0])
    out = []
    for root in chars if flat else ():
        if root.box[3] - root.box[1] > 0.8 * root.size:
            end, bar = root.box[2], []
            for c in flat:
                if abs(c.box[3] - root.box[3]) < 0.25 * root.size and -0.25 * root.size < c.box[0] - root.box[2] and c.box[0] < end + 0.25 * root.size:
                    bar.append(c)
                    end = max(end, c.box[2])
            if bar:
                out.append((root, bar))
    return out


def _lines(chars):
    """[(baseline, letter size, characters)] from top to bottom."""
    size, bars = median(c.size for c in chars), _root_bars(chars)
    beside = {c.id for _, bar in bars for c in bar}
    everything, chars = chars, [c for c in chars if c.id not in beside]
    main = [c for c in chars if 0.85 * size <= c.size <= 1.7 * size and not _hangs(c)] or list(chars)
    rows = []
    for c in sorted(main, key=lambda c: -c.origin[1]):
        if rows and rows[-1][0].origin[1] - c.origin[1] < 0.35 * size:
            rows[-1].append(c)
        else:
            rows.append([c])
    # A few letters just above or below a longer line belong to that line.
    k = 0
    while k < len(rows) - 1:
        a, b = rows[k], rows[k + 1]
        gap = median(c.origin[1] for c in a) - median(c.origin[1] for c in b)
        if gap < 0.8 * size and (min(len(a), len(b)) < 0.3 * max(len(a), len(b)) or _side_by_side(a, b)):
            rows[k:k + 2] = [a + b if len(a) > len(b) else b + a]
        else:
            k += 1
    # Small letters that form a line of their own, such as a label above a caption.
    done = {c.id for r in rows for c in r}
    small = {}
    for c in chars:
        if c.id not in done and c.size <= 1.7 * size and not _hangs(c):
            small.setdefault(round(c.origin[1], 1), []).append(c)
    for y, group in small.items():
        apart = min(abs(median(c.origin[1] for c in r) - y) for r in rows)
        if len(group) >= 4 and apart > 0.6 * size:
            rows.append(group)
    rows.sort(key=lambda r: -median(c.origin[1] for c in r))
    rows = [[max(set(ys := [round(c.origin[1], 1) for c in r]), key=ys.count), r] for r in rows]
    where = {c.id: k for k, (_, r) in enumerate(rows) for c in r}
    for c in sorted((c for c in chars if c.id not in where), key=lambda c: c.id):
        if c.size > 1.7 * size:                       # large first letter: joins the line at its top
            k = min(range(len(rows)), key=lambda k: abs(rows[k][0] + 0.7 * size - c.box[3]))
        elif _hangs(c):
            k = min(range(len(rows)), key=lambda k: abs(rows[k][0] + 0.25 * size - (c.box[1] + c.box[3]) / 2))
        else:
            near = [k for k, (y, _) in enumerate(rows) if -0.7 * size < c.origin[1] - y < 1.0 * size]
            before = where.get(c.id - 1)
            if before is not None:               # only right after its letter, not at the start of the next line
                last = next(o for o in rows[before][1] if o.id == c.id - 1)
                if not ((before in near or -0.95 * size < c.origin[1] - rows[before][0] < 0) and abs(c.box[0] - last.box[2]) < 0.5 * size):
                    before = None
            k = before if before is not None else min(
                near or range(len(rows)), key=lambda k: abs(rows[k][0] + 0.25 * size - (c.box[1] + c.box[3]) / 2))
        where[c.id] = k
        rows[k][1].append(c)
    byid = {c.id: c for c in everything if c.id in beside}
    for root, bar in bars:
        for c in bar:
            if byid.pop(c.id, None) and root.id in where:
                rows[where[root.id]][1].append(c)
                where[c.id] = where[root.id]
    return [(y, size, r) for y, r in rows]


def under_root(mark, lines):
    """Number of the line that holds the root sign whose bar this mark is, else None."""
    for k, (_, size, row) in enumerate(lines):
        if mark[3] - mark[1] < 0.5 * size and any(
                c.box[3] - c.box[1] > 0.8 * c.size and abs(mark[0] - c.box[2]) < 0.25 * size and abs(mark[3] - c.box[3]) < 0.25 * size for c in row):
            return k
    return None


def _shift(c, y, size):
    """0 on the line, 1 raised, -1 lowered, None if it fits none of these."""
    d = (c.origin[1] - y) / size
    if _hangs(c) and c.size <= 1.7 * size:
        return None
    if c.size > 1.7 * size or abs(d) < SHIFT:
        return 0
    if c.size >= 0.9 * size:                         # full-size symbols may sit a little off
        return 0 if abs(d) < 0.2 else None
    return None if abs(d) > 0.85 else 1 if d > 0 else -1


def _in_order(row, y, size):
    """Left to right, keeping stacked raised and lowered letters apart."""
    row = sorted(row, key=lambda c: (c.origin[0], c.id))
    out, k = [], 0
    while k < len(row):
        if _shift(row[k], y, size) in (0, None):
            out.append(row[k])
            k += 1
            continue
        j = k
        while j < len(row) and _shift(row[j], y, size) in (1, -1):
            j += 1
        group = row[k:j]
        levels = {s: [c for c in group if _shift(c, y, size) == s] for s in (1, -1)}
        a, b = levels[1], levels[-1]
        if a and b and a[0].origin[0] < b[-1].box[2] and b[0].origin[0] < a[-1].box[2]:
            group = a + b if a[0].id < b[0].id else b + a
        out += group
        k = j
    return out


def _simple(chars, y, size, odd=frozenset()) -> bool:
    """True if letters plus one level of raised or lowered text show this word exactly."""
    shifts = [_shift(c, y, size) for c in chars]
    if None in shifts or any(misread(c) or c.font in odd or not c.upright or right_to_left(c.text) for c in chars):
        return False
    if any(c.text.isdigit() and s == 0 and SHIFT <= abs(c.origin[1] - y) / size and c.size <= 1.7 * size for c, s in zip(chars, shifts)):
        return False                                  # a digit a little off the line may be an exponent
    for level in (1, -1):
        heights = [(c.origin[1] - y) / size for c, s in zip(chars, shifts) if s == level]
        if heights and max(heights) - min(heights) > 0.15:
            return False
    for i, a in enumerate(chars):                     # letters printed on top of each other
        for b, s in zip(chars[i + 1:], shifts[i + 1:]):
            if a.origin == b.origin and a.box == b.box:   # one shape for joined letters such as fi
                continue
            far = abs(a.box[0] + a.box[2] - b.box[0] - b.box[2]) / 2
            if far > 0.4 * max(a.box[2] - a.box[0], b.box[2] - b.box[0]):      # merely close together
                continue
            wide = min(a.box[2] - a.box[0], b.box[2] - b.box[0])
            if s == shifts[i] and wide > 0 and min(a.box[2], b.box[2]) - max(a.box[0], b.box[0]) > 0.5 * wide:
                return False
    return True


def _runs(chars, y, size, under=()):
    runs = []
    for c in chars:
        text, bold, italic = clean(c.text)
        r = Run(text, bold or c.bold, italic or c.italic, _shift(c, y, size), c.id in under)
        if runs and replace(runs[-1], text="") == replace(r, text=""):
            runs[-1] = replace(r, text=runs[-1].text + text)
        else:
            runs.append(r)
    return tuple(runs)


def words(chars: list[Char], marks=(), odd=None, unsure=frozenset(), under=None) -> list[Token]:
    """Words in reading order. `marks` are boxes of drawn marks that belong to this text.

    `odd` names the fonts not to be believed; by default they are found from `chars`.
    `unsure` names fonts whose style is unknown: a lone symbol such as a tensor's C keeps its looks as a picture.
    `under` holds the box of the underline of each underlined character.
    """
    if not chars:
        return []
    out, marks, under = [], list(marks), under or {}
    lines, odd = _lines(chars), odd_fonts(chars) if odd is None else odd
    home = {}
    for m in marks:
        middle, k = (m[1] + m[3]) / 2, under_root(m, lines)
        if k is None:
            k = min(range(len(lines)), key=lambda k: abs(lines[k][0] + 0.35 * lines[k][1] - middle))
        home.setdefault(k, []).append(m)
    for root, bar in _root_bars(chars):
        home.setdefault(next(k for k, (_, _, r) in enumerate(lines) if root in r), []).append(union([c.box for c in bar]))
    for k, (y, size, row) in enumerate(lines):
        groups, last, lone = [], None, _lone_symbols(row, unsure)
        for c in _in_order(row, y, size):
            gap = c.box[0] - last.box[2] if last else 0
            level = last and abs(c.origin[1] - last.origin[1]) < 0.02 * size     # a space guessed beside an exponent is less certain
            if last is None or gap > 0.3 * size or gap > {0: 9, 1: 0.05 if level else 0.12, 2: -0.1}[c.space_before] * min(size, c.size):
                groups.append([])
            groups[-1].append(c)
            last = c
        items = [[g, union([c.box for c in g]), False] for g in groups]      # letters, box, drawn mark
        for m in home.get(k, ()):
            hit = [i for i in items if i[1][0] < m[2] and i[1][2] > m[0]]
            joined = [[c for i in hit for c in i[0]], union([m] + [i[1] for i in hit]), True]
            items = [i for i in items if i not in hit] + [joined]
        items.sort(key=lambda i: i[1][0])
        line = []
        for g, box, drawn in items:
            pad = PICTURE_PAD
            hard = drawn or not _simple(g, y, size, odd) or any(c.id in lone for c in g)
            if hard:                                  # the picture shows the underline too
                box = union([box] + [under[c.id] for c in g if c.id in under])
            line.append(Token(
                tuple(c.id for c in g), () if hard else _runs(g, y, size, under),
                (box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad) if hard else None, y, left=min(c.box[0] for c in g) if g else box[0]))
        line[0] = replace(line[0], first=True)
        line[-1] = replace(line[-1], last=True)
        out += line
    return out
