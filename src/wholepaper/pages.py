"""Read one page: decide what is text, what is a picture, and prove that nothing is left over."""
from __future__ import annotations

from dataclasses import dataclass, field, replace

from .checks import Block, check, inside, unexplained
from .figures import whole_figures, without_repeats
from .inventory import Box, Char, comments, image_state, inventory, links
from .repair import grow, repair
from .underline import in_points
from .text import Token, columns, odd_fonts, right_to_left, union, unstyled_fonts, words, written_downwards


@dataclass
class TextBlock:
    name: str
    box: Box
    tokens: list[Token]
    size: float


@dataclass
class PageData:
    index: int
    width: float
    height: float
    chars: list[Char]
    texts: list[TextBlock] = field(default_factory=list)
    crops: list[Block] = field(default_factory=list)
    hidden: int = 0
    note: str = ""              # why the page was kept whole, if it was
    broken: int = 0             # images the PDF library cannot decode
    shading: int = 0            # coloured grounds and frames round text, not shown in the book
    comments: list[str] = field(default_factory=list)
    places: list = field(default_factory=list)      # (box, Place) of links that lead to another part of the PDF
    under: dict[int, Box] = field(default_factory=dict)      # underlines, by the character above


def unsure_letters(chars) -> dict[str, int]:
    """How many letters each font of unknown style writes."""
    shown = [c for c in chars if c.visible]
    unsure = unstyled_fonts(shown) - odd_fonts(shown)
    return {f: sum(c.font == f and c.text.isalpha() for c in shown) for f in sorted(unsure)}


def _whole(inv, note, name="page"):
    box = (0.0, 0.0, inv.width, inv.height)
    return PageData(inv.index, inv.width, inv.height, inv.chars, [], [Block(name, "crop", box)],
                    sum(not c.visible for c in inv.chars), note)


def read_page(doc, index, found) -> PageData:
    """`found` holds the layout model's blocks. Falls back to one picture of the page if a check fails."""
    inv = inventory(doc, index)
    page = _whole(inv, "scan") if inv.scan else _read(inv, found)
    if not inv.scan:
        page.broken = sum(image_state(inv, k) == "broken" for k in range(len(inv.images)))
    source = doc[index]
    page.comments = comments(source)
    source.close()
    return page


def _link(token, chars, areas) -> str:
    """The address behind most letters of this word."""
    for box, target in areas:
        if 2 * sum(inside(chars[i].box, box) for i in token.ids) > len(token.ids):
            return target
    return ""


def _read(inv, found) -> PageData:
    found = [b for b in found if b.box[0] < b.box[2] and b.box[1] < b.box[3]]
    joined = whole_figures(inv, found)
    page = _build(inv, joined)
    return _build(inv, found) if page.note and joined is not found else page


def _build(inv, found) -> PageData:
    index = inv.index
    blocks = without_repeats(repair(inv, found))
    texts = [b for b in blocks if b.kind != "crop"]
    crops = [b for b in blocks if b.kind == "crop"]

    home = {}
    for c in inv.chars:
        if c.visible:
            own = [b for b in texts if inside(c.box, b.box)]
            if own:
                best = min(own, key=lambda b: (b.box[2] - b.box[0]) * (b.box[3] - b.box[1]))
                home.setdefault(texts.index(best), []).append(c)

    page = PageData(index, inv.width, inv.height, inv.chars, hidden=sum(not c.visible for c in inv.chars))
    page.under = in_points(inv)
    odd = odd_fonts([c for c in inv.chars if c.visible])
    unsure = unstyled_fonts([c for c in inv.chars if c.visible])
    parts = []
    for k, chars in home.items():
        sides = columns(chars)
        parts += [(texts[k], chars)] if len(sides) == 1 else [(replace(texts[k], box=union([c.box for c in s])), s) for s in sides]
    source = inv.doc[index]
    areas = links(source, inv.doc)
    source.close()
    web, page.places = [a for a in areas if isinstance(a[1], str)], [a for a in areas if not isinstance(a[1], str)]
    for b, chars in parts:
        if sum(not c.upright for c in chars) > len(chars) / 2 or written_downwards(chars) or sum(right_to_left(c.text) for c in chars) > len(chars) / 3:
            x0, y0, x1, y1 = union([c.box for c in chars])       # sideways, or a script this program cannot order yet
            crops.append(Block("sideways", "crop", (x0 - 2, y0 - 2, x1 + 2, y1 + 2)))
            continue
        size = sorted(c.size for c in chars)[len(chars) // 2]
        near = (b.box[0] - 2, b.box[1] - 2, b.box[2] + 2, b.box[3] + 2)
        marks = [r for r in crops if r.name == "rescue" and inside(r.box, near)
                 and r.box[3] - r.box[1] < 1.8 * size and r.box[2] - r.box[0] < max(12 * size, 0.3 * (b.box[2] - b.box[0]))]
        crops = [r for r in crops if r not in marks]
        tokens = words(chars, [m.box for m in marks], odd, unsure, page.under)
        if web:
            tokens = [replace(t, link=_link(t, inv.chars, web)) for t in tokens]
        page.texts.append(TextBlock(b.name, b.box, tokens, size))
    page.crops = crops

    # The final word: check what will really be written, not what the boxes promise.
    tokens = [t for b in page.texts for t in b.tokens]
    ids = {i for t in tokens for i in t.ids}
    solid = [Block(b.name, "text", b.box) for b in page.texts] + crops
    if any(t.picture for t in tokens):       # a mark from the next line may reach into a word's picture
        left = unexplained(inv, solid, ids)
        for b in page.texts:
            b.tokens = [replace(t, picture=grow(left, inv.height, t.picture)) if t.picture else t for t in b.tokens]
        tokens = [t for b in page.texts for t in b.tokens]
    f = check(inv, solid + [Block("word", "crop", t.picture) for t in tokens if t.picture], ids)
    for t in tokens:             # a word kept as a picture must hold all of its letters
        if t.picture and any(union([t.picture, inv.chars[i].box]) != t.picture for i in t.ids):
            f.cut_crops.append("word")
    page.shading = f.shading
    if f.any:
        return _whole(inv, f"check failed: {len(f.unplaced_chars)} characters, {len(f.ink_regions)} marks, "
                           f"{len(f.cut_crops)} cut pictures ({', '.join(sorted(set(f.cut_crops)))})")
    return page
