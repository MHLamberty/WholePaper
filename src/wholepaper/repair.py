"""Fit the layout model's boxes to the page and rescue whatever it missed."""
from __future__ import annotations

import re

import numpy as np
from scipy import ndimage

from .checks import Block, check, crosses_edge, inside, merge, unexplained
from .inventory import EIGHT, S, px
from .layout import shared
from .text import _hangs, _lines, under_root


def union(a, b):
    return min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])


def points(region, height):
    x0, y0, x1, y1 = region
    return x0 / S, height - y1 / S, x1 / S, height - y0 / S


def grow(left, height, box):
    """Extend a crop to take in every mark that crosses its edge, and nothing else."""
    shape = left.shape
    x0, y0, x1, y1 = px(box, height, shape)
    for _ in range(20):
        if x0 >= x1 or y0 >= y1 or not crosses_edge(left, x0, y0, x1, y1):
            break
        # Look at a window round the crop, so one long line cannot cost a full-page search.
        a, b, c, d = max(0, x0 - 150), max(0, y0 - 150), min(shape[1], x1 + 150), min(shape[0], y1 + 150)
        labels, _ = ndimage.label(left[b:d, a:c], EIGHT)
        part = labels[y0 - b:y1 - b, x0 - a:x1 - a]
        rim = np.unique(np.concatenate([part[0], part[-1], part[:, 0], part[:, -1]]))
        slices = ndimage.find_objects(labels)
        for k in rim[rim > 0]:
            sy, sx = slices[k - 1]
            x0, y0 = min(x0, sx.start + a - 1), min(y0, sy.start + b - 1)
            x1, y1 = max(x1, sx.stop + a + 1), max(y1, sy.stop + b + 1)
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(shape[1], x1), min(shape[0], y1)
    a, b, c, d = points((x0, y0, x1, y1), height)
    e = 0.01      # a hair inside whole pixels, so converting back gives the same pixels
    return a + e, b + e, c - e, d - e


def missed_lines(inv, blocks):
    """Text blocks for lines of letters that no block covers."""
    lines = []
    for c in inv.chars:
        if not c.visible or any(inside(c.box, b.box) for b in blocks):
            continue
        last = lines[-1] if lines else None
        if last and abs(last[0].origin[1] - c.origin[1]) < 0.6 * c.size and c.box[0] - last[-1].box[2] < 1.5 * c.size \
                and c.upright == last[0].upright:
            last.append(c)
        else:
            lines.append([c])
    out = []
    for line in lines:
        box = line[0].box
        for c in line:
            box = union(box, c.box)
        out.append(Block("text", "text", box))
    return _missed_formulas(out, lines, blocks)


def _missed_formulas(found, lines, blocks):
    """Pieces beside a tall bracket or integral are one equation. As text its parts would lose their places."""
    rest = [b for b in found]
    said = {id(b): "".join(" " * (c.space_before > 0) + c.text for c in line) for line, b in zip(lines, found)}
    spoken = {k: len(re.findall(r"\b(?!(?:sin|cos|tan|exp|log|det|max|min|inf|sup|lim|arg|div|dev|sym|vol|iso)\b)[A-Za-z]{3,}", t)) for k, t in said.items()}
    prose = {k: n > 3 for k, n in spoken.items()}
    for line, seed in zip(lines, found):
        if seed not in rest or prose[id(seed)] or not any(_hangs(c) or c.box[3] - c.box[1] > 1.4 * c.size for c in line) or not line[0].upright:
            continue
        box, mine = seed.box, [seed]
        for b in sorted((b for b in rest if b is not seed), key=lambda b: abs(b.box[0] - seed.box[0])):
            whole = union(box, b.box)
            near = max(box[0], b.box[0]) - min(box[2], b.box[2]) < 40 or re.fullmatch(r"\s*\(\w+(\.\w+)*\)", said[id(b)])     # or its number
            if near and not prose[id(b)] and min(box[3], b.box[3]) - max(box[1], b.box[1]) > 0 and not any(shared(whole, o.box) > 0 for o in blocks):
                box, mine = whole, mine + [b]
        if len(mine) > 1 and sum(spoken[id(b)] for b in mine) > 4:       # a line of text with a tall bracket in it
            low = [b for b in mine if spoken[id(b)]]
            box = box[0], min(b.box[1] for b in low), box[2], max(b.box[3] for b in low)
            rest = [b for b in rest if b not in mine] + [Block("text", "text", box)]
        elif len(mine) > 1:
            rest = [b for b in rest if b not in mine] + [Block("formula", "crop", box)]
    return rest


def marks_in_lines(inv, blocks, marks):
    """Small marks that touch the letters of one line, such as a bar over a symbol, joined with their neighbours on that line only.

    Returns their boxes in points, and the marks that belong to no single line.
    """
    lines, mine, rest = [], {}, []
    for b in blocks:
        if b.kind != "crop":
            chars = [c for c in inv.chars if c.visible and inside(c.box, b.box)]
            if chars and len(chars) < 20000:
                lines += _lines(chars)
    tall = [(y, size, [c for c in row if c.box[3] - c.box[1] > 0.8 * c.size]) for y, size, row in lines]
    for m in marks:
        box = points(m, inv.height)
        middle, best = (box[1] + box[3]) / 2, None
        for k, (y, size, row) in enumerate(lines):
            if box[3] - box[1] < 1.3 * size and -0.35 * size < middle - y < 1.15 * size \
                    and any(c.box[0] < box[2] + 1 and c.box[2] > box[0] - 1 for c in row):
                off = abs(middle - y - 0.4 * size)
                if best is None or off < best[0]:
                    best = off, k
        root = under_root(box, tall)
        if root is not None or best:
            mine.setdefault(best[1] if root is None else root, []).append(box)
        else:
            rest.append(m)
    out = []
    for k, boxes in mine.items():
        group = []
        for box in sorted(boxes):
            if group and box[0] - group[-1][2] < 2:
                group[-1] = union(group[-1], box)
            else:
                group.append(box)
        out += group
    return out, rest


def _header_rules(inv, crops):
    """Strips for the line under the running header where a figure touches it. Else the figure would grow along it over the page."""
    ink, reach, out = inv.ink, int(40 * S), []
    for block in crops:
        if block.box[3] < 0.86 * inv.height:
            continue
        x0, y0, x1, y1 = px(block.box, inv.height, ink.shape)
        rows = []
        for y in range(max(0, y0 - int(26 * S)), min(y1, y0 + int(8 * S))):
            left, right = ink[y, max(0, x0 - reach):x0], ink[y, x1:x1 + reach]
            if (len(left) == reach and left.all() or len(right) == reach and right.all()) and ink[y, x0:x1].mean() > 0.95:
                if rows and y > rows[-1] + 1:
                    break
                rows.append(y)
        if rows and rows[-1] - rows[0] < 3 * S and x1 - x0 < 0.7 * ink.shape[1]:
            line = ink[rows[0]:rows[-1] + 1].all(axis=0)
            a, b = x0, x1
            while a > 0 and line[a - 1]:
                a -= 1
            while b < len(line) and line[b]:
                b += 1
            below = ink[rows[-1] + 2:rows[-1] + 2 + int(6 * S)]
            if below[:, a:a + 4].any(axis=1).all() or below[:, max(0, b - 4):b].any(axis=1).all():
                continue                                    # a corner: the edge of a frame, not a line of its own
            out.append(Block("rule", "crop", points((a, rows[0], b, rows[-1] + 1), inv.height)))
    return out[:1]


def repair(inv, blocks):
    """Fit boxes to what the PDF really contains, then rescue the rest as pictures."""
    crops = [b for b in blocks if b.kind == "crop"]
    crops += _header_rules(inv, crops)
    for c in inv.chars:                     # a letter in no text block that sticks out of a formula or figure
        if c.visible and not any(inside(c.box, b.box) for b in blocks):
            over = [k for k, b in enumerate(crops) if b.name != "rule" and shared(c.box, b.box) > 0]
            row = [o for o in inv.chars if o.visible and abs(o.origin[1] - c.origin[1]) < 0.2 * c.size and abs(o.box[0] - c.box[0]) < 6 * c.size
                   and not any(inside(o.box, b.box) for b in blocks)] if over else []
            if over and len(row) < 6 and 2 * sum(shared(o.box, crops[over[0]].box) > 0 for o in row) > len(row):    # not a line of text
                crops[over[0]] = Block(crops[over[0]].name, "crop", union(crops[over[0]].box, c.box))
    texts = [b for b in blocks if b.kind != "crop"]
    boxes = [b.box for b in texts]
    for char in inv.chars:
        c = char.box
        if not char.visible or any(inside(c, b.box) for b in crops):
            continue
        best, reach = None, 5.0
        for i, b in enumerate(texts):
            gap = max(b.box[0] - c[2], c[0] - b.box[2], 0) + max(b.box[1] - c[3], c[1] - b.box[3], 0)
            if gap < reach:
                best, reach = i, gap
        if best is not None:
            boxes[best] = union(boxes[best], c)
    blocks = [Block(t.name, t.kind, b) for t, b in zip(texts, boxes)] + crops

    def fit(blocks):
        left = unexplained(inv, blocks)
        return [Block(b.name, b.kind, grow(left, inv.height, b.box)) if b.kind == "crop" and b.name != "rule" else b for b in blocks]

    blocks += missed_lines(inv, blocks)
    blocks = fit(blocks)
    for turn in range(4):
        f = check(inv, blocks)
        regions = f.ink_regions
        if turn == 0 and regions:
            mine, rest = marks_in_lines(inv, blocks, f.marks)
            blocks += [Block("rescue", "crop", (r[0] - 1, r[1] - 1, r[2] + 1, r[3] + 1)) for r in mine]
            regions = merge(rest, inv.ink.shape)
        left = [points(r, inv.height) for r in regions] + [c.box for c in f.unplaced_chars]
        if not left and not f.any:
            break
        for r in left:
            r = (r[0] - 1, r[1] - 1, r[2] + 1, r[3] + 1)
            near = [i for i, b in enumerate(blocks) if b.kind == "crop" and b.name != "rule"
                    and shared((r[0] - 8, r[1] - 8, r[2] + 8, r[3] + 8), b.box) > 0]
            if near:
                blocks[near[0]] = Block(blocks[near[0]].name, "crop", union(blocks[near[0]].box, r))
            else:
                blocks.append(Block("rescue", "crop", r))
        blocks = fit(blocks)
    return blocks
