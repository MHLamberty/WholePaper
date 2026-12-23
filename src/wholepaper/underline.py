"""Tell an underline from other thin lines, so that an underlined word can stay text.

A line that touches a word may also be a fraction bar, a bar over a letter or a strike. Anything that is not
clearly an underline is left alone, and the word is then kept as a picture.
"""
from __future__ import annotations

from statistics import median

import numpy as np
from scipy import ndimage

from .inventory import EIGHT, S, Char, Inventory, ink_without, links


def _line_above(chars, x0, x1, top) -> list[Char]:
    """The letters that stand right on this line: those of one baseline, with their raised or lowered neighbours."""
    over = [c for c in chars if x0 < (c.box[0] + c.box[2]) / 2 < x1 and -0.05 * c.size < c.origin[1] - top < 0.9 * c.size]
    if not over:
        return []
    size = max(c.size for c in over)
    main = [c for c in over if c.size > 0.85 * size and c.origin[1] - top < 0.35 * size]
    if not main:
        return []
    base = median(c.origin[1] for c in main)
    return sorted((c for c in over if abs(c.origin[1] - base) < 0.5 * size), key=lambda c: c.box[0])


def _is_other_bar(chars, over, x0, x1, top, bottom) -> bool:
    """True for the bar of a fraction or root, or a bar over the letters below."""
    size, base = max(c.size for c in over), median(c.origin[1] for c in over)
    mine = {c.id for c in over}
    near = [c for c in chars if c.id not in mine and c.box[0] < x1 + 15 and c.box[2] > x0 - 15]
    if any(c.origin[1] < bottom and c.box[0] < x1 and c.box[2] > x0 and -0.1 * size < bottom - c.box[3] < base - top for c in near):
        return True                                      # closer to the letters below it than to those above
    if any(c.origin[1] < bottom and c.box[3] > top + 0.1 * size and c.box[0] < x1 + 1.5 * size and c.box[2] > x0 - 1.5 * size for c in near):
        return True                                      # the line of text runs at the height of the bar, not above it
    row = [c for c in near if abs(c.origin[1] - base) < 0.3 * size]
    below = [c for c in near if c.box[3] < top and c.box[3] > bottom - 0.6 * size]
    return x1 - x0 < 25 * size and not row and bool(below) and all(c.box[0] > x0 - 3 and c.box[2] < x1 + 3 for c in below)


def underlined(inv: Inventory) -> dict[int, tuple[int, int, int, int]]:
    """{character number: pixel box of its part of the line}"""
    if inv.under is not None:
        return inv.under
    inv.under, claims = {}, {}
    chars = [c for c in inv.chars if c.visible and c.upright and c.size > 0]
    if inv.scan or not chars:
        return inv.under
    left = ink_without(inv, frozenset(c.owner for c in inv.chars if c.visible and c.owner is not None))
    page = inv.doc[inv.index]
    areas = [a for a, _ in links(page, inv.doc)]
    page.close()
    is_link = lambda cs: any(2 * sum(a[0] <= (c.box[0] + c.box[2]) / 2 <= a[2] and a[1] <= (c.box[1] + c.box[3]) / 2 <= a[3] for c in cs) > len(cs) for a in areas)
    labels, _ = ndimage.label(left, EIGHT)
    for k, (sy, sx) in enumerate(ndimage.find_objects(labels), 1):
        tall, wide = sy.stop - sy.start, sx.stop - sx.start
        if tall > 7 or wide < 4 or wide < tall or np.count_nonzero(labels[sy, sx] == k) < 0.85 * tall * wide:
            continue
        x0, x1, top, bottom = sx.start / S, sx.stop / S, inv.height - (sy.start + 1) / S, inv.height - (sy.stop - 1) / S
        over = _line_above(chars, x0, x1, top)
        if not over:
            continue
        size = max(c.size for c in over)
        if tall - 2 > 0.12 * size * S + 1 or abs(over[0].box[0] - x0) > 0.35 * size or abs(max(c.box[2] for c in over) - x1) > 0.6 * size \
                or not is_link(over) and _is_other_bar(chars, over, x0, x1, top, bottom):
            continue
        ends = [sx.start] + [round(c.box[0] * S) for c in over[1:]] + [sx.stop]
        for c, a, b in zip(over, ends, ends[1:]):
            claims.setdefault(c.id, []).append((a, sy.start, max(a, b), sy.stop))
    double = {i for i, boxes in claims.items() if len(boxes) > 1}
    if double:                                           # two lines under one letter mean something else: leave the whole group alone
        rows = {(box[1], box[3]) for i in double for box in claims[i]}
        claims = {i: boxes for i, boxes in claims.items() if (boxes[0][1], boxes[0][3]) not in rows}
    inv.under.update((i, boxes[0]) for i, boxes in claims.items())
    return inv.under


def in_points(inv: Inventory) -> dict[int, tuple[float, float, float, float]]:
    """The same boxes in points."""
    return {i: (x0 / S, inv.height - y1 / S, x1 / S, inv.height - y0 / S) for i, (x0, y0, x1, y1) in underlined(inv).items()}
