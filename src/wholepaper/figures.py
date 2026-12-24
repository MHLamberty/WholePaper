"""Keep the panels of one figure together.

The layout model often returns a box for each panel, and takes the titles of the panels for headings of the paper.
Pictures that share a caption become one picture here, with the labels between and beside them. If anything else would
be swallowed, such as text of the paper or another caption, the pictures stay as they were.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import replace

from .checks import Block, inside
from .layout import area, shared
from .repair import missed_lines, union

PICTURE = {"picture", "chart"}
CAPTION = re.compile(r"\W*(?:(?:supplement\w*|extended data|online)\s+)?(?:fig(?:ure|\.)?|scheme|chart|plate)\s*[A-Z]?\d+(?:[.\-]\d+)*[a-z]?"
                     r"(?:\s*[.:|\u2013\u2014]|\s+[A-Z(\[]|\s*$)", re.I)
RUNS_ON = re.compile(r"\W*fig(?:ure|\.)?\s*[A-Z]?\d+(?:[.\-]\d+)*[a-z]?\s+[a-z]", re.S)       # "Fig. 2 shows": a sentence of the text
PANEL = re.compile(r"\([A-Za-z\d]\)(\s.{0,60})?|[A-Za-z]")                                      # "(a) before loading"
NUMBERED = re.compile(r"(?:\d+|[A-Z])(?:\.\d+)*\.?\s+[A-Z]")
LABEL_WORDS, PROSE_WORDS = 12, 25


class _Said:
    """The letters in a block that no picture holds."""

    def __init__(self, inv, block, pictures):
        chars = [c for c in inv.chars if c.visible and inside(c.box, block.box) and not any(inside(c.box, p.box) for p in pictures)]
        self.text = "".join(" " * (c.space_before > 0) + c.text for c in chars).strip()
        self.words = len(self.text.split())
        self.styles = Counter((c.font, c.size) for c in chars)
        self.style = self.styles.most_common(1)[0][0] if chars else None
        self.caption = block.kind == "text" and bool(CAPTION.match(self.text)) and not RUNS_ON.match(self.text)


def _alike(a, b, much=0.25) -> bool:
    return a[0] == b[0] and abs(a[1] - b[1]) <= much * max(a[1], b[1])


def _names_itself(inv, picture) -> bool:
    """True if a line of letters inside the picture is a caption: then this is a whole figure."""
    line, last = "", None
    for c in inv.chars:
        if not c.visible or not inside(c.box, picture.box):
            continue
        if last and abs(c.origin[1] - last.origin[1]) > 0.5 * c.size:
            if CAPTION.match(line) and not RUNS_ON.match(line):
                return True
            line = ""
        line, last = line + " " * (c.space_before > 0) + c.text, c
    return bool(CAPTION.match(line)) and not RUNS_ON.match(line)


def _own_caption(box, captions, texts):
    """The caption that belongs to a picture: below it, else beside it, else below the panel next to it, else above it."""
    x0, y0, x1, y1 = box
    ranked = []
    for k, (a, b, c, d) in enumerate(captions):
        across, along = min(x1, c) - max(x0, a) > 0.2 * min(x1 - x0, c - a), min(y1, d) - max(y0, b) > 0
        beside = max(a - x1, x0 - c)
        if across and d < y0 + 5:
            ranked.append((0, y0 - d, k))
        elif along and beside < 60:
            ranked.append((1, beside, k))
        elif d < y0 + 5 and y0 - d < 40 and not any(t[0] < x1 and t[2] > x0 and b < t[3] < y0 + 5 and t != (a, b, c, d) for t in texts):
            ranked.append((2, y0 - d, k))                   # unless something else is written below the picture, at the height of the caption
        elif across and b > y1 - 5:
            ranked.append((3, b - y1, k))
    return min(ranked)[2] if ranked else None


def whole_figures(inv, blocks) -> list[Block]:
    """The blocks, with one picture for each figure. The same list if nothing changes."""
    pictures = [b for b in blocks if b.name in PICTURE]
    if not pictures:
        return blocks
    others = [b for b in blocks if b.name not in PICTURE] + [b for b in missed_lines(inv, blocks) if b.kind != "crop"]
    said = [_Said(inv, b, pictures) for b in others]
    captions = [k for k, s in enumerate(said) if s.caption]
    groups = {}
    for p in pictures:
        k = None if _names_itself(inv, p) else _own_caption(p.box, [others[k].box for k in captions], [b.box for b in others if b.kind == "text"])
        if k is not None:
            groups.setdefault(k, []).append(p)
    usual = Counter()
    for s in said:
        if s.words > PROSE_WORDS and not s.caption:
            usual += s.styles
    usual = usual.most_common(1)[0][0] if usual else None

    out, changed = list(blocks), False
    for at, mine in groups.items():
        styles = {(c.font, c.size) for c in inv.chars if c.visible and any(inside(c.box, p.box) for p in mine)}

        def label(k):
            b, s = others[k], said[k]
            if b.kind != "text" or s.caption or s.style is None or s.words > LABEL_WORDS or b.name == "footnote":
                return False
            if PANEL.fullmatch(s.text):
                return True
            return not NUMBERED.match(s.text) and any(_alike(s.style, t) for t in styles) and not (usual and _alike(s.style, usual, 0.06))

        def free(box):
            """True if a picture this large holds only this figure."""
            small = box[0] + 1, box[1] + 1, box[2] - 1, box[3] - 1
            for k, b in enumerate(others):
                held = any(shared(b.box, p.box) > 0.5 * area(b.box) for p in mine)       # the layout model put it there itself
                if shared(small, b.box) > 0 and not held and said[k].style is not None and not label(k):
                    return False
                if b.kind == "crop" and shared(small, b.box) > 0 and not held:
                    return False
            return not any(shared(small, p.box) > 0 for p in pictures if p not in mine)

        # From the panel nearest to the caption outwards. A picture that cannot join belongs to something else on the page.
        near = lambda p: max(p.box[1] - others[at].box[3], others[at].box[1] - p.box[3], 0) + max(p.box[0] - others[at].box[2], others[at].box[0] - p.box[2], 0)
        claimed = sorted(mine, key=near)
        mine, box, grew = claimed[:1], claimed[0].box, True
        while grew:
            grew = False
            for p in claimed:
                if p in mine:
                    continue
                all_of_it = union(box, p.box)
                more = [q for q in claimed if q not in mine and (q is p or shared(q.box, all_of_it) > 0)]
                for q in more:
                    all_of_it = union(all_of_it, q.box)
                before, mine = mine, mine + more
                if free(all_of_it):
                    box, grew = all_of_it, True
                else:
                    mine = before
        labels = [k for k in range(len(others)) if label(k)]
        found = True
        while found:
            found = False
            for k in labels:
                b, reach = others[k].box, 2 * said[k].style[1]
                if union(box, b) == box:
                    continue
                over = b[0] > box[0] - 10 and b[2] < box[2] + 10 and max(b[1] - box[3], box[1] - b[3]) < reach
                next_to = b[1] > box[1] - 2 and b[3] < box[3] + 2 and max(b[0] - box[2], box[0] - b[2]) < reach
                if (over or next_to) and free(union(box, b)):
                    box, found = union(box, b), True
        if len(mine) == 1 and box == mine[0].box:
            continue
        gone = [others[k] for k in labels if union(box, others[k].box) == box]
        out = [b for b in out if not any(b is g for g in mine + gone)] + [replace(mine[0], box=box)]
        changed = True
    return out if changed else blocks


def without_repeats(blocks) -> list[Block]:
    """Leave out pictures that lie wholly inside another picture: they would be shown twice."""
    crops = sorted((b for b in blocks if b.kind == "crop"), key=lambda b: -area(b.box))
    wide = lambda b: b.box[2] - b.box[0]
    names, gone = {}, set()                                 # by id: two blocks can be equal
    for k, b in enumerate(crops):
        around = next((a for a in crops[:k] if id(a) not in gone and a.name != "rule" and union(a.box, b.box) == a.box), None)
        if around is None:
            continue
        figure = names.get(id(around), around.name) in PICTURE
        if b.name in PICTURE and not figure and around.name == "formula" and wide(b) > 0.66 * wide(around):
            names[id(around)], figure = b.name, True        # a formula in a figure, which grew along the frame of the figure
        if figure and (b.name in PICTURE or b.name == "rescue"):
            gone.add(id(b))
    return [replace(b, name=names.get(id(b), b.name)) for b in blocks if id(b) not in gone]
