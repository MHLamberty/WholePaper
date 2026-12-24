"""Find signs whose drawing is not what the PDF says it is.

Some publishers' fonts store "\u00b1" under the code of "7", or "/" under "=". The text then looks plausible and is wrong.
So each sign is compared with a drawing of the character it claims to be. The comparison is a coarse one, made to tell
different signs apart in any typeface; what fails it is shown as a picture instead of being believed.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

EM, SIDE, BASE = 40, 64, 46      # letters are compared at 40 pixels to the em, on a square of 64 with the baseline at 46
SCALE = 300 / 72                 # resolution at which the page is drawn for this
# Limits found by looking at 7,911 signs from 30 papers.
ALIKE = 0.5                      # a sign less like its character than this is not believed
MORE = 0.22                      # nor one that is this much more like another sign
MORE_LONE = 0.12                 # the same for fonts with few signs from the maker known for wrong codes
ANY_SIZE = "()[]{}|*:;0123456789"  # brackets grow with what they hold, stars hang at any height, the upper dot of a colon is as high
                                   # as the small letters of its typeface, and old figures reach below the line
SAMPLES = 3
OTHERS = "\u00b1\u00b0\u00a9\u2260\u2192<>*/\u00b7=+.,"      # what wrong codes were found to hide


def _place(ink, above, scale):
    """The drawing, scaled and set on the baseline in the middle of the square."""
    h, w = max(1, round(ink.shape[0] * scale)), max(1, round(ink.shape[1] * scale))
    if h > 4 * SIDE or w > 4 * SIDE:
        return np.zeros((SIDE, SIDE))
    small = np.asarray(Image.fromarray((ink * 255).astype(np.uint8)).resize((w, h), Image.BOX if scale < 1 else Image.BILINEAR)) / 255
    out, top, left = np.zeros((SIDE, SIDE)), BASE - round(above * scale), (SIDE - w) // 2
    y0, y1, x0, x1 = max(top, 0), min(top + h, SIDE), max(left, 0), min(left + w, SIDE)
    if y0 < y1 and x0 < x1:
        out[y0:y1, x0:x1] = small[y0 - top:y1 - top, x0 - left:x1 - left]
    return out


def _soft(square):
    blurred = ndimage.gaussian_filter(square, 1.6)
    length = np.linalg.norm(blurred)
    return blurred / length if length else blurred


def _filled(ink):
    """The drawing alone, as tall or wide as the square allows."""
    rows, cols = np.flatnonzero(ink.max(axis=1) > 0.3), np.flatnonzero(ink.max(axis=0) > 0.3)
    if not len(rows):
        return np.zeros((SIDE, SIDE))
    ink = ink[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]
    return _place(ink, ink.shape[0], (BASE - 4) / max(ink.shape))


def _drawing(ch):
    """(ink, rows above the baseline) of a character in the typeface that comes with Pillow, 120 pixels to the em."""
    font = ImageFont.load_default(120)
    if ch == "\u2192":                                       # an arrow, which that typeface lacks
        ink = np.zeros((50, 100))
        ink[21:29, :96] = 1
        for k in range(25):
            ink[k, 71 + k:81 + k] = ink[49 - k, 71 + k:81 + k] = 1
        return ink, 60
    parts = "=/" if ch == "\u2260" else ch
    boxes = [font.getbbox(p, anchor="ms") for p in parts]
    x0, y0, x1, y1 = (f(b[k] for b in boxes) for k, f in enumerate((min, min, max, max)))
    image = Image.new("L", (x1 - x0 + 2, y1 - y0 + 2))
    for p in parts:
        ImageDraw.Draw(image).text((1 - x0, 1 - y0), p, fill=255, font=font, anchor="ms")
    return np.asarray(image) / 255, 1 - y0


@lru_cache(maxsize=None)
def _sign(ch):
    return _drawing(ch)


@lru_cache(maxsize=None)
def _model(ch, slant, any_size):
    """One character of that typeface, ready to be compared."""
    ink, above = _sign(ch)
    leaning = np.zeros((ink.shape[0], ink.shape[1] + ink.shape[0] // 4 + 1))
    for y, row in enumerate(ink):
        k = round(slant * (ink.shape[0] - y))
        leaning[y, k:k + len(row)] = row
    return _soft(_filled(leaning) if any_size else _place(leaning, above, EM / 120)).ravel()


@lru_cache(maxsize=None)
def _models(signs, any_size):
    """One column for each sign drawn upright, then one for each drawn slanted."""
    return np.array([_model(ch, slant, any_size) for slant in (0, 0.22) for ch in signs]).T


STILL = ((0, 0),)
SHIFTS = tuple((dy, dx) for dy in (-3, 0, 3) for dx in (-2, 0, 2))


def likeness(signs, ink, above, scale, any_size=False, shifts=SHIFTS) -> np.ndarray:
    """0 to 1 for each of `signs`. `ink` is the drawing (1 is full ink), its top `above` pixels over the baseline."""
    drawn = _soft(_filled(ink) if any_size else _place(ink, above, scale))
    moved = np.array([np.roll(drawn, s, (0, 1)).ravel() for s in shifts])
    return (moved @ _models(signs, any_size)).max(axis=0).reshape(2, len(signs)).max(axis=0)


def _in_two(ink) -> bool:
    """True if there is a gap between an upper and a lower part. The parts of tall brackets, often stored as ':' or ';', have none."""
    rows = np.flatnonzero(ink.max(axis=1) > 0.3)
    return len(rows) > 0 and rows[-1] - rows[0] + 1 > len(rows)


def judge(ch, ink, above, scale, shifts=SHIFTS) -> tuple[float, float]:
    """(how much it looks like `ch`, how much more it looks like the most similar of the signs that wrong codes hide)."""
    signs = ch + OTHERS.replace(ch, "")
    scores = likeness(signs, ink, above, scale, shifts=shifts)
    own = scores[0]
    if ch in ":;" and not _in_two(ink):
        return 0.0, float(scores[1:].max())
    if ch in ANY_SIZE:
        own = max(own, likeness(ch, ink, above, scale, True, shifts)[0])
    return float(own), float(scores[1:].max() - own)


def misdrawn(page, chars) -> set[int]:
    """Numbers of the visible characters that are drawn as something else than their text."""
    signs, letters = defaultdict(list), defaultdict(set)
    drawings = Counter(c.box for c in chars)
    for c in chars:
        if c.visible and len(c.text) == 1 and "!" <= c.text <= "~":
            signs[c.font, c.text].append(c)
            letters[c.font].add(c.text)
    # The letters of a ligature such as "fi" share one drawing, which looks like neither of them.
    usable = {k: [c for c in v if c.upright and c.size >= 4 and drawings[c.box] == 1][:SAMPLES] for k, v in signs.items()}
    if not any(usable.values()):
        return set()
    height = page.get_height()
    if height * page.get_width() * SCALE ** 2 > 6e7:          # a poster; its letters are judged by their fonts alone
        return set()
    image = np.asarray(page.render(scale=SCALE).to_pil().convert("L")) / 255
    out = set()
    for (font, ch), some in usable.items():
        lone = re.match("Adv", font) and len(letters[font]) <= 3
        doubt = lambda own, more: own < ALIKE or more > (MORE_LONE if lone else MORE)
        verdicts = []
        for c in some:
            x0, y0, x1, y1 = c.box
            left, right = max(int(x0 * SCALE) - 1, 0), int(x1 * SCALE) + 2
            top, bottom = max(int((height - y1) * SCALE) - 1, 0), int((height - y0) * SCALE) + 2
            part = image[top:bottom, left:right]
            if part.size < 4:
                continue
            ground = np.median(np.concatenate([part[0], part[-1], part[:, 0], part[:, -1]]))     # white letters on black count too
            ink = np.abs(part - ground)
            if ink.max() < 0.1:
                continue
            facts = ch, ink / ink.max(), (height - c.origin[1]) * SCALE - top, EM / (c.size * SCALE)
            own, more = judge(*facts, STILL)
            clear = own > ALIKE + 0.2 and more < 0          # no need to look closer
            verdicts.append(not clear and doubt(*judge(*facts)))
            if not verdicts[-1]:
                break
        if verdicts and all(verdicts):
            out |= {c.id for c in signs[font, ch]}
    return out
