"""Page checks: 1 (characters), 2 (ink) and 3 (crop edges), plus the furniture rule."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np
from scipy import ndimage

from .inventory import EIGHT, S, Box, Char, Inventory, image_state, ink_without, px
from .underline import underlined

MIN_PIXELS = 4     # smaller leftovers are treated as rendering dust
PAD = 2            # pixels added round each character, whose soft edges spread that far


@dataclass(frozen=True)
class Block:
    name: str
    kind: str      # "text", "crop" or "furniture"
    box: Box


@dataclass
class Findings:
    unplaced_chars: list[Char] = field(default_factory=list)
    hidden_chars: int = 0
    ink_regions: list = field(default_factory=list)   # pixel boxes
    cut_crops: list = field(default_factory=list)
    marks: list = field(default_factory=list)         # the same leftovers before neighbours were joined
    shading: int = 0                                  # coloured grounds and frames round text

    @property
    def any(self):
        return bool(self.unplaced_chars or self.ink_regions or self.cut_crops)


def inside(box, block, pad=0.0):
    cx, cy = max((box[0] + box[2]) / 2, 0.0), max((box[1] + box[3]) / 2, 0.0)       # a letter may hang over the page's edge
    x0, y0, x1, y1 = block
    return x0 - pad <= cx <= x1 + pad and y0 - pad <= cy <= y1 + pad


def unexplained(inv: Inventory, blocks, text_ids=None, f=None) -> np.ndarray:
    """Check 1, then the marks on the page that no placed text accounts for.

    `text_ids` lists the characters really written as text. Without it, every
    character inside a text block counts.
    """
    f = f or Findings()
    crops = [b for b in blocks if b.kind == "crop"]
    texts = [b for b in blocks if b.kind != "crop"]
    placed, partly = [], set()
    for c in inv.chars:
        if not c.visible:
            f.hidden_chars += 1
        elif c.id in text_ids if text_ids is not None else any(inside(c.box, b.box) for b in texts):
            placed.append(c)
            continue
        elif not any(inside(c.box, b.box) for b in crops):
            f.unplaced_chars.append(c)
        partly.add(c.owner)      # this object also holds something not placed as text
    whole = frozenset(c.owner for c in placed if c.owner is not None and c.owner not in partly)
    left = ink_without(inv, whole).copy()
    shared = [c for c in placed if c.owner not in whole]
    if shared:                   # inside these letters' boxes, only marks that are not letters stay
        bare = ink_without(inv, whole | frozenset(c.owner for c in shared if c.owner is not None))
        for c in shared:
            x0, y0, x1, y1 = px(c.box, inv.height, left.shape, PAD)
            left[y0:y1, x0:x1] = bare[y0:y1, x0:x1]
    under = underlined(inv)
    for c in placed if under else ():
        if c.id in under:        # the text is written with its underline
            x0, y0, x1, y1 = under[c.id]
            left[y0:y1, x0:x1] = False
    for b in crops:
        if b.name == "rule":     # shown by its own strip, so it does not tie together what it touches
            x0, y0, x1, y1 = px(b.box, inv.height, left.shape)
            left[y0:y1, x0:x1] = False
    return left


def missed_images(inv: Inventory, crops, texts) -> list:
    """Images with content that no crop shows and no text covers, as pixel boxes."""
    out = []
    for k, (x0, y0, x1, y1) in enumerate(inv.images):
        covered = any(max(0, min(x1, b.box[2]) - max(x0, b.box[0])) * max(0, min(y1, b.box[3]) - max(y0, b.box[1]))
                      > 0.95 * (x1 - x0) * (y1 - y0) for b in crops)
        if not covered and not any(c.visible and inside(c.box, (x0, y0, x1, y1)) for c in inv.chars) and image_state(inv, k) != "flat":
            out.append(px((x0, y0, x1, y1), inv.height, inv.ink.shape))
    return out


def belongs_to_text(rule, inv: Inventory) -> bool:
    """True for a fraction bar between two short lines, or an underline that starts and stops with a word."""
    x0, x1, top, bottom = rule[0] / S, rule[2] / S, inv.height - rule[1] / S, inv.height - rule[3] / S
    row = lambda low, high: [c for c in inv.chars if c.visible and c.box[0] < x1 + 15 and c.box[2] > x0 - 15 and low(c) and high(c)]
    above = row(lambda c: c.box[1] > bottom - 3, lambda c: c.box[1] < top + 6)
    below = row(lambda c: c.box[3] < top + 1, lambda c: c.box[3] > bottom - 6)
    confined = lambda cs: cs and min(c.box[0] for c in cs) > x0 - 3 and max(c.box[2] for c in cs) < x1 + 3
    if confined(above) and confined(below):
        return True
    return x1 - x0 < 0.45 * inv.width and any(abs(c.box[0] - x0) < 2.5 for c in above) and any(abs(c.box[2] - x1) < 2.5 for c in above)


def check(inv: Inventory, blocks, text_ids=None) -> Findings:
    f, shape = Findings(), inv.ink.shape
    crops = [b for b in blocks if b.kind == "crop"]
    texts = [b for b in blocks if b.kind != "crop"]
    left = unexplained(inv, blocks, text_ids, f)

    # Check 3. A mark that continues from inside a crop to outside it is cut.
    # Letters already kept as text do not count: they are whole elsewhere.
    for b in crops:
        x0, y0, x1, y1 = px(b.box, inv.height, shape)
        if crosses_edge(left, x0, y0, x1, y1):
            f.cut_crops.append(b.name)

    # Check 2.
    for b in crops:
        x0, y0, x1, y1 = px(b.box, inv.height, shape)
        left[y0:y1, x0:x1] = False
    boxes = [px(b.box, inv.height, shape) for b in blocks]
    text_boxes = [px(b.box, inv.height, shape) for b in texts]
    crop_boxes = [px(b.box, inv.height, shape) for b in crops if b.name != "word"]
    labels, count = ndimage.label(left, EIGHT)
    sizes = np.bincount(labels.ravel(), minlength=count + 1)
    for i, sl in enumerate(ndimage.find_objects(labels), 1):
        if sizes[i] < MIN_PIXELS:
            continue
        comp = labels[sl] == i
        y0, x0, y1, x1 = sl[0].start, sl[1].start, sl[0].stop, sl[1].stop
        if not decoration((x0, y0, x1, y1), comp, boxes, text_boxes, crop_boxes) \
                or h_rule(x0, y0, x1, y1) and belongs_to_text((x0, y0, x1, y1), inv):
            f.ink_regions.append((x0, y0, x1, y1))
        elif not h_rule(x0, y0, x1, y1):
            f.shading += 1
    f.marks = list(f.ink_regions)
    f.ink_regions += missed_images(inv, crops, texts)
    f.ink_regions = merge(f.ink_regions, shape)
    return f


def h_rule(x0, y0, x1, y1) -> bool:
    return y1 - y0 <= 5 and x1 - x0 >= 30 * S


def decoration(box, comp, boxes, text_boxes, crop_boxes, near=int(24 * S)) -> bool:
    x0, y0, x1, y1 = box
    touches = any(x0 < b[2] and x1 > b[0] and y0 < b[3] and y1 > b[1] for b in boxes)
    # Straight horizontal rule lying between blocks.
    if h_rule(*box) and not touches:
        # A rule beside a crop may be the edge of a table or plot: not decoration.
        return not any(x0 < b[2] and x1 > b[0] and y0 - near < b[3] and y1 + near > b[1]
                       for b in crop_boxes)
    # Edge of a flat tint: only a thin rectangular outline, around whole text.
    if any(x0 < b[0] and y0 < b[1] and x1 > b[2] and y1 > b[3] for b in text_boxes):
        core = comp[4:-4, 4:-4]
        return core.size > 0 and not core.any()
    return False


def crosses_edge(ink, x0, y0, x1, y1) -> bool:
    """True if a mark on the box's outer row or column continues outside it."""
    def joined(inner, outer):
        near = outer.copy()
        near[1:] |= outer[:-1]
        near[:-1] |= outer[1:]
        return bool((inner & near).any())
    h, w = ink.shape
    return ((x0 > 0 and joined(ink[y0:y1, x0], ink[y0:y1, x0 - 1]))
            or (x1 < w and joined(ink[y0:y1, x1 - 1], ink[y0:y1, x1]))
            or (y0 > 0 and joined(ink[y0, x0:x1], ink[y0 - 1, x0:x1]))
            or (y1 < h and joined(ink[y1 - 1, x0:x1], ink[y1, x0:x1])))


def merge(boxes, shape, cell=int(6 * S)):
    """Join nearby leftovers on a coarse grid so one missed item is one alarm."""
    if not boxes:
        return []
    grid = np.zeros((shape[0] // cell + 1, shape[1] // cell + 1), bool)
    for x0, y0, x1, y1 in boxes:
        grid[y0 // cell:(y1 - 1) // cell + 1, x0 // cell:(x1 - 1) // cell + 1] = True
    labels, _ = ndimage.label(grid, EIGHT)
    groups = {}
    for x0, y0, x1, y1 in boxes:
        g = groups.setdefault(labels[y0 // cell, x0 // cell], [x0, y0, x1, y1])
        g[0], g[1], g[2], g[3] = min(g[0], x0), min(g[1], y0), max(g[2], x1), max(g[3], y1)
    return [tuple(int(v) for v in g) for g in groups.values()]


def is_furniture(text, box, others, seen_on_pages, page_height, size) -> bool:
    """Header, footer or page number. `others` are the other boxes on the page."""
    x0, y0, x1, y1 = box
    top, bottom = y0 > page_height * 0.9, y1 < page_height * 0.1
    if not (top or bottom):
        return False
    gaps = [y0 - o[3] if top else o[1] - y1 for o in others]
    if any(g < size * 1.2 for g in gaps):
        return False                      # joined to body text, or not outermost
    return bool(re.fullmatch(r"\W*\d+\W*", text)) or seen_on_pages >= 3
