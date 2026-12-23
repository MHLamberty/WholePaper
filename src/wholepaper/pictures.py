"""Cut pictures out of the page. Each one is described by a recipe, so it can be made again and compared."""
from __future__ import annotations

import math
from collections import OrderedDict

import numpy as np
from PIL import Image

from .inventory import open_pdf, px

DPI = 300
X4_WIDTH, X4_HEIGHT = 440, 700      # a little less than the 480 x 800 screen
X4_LETTER = 28                      # pixels per letter size in picture text
X4_SMALLEST = 15                    # below this a wide picture is also shown turned
X4_PARTS = 6                        # most parts of one picture
X4_LINES = 4                        # lines of picture text in one image
MOST = 4000                         # longest side of a standard picture, in pixels


class Source:
    """The PDF, with the last few rendered pages kept in memory."""

    def __init__(self, path):
        self.doc, self.kept, self.strips = open_pdf(path), OrderedDict(), (None, None)

    def page(self, index, scale) -> np.ndarray:
        key = index, round(scale, 4)
        if key not in self.kept:
            self.kept[key] = np.asarray(self.doc[index].render(scale=key[1]).to_pil().convert("RGB"))
            while len(self.kept) > 4:
                self.kept.popitem(last=False)
        self.kept.move_to_end(key)
        return self.kept[key]

    def cut(self, index, box, scale) -> Image.Image:
        a = self.page(index, scale)
        x0, y0, x1, y1 = px(box, self.doc[index].get_height(), a.shape, s=round(scale, 4))
        return Image.fromarray(a[y0:max(y1, y0 + 1), x0:max(x1, x0 + 1)])


def grey_if_possible(img):
    a = np.asarray(img)
    return img.convert("L") if (a[..., 0] == a[..., 1]).all() and (a[..., 1] == a[..., 2]).all() else img


def _scale_to_fit(box, size, turned):
    w, h = box[2] - box[0], box[3] - box[1]
    if turned:
        w, h = h, w
    return min(X4_LETTER / size, X4_WIDTH / w, X4_HEIGHT / h)


def x4_recipes(page, box, size):
    """The whole picture, then the same turned sideways if its letters come out very small."""
    recipes = [dict(how="fit", page=page, box=box, size=size, turned=False)]
    small = _scale_to_fit(box, size, False)
    turned = _scale_to_fit(box, size, True)
    if small * size < X4_SMALLEST and turned > 1.3 * small:
        recipes.append(dict(recipes[0], turned=True))
    best = max(small, turned)
    if best * size < X4_SMALLEST:                     # still too small: also in parts, each as wide as the turned screen
        x0, y0, x1, y1 = box
        part = X4_WIDTH / min(X4_LETTER / size, X4_HEIGHT / (x1 - x0))
        lap = 2.5 * size                              # so that every line is whole in one of them
        count = math.ceil((y1 - y0 - lap) / (part - lap)) if part > 2 * lap else 0
        if 1 < count <= X4_PARTS and X4_WIDTH / part > 1.3 * best:
            step = (y1 - y0 - part) / (count - 1)
            for k in range(count):
                top = y1 - k * step
                recipes.append(dict(recipes[0], turned=True, box=(x0, y0 if k == count - 1 else top - part, x1, top)))
    return recipes


def _strips(src, words, size):
    """Lay word pictures out again on lines that fit the screen. Nothing is recognised or retyped."""
    scale, gap, leading = X4_LETTER / size, round(0.28 * X4_LETTER), 6
    lines, line, x = [], [], 0
    for word in words:
        pieces, wide = [], 0
        for page, box, base in word:
            im = src.cut(page, box, scale).convert("L")
            up = round((box[3] - base) * scale)          # pixels above the baseline
            if im.width > X4_WIDTH:
                k = X4_WIDTH / im.width
                im, up = im.resize((X4_WIDTH, max(1, round(im.height * k))), Image.LANCZOS), round(up * k)
            if pieces and wide + im.width > X4_WIDTH:      # too long for one line: break it where the PDF does
                if line and x + wide > X4_WIDTH:
                    lines.append(line)
                    line, x = [], 0
                lines.append(line + [(x + dx, u, i) for dx, u, i in pieces])
                line, x, pieces, wide = [], 0, [], 0
            pieces.append((wide, up, im))
            wide += im.width
        if line and x + wide > X4_WIDTH:
            lines.append(line)
            line, x = [], 0
        line = line + [(x + dx, u, i) for dx, u, i in pieces]
        x += wide + gap
    lines.append(line)
    rows = []
    for line in lines:
        above = max(u for _, u, _ in line)
        below = max(i.height - u for _, u, i in line)
        row = Image.new("L", (X4_WIDTH, above + below + leading), 255)
        for x, u, i in line:
            if x + i.width > X4_WIDTH:
                raise RuntimeError("a word does not fit on its line")
            row.paste(i, (x, above - u))
        rows.append(row)
    out = []
    for k in range(0, len(rows), X4_LINES):
        part = rows[k:k + X4_LINES]
        strip, y = Image.new("L", (X4_WIDTH, sum(r.height for r in part)), 255), 0
        for r in part:
            strip.paste(r, (0, y))
            y += r.height
        out.append(strip)
    return out


def _strips_once(src, words, size):
    """The strips of one paragraph, kept until the next paragraph asks."""
    if src.strips[0] is not words:
        src.strips = words, _strips(src, words, size)
    return src.strips[1]


def strip_recipes(src, words, size):
    size = round(size * 2) / 2            # fewer sizes mean fewer page renderings
    count = len(_strips_once(src, words, size))
    return [dict(how="lines", words=words, size=size, strip=k) for k in range(count)]


def make(src: Source, recipe) -> Image.Image:
    if recipe["how"] == "crop":
        box = recipe["box"]
        dpi = min(DPI, MOST * 72 / max(box[2] - box[0], box[3] - box[1]))
        return grey_if_possible(src.cut(recipe["page"], box, dpi / 72))
    if recipe["how"] == "fit":
        scale = _scale_to_fit(recipe["box"], recipe["size"], recipe["turned"])
        im = src.cut(recipe["page"], recipe["box"], scale * 2).convert("L")
        im = im.resize((max(1, min(X4_WIDTH if not recipe["turned"] else X4_HEIGHT, round(im.width / 2))),
                        max(1, min(X4_HEIGHT if not recipe["turned"] else X4_WIDTH, round(im.height / 2)))), Image.LANCZOS)
        return im.transpose(Image.ROTATE_90) if recipe["turned"] else im
    return _strips_once(src, recipe["words"], recipe["size"])[recipe["strip"]]
