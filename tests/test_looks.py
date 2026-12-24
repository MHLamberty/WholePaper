"""Signs whose drawing differs from their text must not be believed."""
from pathlib import Path

import pytest
import reportlab
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from simple import BODY, BOLD, ITALIC, page, put
from wholepaper.text import words

FONTS = Path(reportlab.__file__).parent / "fonts"


def liar(name, **swaps):
    """A font that draws other signs than its text says, like some publishers' fonts."""
    font = TTFont(name, str(FONTS / "Vera.ttf"))
    glyphs = font.face.charToGlyph
    font.face.charToGlyph = dict(glyphs) | {ord(a): glyphs[ord(b)] for a, b in swaps.items()}
    font.face.name = name.encode()                    # or reportlab uses one font file for both
    pdfmetrics.registerFont(font)
    return name


def believed(chars):
    return "".join(c.text for c in chars)


@pytest.mark.parametrize("says, draws", [("7", "±"), ("1", "°"), ("=", "/"), ("&", "©"), ("a", "≠"), ("o", "<"), ("-", "÷"), ("n", "*"),
                                         (":", "."), (":", "±"), (":", "÷"), (":", "="), (":", "·"), (";", ","), (";", "."), (";", "±")])
def test_wrong_signs_are_not_believed(tmp_path, says, draws):
    font = liar(f"{'Adv' if says == 'a' else ''}Liar{ord(says)}x{ord(draws)}", **{says: draws})      # stricter with that maker
    inv = page(tmp_path / "a.pdf", lambda c: put(c, 80, 600, "an angle of ", (says, font, 10, 0), " 30 follows"))
    assert believed(inv.chars) == "anangleof\ufffd30follows"
    assert any(t.picture for t in words(inv.chars, []))


@pytest.mark.parametrize("font", [BODY, ITALIC, BOLD, "Greek", "Times-Roman", "Times-Italic", "Times-Bold", "Helvetica", "Courier"])
def test_right_signs_are_believed(tmp_path, font):
    text = "".join(map(chr, range(33, 127)))
    inv = page(tmp_path / "a.pdf", lambda c: [put(c, 60, 700 - 40 * k, *[p for ch in text[k:k + 24] for p in ((ch, font, 11, 0), (" ", font, 11, 0))])
                                              for k in range(0, len(text), 24)])
    assert sorted(believed(inv.chars)) == sorted(text)


@pytest.mark.parametrize("ch", ":;")
def test_dots_that_stand_closer_together_are_believed(ch):
    """The upper dot is as high as the small letters, which differs between typefaces. Such a colon once became a picture."""
    import numpy as np
    from wholepaper import looks
    ink, above = looks._drawing(ch)
    gap = np.flatnonzero(ink.max(axis=1) < 0.1)
    gap = gap[(gap > 5) & (gap < above - 12)]
    cut = np.delete(ink, gap[2:2 + 2 * len(gap) // 3], axis=0)
    own, more = looks.judge(ch, cut, above - (len(ink) - len(cut)), looks.EM / 120)
    assert own > looks.ALIKE and more < looks.MORE_LONE


@pytest.mark.parametrize("says, bracket", [(":", "("), (";", ")"), (":", "["), (";", "]"), (":", "{"), (";", "}")])
def test_foot_of_a_tall_bracket_is_not_believed(says, bracket):
    """Fonts for formulas store the parts of tall brackets as ':' and ';'."""
    from wholepaper import looks
    ink, above = looks._drawing(bracket)
    foot = ink[len(ink) // 2:]
    for lift in (0, 20, 40):
        own, more = looks.judge(says, foot, len(foot) + lift - 20, looks.EM / 120)
        assert own < looks.ALIKE or more > looks.MORE, (own, more)


def test_letters_of_a_ligature_are_believed(tmp_path):
    from dataclasses import replace
    from wholepaper.inventory import open_pdf
    from wholepaper.looks import misdrawn
    inv = page(tmp_path / "a.pdf", lambda c: put(c, 80, 600, "a ± b"))
    chars = [c for c in inv.chars if c.text != "±"]
    one = next(c for c in inv.chars if c.text == "±")
    both = [replace(one, text="7", id=90), replace(one, text="1", id=91)]           # as PDFium reports one drawing for two letters
    assert misdrawn(open_pdf(tmp_path / "a.pdf")[0], chars + both) == set()
    assert misdrawn(open_pdf(tmp_path / "a.pdf")[0], chars + both[:1]) == {90}


def test_white_letters_on_black_are_believed(tmp_path):
    def draw(c):
        c.rect(70, 590, 300, 30, fill=1)
        c.setFillGray(1)
        put(c, 80, 600, "WHITE on black: 7 = 7")
    assert believed(page(tmp_path / "a.pdf", draw).chars) == "WHITEonblack:7=7"


def test_small_raised_and_large_signs_are_believed(tmp_path):
    inv = page(tmp_path / "a.pdf", lambda c: put(c, 80, 600, "x", ("2,7*", BODY, 5, 4), " and ", ("(", BODY, 30, -5), "a+b", (")", BODY, 30, -5)))
    assert "\ufffd" not in believed(inv.chars)


def test_each_sign_is_drawn_only_once_for_all_comparisons(monkeypatch):
    from collections import Counter
    from wholepaper import looks
    drawn, draw = Counter(), looks._drawing
    monkeypatch.setattr(looks, "_drawing", lambda ch: drawn.update(ch) or draw(ch))
    for f in vars(looks).values():
        if hasattr(f, "cache_clear"):
            f.cache_clear()
    for ch in "abcdefgh":
        ink, above = draw(ch)
        own, more = looks.judge(ch, ink, above, looks.EM / 120)
        assert own > 0.8 and more < 0
    assert set("abcdefgh=") <= set(drawn) and max(drawn.values()) == 1
