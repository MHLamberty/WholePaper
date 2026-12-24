"""Underlined words stay text. Some publishers underline every link, so each citation once became a small picture."""
import re
import zipfile

import pytest
from reportlab.pdfbase import ttfonts

from simple import BODY, put
from test_silent_loss import made, pictures
from wholepaper.epub import write_epub
from wholepaper.verify import verify

BLOCK = [("text", (58, 660, 500, 712))]


def line(c, x0, x1, y, w=0.5):
    c.setLineWidth(w)
    c.line(x0, y, x1, y)


def cited(c):
    """'known in detail [12,13]. More' with a line under each number, as PLOS prints it."""
    x = put(c, 60, 700, "known in detail [")
    a = put(c, x, 700, "12")
    b = put(c, a, 700, ",")
    d = put(c, b, 700, "13")
    put(c, d, 700, "]. More")
    line(c, x, a, 698.2)
    line(c, b, d, 698.2)


@pytest.mark.parametrize("kind", ["standard", "x4"])
def test_underlined_citation_stays_text(tmp_path, kind):
    b, text, problems = made(tmp_path, (cited, BLOCK), kind=kind)
    assert problems == [] and pictures(b) == []
    assert "known in detail [<u>12</u>,<u>13</u>]. More" in text


def test_long_underlined_address_stays_text(tmp_path):
    def draw(c):
        line(c, 60, put(c, 60, 700, "https://example.org/annurev.neuro.29.051605.113009/full/text"), 698)
        put(c, 60, 686, "and the next line of the entry follows closely.")
    b, text, problems = made(tmp_path, (draw, BLOCK))
    assert problems == [] and pictures(b) == [] and "<u>https://example.org/annurev" in text


def test_underline_runs_on_below_the_space_between_words(tmp_path):
    def draw(c):
        x = put(c, 60, 700, "shown (")
        e = put(c, x, 700, "Fig 2A")
        put(c, e, 700, ") here")
        line(c, x, e, 698)
    b, text, problems = made(tmp_path, (draw, BLOCK))
    assert problems == [] and pictures(b) == [] and "shown (<u>Fig 2A</u>) here" in text


@pytest.mark.parametrize("over", [-0.8, 0, 0.3])
def test_underline_runs_on_below_the_space_at_a_line_end(tmp_path, over):
    """'(Fig' at the end of a line and '2A)' on the next one: PLOS underlines the space too."""
    def draw(c):
        x = put(c, 60, 700, "with rapid tolerance (")
        c.drawString(x, 700, "Fig ", charSpace=-0.95)         # in their typeface the g touches the space
        e = x + c.stringWidth("Fig ", BODY, 10) - 3 * 0.95
        line(c, x, e + over, 698.5)
        put(c, 60, 688, "2A to 2D). A small part of them")
    b, text, problems = made(tmp_path, (draw, BLOCK))
    assert problems == [] and pictures(b) == [] and "tolerance (<u>Fig</u> 2A to 2D)" in text


@pytest.mark.parametrize("end", ["", " and more"])
def test_sign_stored_as_a_space_beside_an_underlined_word_is_kept(tmp_path, monkeypatch, end):
    real = ttfonts.makeToUnicodeCMap
    monkeypatch.setattr(ttfonts, "makeToUnicodeCMap", lambda name, sub: real(name, [32 if u == 0x2212 else u for u in sub]))
    ttfonts.pdfmetrics.registerFont(ttfonts.TTFont("GreekSpace", ttfonts.pdfmetrics.getFont("Greek").face.filename))
    def draw(c):
        e = put(c, 60, 700, ("see Fig", "GreekSpace", 10, 0))
        f = put(c, e, 700, ("\u2212", "GreekSpace", 10, 0))
        put(c, f, 700, (end, "GreekSpace", 10, 0))
        line(c, 60, f, 698.5)
    b, _, problems = made(tmp_path, (draw, BLOCK))
    e = 60 + ttfonts.pdfmetrics.stringWidth("see Fig", "GreekSpace", 10)
    assert problems == [] and any(p[0] < e + 2 and p[2] > e + 6 for p in pictures(b))


@pytest.mark.parametrize("name,draw", [
    ("fraction in a line", lambda c: [put(c, 60, 700, "rate "), put(c, 87, 705, ("ab", BODY, 7, 0)), put(c, 87, 695.5, ("cd", BODY, 7, 0)),
                                      line(c, 86, 97, 703), put(c, 100, 700, " is low")]),
    ("fraction on lines of its own", lambda c: [put(c, 100, 703, "total force used"), put(c, 100, 690, "total area used"), line(c, 98, 185, 700.6)]),
    ("double line", lambda c: [put(c, 60, 700, "tensor "), put(c, 100, 700, "x"), line(c, 100, 106, 698.4, 0.3), line(c, 100, 106, 696.4, 0.3)]),
    ("bar above", lambda c: [put(c, 60, 700, "mean "), put(c, 90, 700, "x"), line(c, 90, 96, 707.4)]),
    ("struck out", lambda c: [put(c, 60, 700, "old "), line(c, 84, put(c, 84, 700, "word"), 703)]),
    ("bar of a root below a word", lambda c: [put(c, 60, 700, "residual or prediction"), put(c, 90, 688, "1 - h"), line(c, 89, 111, 696.9, 0.4)]),
    ("bar over a letter below a word", lambda c: [put(c, 60, 700, "for an element"), put(c, 90, 688, "C"), line(c, 89.5, 98, 696.8, 0.5)]),
    ("longer than the words", lambda c: [put(c, 60, 700, "name"), line(c, 60, 160, 698)]),
])
def test_other_lines_are_not_taken_for_underlines(tmp_path, name, draw):
    b, text, problems = made(tmp_path, (draw, BLOCK))
    assert problems == [] and "<u>" not in text and pictures(b), name


def test_underline_goes_with_a_word_that_is_a_picture(tmp_path):
    def draw(c):
        x = put(c, 60, 700, "the value ")
        e = put(c, x, 700, "xy")
        line(c, x, e, 707.4)                        # a bar above makes it a picture
        line(c, x, e, 698)
        put(c, e, 700, " is small")
    b, text, problems = made(tmp_path, (draw, BLOCK))
    assert problems == [] and "<u>" not in text
    assert len(pictures(b)) == 1 and pictures(b)[0][1] < 697.8 and pictures(b)[0][3] > 707.6


def test_underline_missing_from_the_book_is_noticed(tmp_path):
    b, _, problems = made(tmp_path, (cited, BLOCK))
    assert problems == []
    ledger = write_epub(b, tmp_path / "a.pdf", tmp_path / "a.epub")
    with zipfile.ZipFile(tmp_path / "a.epub") as z:
        files = [(i, z.read(i)) for i in z.infolist()]
    with zipfile.ZipFile(tmp_path / "b.epub", "w") as z:
        for i, data in files:
            z.writestr(i, re.sub(rb"</?u>", b"", data))
    assert any("underline" in p for p in verify(tmp_path / "b.epub", b, ledger, tmp_path / "a.pdf").problems)


def test_underline_is_seen_in_x4_picture_text(tmp_path):
    def draw(c):
        x = put(c, 60, 700, ("\u03b8 is ", "Greek", 10, 0))         # Greek: the whole paragraph is a picture on the X4
        e = put(c, x, 700, "given")
        line(c, x, e, 697.6, 0.8)
    b, _, problems = made(tmp_path, (draw, BLOCK), kind="x4")
    ledger = write_epub(b, tmp_path / "a.pdf", tmp_path / "a.epub", "x4")
    boxes = [p[1] for r in ledger["images"].values() if r["how"] == "lines" for w in r["words"] for p in w]
    assert problems == [] and min(box[1] for box in boxes) < 697.2


def test_underlined_link_above_a_shorter_line_is_no_fraction(tmp_path):
    def draw(c):
        e = put(c, 60, 700, "https://doi.org/10.1016/s0896")
        line(c, 60, e, 698.2)
        c.linkURL("https://doi.org/10.1016/s0896", (60, 697, e, 710))
        put(c, 60, 688, "PMID: 107")
    b, text, problems = made(tmp_path, (draw, BLOCK))
    assert problems == [] and pictures(b) == [] and '<a href="https://doi.org/10.1016/s0896">https://doi.org/10.1016/s0896</a>' in text
