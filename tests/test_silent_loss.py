"""Ways in which a book was once wrong although every check passed. Each was found by trying to fool the program."""
import io
import re
import zipfile
from dataclasses import replace

import numpy as np
import pytest
import reportlab.pdfbase.ttfonts as ttfonts
from PIL import Image
from reportlab.lib.utils import ImageReader

from simple import BODY, page, put
from test_book import book
from wholepaper.book import Pic
from wholepaper.epub import write_epub
from wholepaper.inventory import open_pdf
from wholepaper.pictures import X4_WIDTH, Source, strip_recipes
from wholepaper.text import words
from wholepaper.verify import verify

WIDE = [("text", (58, 660, 500, 712))]


def made(tmp_path, *pages, kind="standard", change=None):
    """(book, text of the EPUB with its tags, problems found)"""
    b = book(tmp_path / "a.pdf", *pages)
    ledger = write_epub(b, tmp_path / "a.pdf", tmp_path / "a.epub", kind)
    if change:
        change(b, ledger)
    with zipfile.ZipFile(tmp_path / "a.epub") as z:
        text = "".join(z.read(n).decode() for n in sorted(z.namelist()) if re.search(r"part\d+\.xhtml", n))
    return b, text, verify(tmp_path / "a.epub", b, ledger, tmp_path / "a.pdf").problems


def pictures(b):
    return [p.box for p in b.pics()]


def test_long_word_in_x4_picture_text_is_not_cut(tmp_path):
    def draw(c):
        put(c, 60, 700, ("The data are at www.repository.org/", "Greek", 10, 0))
        put(c, 60, 688, ("cartilage-2019.final and more.", "Greek", 10, 0))
    b = book(tmp_path / "a.pdf", (draw, WIDE))
    words = []
    for w in b.paras()[0].words:
        words.append([(n, tuple(np.add(np.array([f(b.pages[n].chars[i].box[k] for i in t.ids) for k, f in enumerate((min, min, max, max))]),
                                       (-1, -1, 1, 1))), t.base) for n, t in w.pieces])
    src = Source(tmp_path / "a.pdf")
    recipes = strip_recipes(src, words, 10)
    dark = sum(int((np.asarray(i) < 128).sum()) for i in src.strips[1])
    loose = sum(int((np.asarray(src.cut(n, box, 2.8).convert("L")) < 128).sum()) for w in words for n, box, _ in w)
    assert recipes and all(i.width == X4_WIDTH for i in src.strips[1]) and dark > 0.97 * loose


def test_fraction_bar_between_two_lines_is_kept(tmp_path):
    def draw(c):
        put(c, 100, 703, "total force used")
        put(c, 100, 690, "total area used")
        c.line(98, 700.6, 185, 700.6)
    b, _, problems = made(tmp_path, (draw, [("text", (99, 702, 190, 712)), ("text", (99, 688, 190, 699))]))
    assert any(p[0] < 100 and p[2] > 184 and p[1] < 700.6 < p[3] for p in pictures(b)) and problems == []


def test_underline_is_kept_and_a_journal_rule_is_not(tmp_path):
    def draw(c):
        x = put(c, 100, 700, "important words here")
        c.line(100, 697, x, 697)
        c.line(60, 640, 550, 640)
        put(c, 60, 600, "Body text of the page.")
    b, text, problems = made(tmp_path, (draw, [("text", (99, 698, 230, 710)), ("text", (58, 597, 300, 610))]))
    assert "<u>important words here</u>" in text and pictures(b) == [] and problems == []


@pytest.mark.parametrize("code", ["0020", "00A0", "2009", "200B", "00AD", "D835", "202E", "FEFF"])
def test_drawn_sign_stored_as_blank(tmp_path, monkeypatch, code):
    real = ttfonts.makeToUnicodeCMap
    monkeypatch.setattr(ttfonts, "makeToUnicodeCMap", lambda name, sub: real(name, [int(code, 16) if u == 0x2212 else u for u in sub]))
    ttfonts.pdfmetrics.registerFont(ttfonts.TTFont("Greek" + code, ttfonts.pdfmetrics.getFont("Greek").face.filename))
    b, text, problems = made(tmp_path, (lambda c: put(c, 60, 700, ("Changed by \u22125 percent", "Greek" + code, 10, 0)), WIDE))
    x = 60 + ttfonts.pdfmetrics.stringWidth("Changed by ", "Greek" + code, 10)
    assert problems == [] and (any(p[0] < x + 2 and p[2] > x + 6 for p in pictures(b)) or "by -5 percent" in text)


def test_bold_by_outline_and_italic_by_slant(tmp_path):
    def draw(c):
        t = c.beginText(60, 700)
        t.setFont(BODY, 10)
        c.setLineWidth(0.5)
        t.textOut("plain ")
        t.setTextRenderMode(2)
        t.textOut("heavy")
        c.drawText(t)
        c.saveState()
        c.transform(1, 0, 0.25, 1, 60, 680)
        put(c, 0, 0, "leaning")
        c.restoreState()
    _, text, problems = made(tmp_path, (draw, WIDE))
    assert "<b>heavy</b>" in text and "<i>leaning</i>" in text and "plain" in text and problems == []


def test_narrow_gap_the_pdf_library_calls_a_space(tmp_path):
    chars = page(tmp_path / "a.pdf", lambda c: put(c, 60, 700, "ofthe")).chars        # an f leans over the space behind it
    chars[2] = replace(chars[2], space_before=1, box=(chars[1].box[2] + 0.8, *chars[2].box[1:]))
    assert ["".join(r.text for r in t.runs) for t in words(chars)] == ["of", "the"]


def test_barely_raised_digit_is_not_flattened(tmp_path):
    b, text, _ = made(tmp_path, (lambda c: put(c, 60, 700, "area of 10", ("3", BODY, 9.2, 1.7), " cells"), WIDE))
    assert "103" not in text and len(pictures(b)) == 1


def test_wrong_height_in_the_book_is_noticed(tmp_path):
    b = book(tmp_path / "a.pdf", (lambda c: put(c, 60, 700, "area of 10", ("3", BODY, 6.5, 4), " cells"), WIDE))
    for w in b.paras()[0].words:
        w.pieces = [(n, replace(t, runs=tuple(replace(r, shift=0) for r in t.runs))) for n, t in w.pieces]
    ledger = write_epub(b, tmp_path / "a.pdf", tmp_path / "a.epub")
    assert any("height" in p for p in verify(tmp_path / "a.epub", b, ledger, tmp_path / "a.pdf").problems)


def test_smooth_picture_is_kept(tmp_path):
    y, x = np.mgrid[0:400, 0:400]
    blob = (255 * (1 - 0.8 * np.exp(-((x - 200) ** 2 + (y - 200) ** 2) / 9000))).astype("uint8")
    buf = io.BytesIO()
    Image.fromarray(blob).convert("RGB").save(buf, "PNG")

    def draw(c):
        c.drawImage(ImageReader(io.BytesIO(buf.getvalue())), 60, 100, 480, 480)
        put(c, 60, 700, "Text above it.")
    b, _, problems = made(tmp_path, (draw, [("text", (58, 697, 200, 710))]))
    assert any(p[0] <= 61 and p[2] >= 539 for p in pictures(b)) and problems == []


def test_white_picture_is_no_content(tmp_path):
    def draw(c):
        c.drawImage(ImageReader(Image.new("RGB", (50, 50), "white")), 60, 100, 480, 480)
        put(c, 60, 700, "Text above it.")
    b, _, _ = made(tmp_path, (draw, [("text", (58, 697, 200, 710))]))
    assert pictures(b) == []


def test_drawn_slash_inside_a_letter_box(tmp_path):
    line = "we found that a = b holds when xyz is large"
    width = lambda s: ttfonts.pdfmetrics.stringWidth(s, BODY, 10)
    a, f = 60 + width("we found that a "), 60 + width("we found that a = b holds when ")

    def draw(c):
        put(c, 60, 700, line)
        c.setLineWidth(0.6)
        c.line(a + 2.5, 701.6, a + 5.8, 705)
    b, _, problems = made(tmp_path, (draw, [("text", (58, 697, f - 2, 710)), ("formula", (f - 1, 696, f + 18, 711)), ("text", (f + 20, 697, 400, 710))]))
    assert any(p[0] < a + 2.5 and p[2] > a + 5.8 for p in pictures(b)) and problems == []


def test_labels_at_the_top_of_pages_stay_with_their_tables(tmp_path):
    pages = [(lambda c, k=k: (put(c, 60, 740, f"Table {k}"), put(c, 60, 600, "Some words.")),
              [("text", (58, 737, 200, 750)), ("text", (58, 597, 200, 610))]) for k in (1, 2, 3)]
    b = book(tmp_path / "a.pdf", *pages)
    assert b.notes == [] and [p.text() for p in b.items if "Table" in p.text()] == ["Table 1", "Table 2", "Table 3"]


def test_two_columns_in_one_box_are_not_read_across(tmp_path):
    left = ["Group A was loaded at ten", "newtons for an hour and", "it failed after two days", "of rest in warm saline."]
    right = ["Group B was not loaded and", "it never failed at all in", "the four weeks that the", "whole study went on for."]

    def draw(c):
        for k in range(4):
            put(c, 60, 700 - 12 * k, left[k])
            put(c, 260, 700 - 12 * k, right[k])
    _, text, problems = made(tmp_path, (draw, [("text", (58, 655, 460, 712))]))
    plain = re.sub(r"<[^>]+>", " ", text)
    assert " ".join(left) in plain and " ".join(right) in plain and problems == []


def test_hebrew_keeps_its_looks(tmp_path):
    b, text, problems = made(tmp_path, (lambda c: put(c, 60, 700, ("Word \u05e9\u05dc\u05d5\u05dd here", "Greek", 10, 0)), WIDE))
    assert not re.search("[\u0590-\u05ff]", text) and len(pictures(b)) >= 1 and problems == []


def test_missing_page_and_wrongly_dropped_letter_are_noticed(tmp_path):
    page = (lambda c: (put(c, 60, 700, "This is not"), put(c, 60, 688, "significant.")), WIDE)
    book(tmp_path / "two.pdf", page, page)
    b = book(tmp_path / "one.pdf", page)
    ledger = write_epub(b, tmp_path / "one.pdf", tmp_path / "a.epub")
    assert any("pages" in p for p in verify(tmp_path / "a.epub", b, ledger, tmp_path / "two.pdf").problems)
    word = b.paras()[0].words[2]
    word.dropped = word.pieces[0][1].ids[-1]
    ledger = write_epub(b, tmp_path / "one.pdf", tmp_path / "a.epub")
    assert any("left out" in p for p in verify(tmp_path / "a.epub", b, ledger, tmp_path / "one.pdf").problems)


def test_links_are_kept_and_unsafe_ones_are_not(tmp_path):
    def draw(c):
        x = put(c, 60, 700, "See ")
        c.linkURL("https://doi.org/10.1/a?b=1&c=2", (x, 697, put(c, x, 700, "the data"), 710))
        c.linkURL("javascript:alert(1)", (60, 685, put(c, 60, 688, "bad"), 698))
    _, text, problems = made(tmp_path, (draw, WIDE))
    assert '<a href="https://doi.org/10.1/a?b=1&amp;c=2">the data</a>' in text and "javascript" not in text and problems == []


def test_filled_form_fields_are_shown(tmp_path):
    def draw(c):
        put(c, 60, 700, "Name of the reviewer")
        c.acroForm.textfield(name="a", value="Answer typed here", x=60, y=600, width=200, height=20, borderWidth=0)
    b, _, _ = made(tmp_path, (draw, WIDE))
    assert any(p[1] < 610 < p[3] for p in pictures(b))


def test_small_gap_after_a_raised_number_is_no_missing_space(tmp_path, monkeypatch):
    from wholepaper import inventory
    real = inventory.characters

    def draw(c):
        x = put(c, 60, 700, "Some names", ("1", BODY, 5.8, 3.9))
        put(c, x - 0.4, 700, "Department of tests")

    def guess(page, ink):                     # the PDF library sometimes supposes a space here
        chars = real(page, ink)
        return [replace(c, space_before=1) if c.text == "D" else c for c in chars]
    monkeypatch.setattr(inventory, "characters", guess)
    _, text, problems = made(tmp_path, (draw, WIDE))
    assert "</sup>Department" in text and problems == []


def test_raised_letter_close_to_a_space_does_not_fill_it(tmp_path):
    """After a raised letter, pdfium adds line breaks of its own, so the letter is not the space's direct neighbour."""
    def draw(c):
        x = put(c, 60, 700, "the loss of amn", ("1", BODY, 7, 4))
        put(c, x - 1.5, 700, " mutants grow")
    b, text, problems = made(tmp_path, (draw, WIDE))
    assert not any("\ufffd" in c.text for c in b.pages[0].chars) and problems == []
    assert "mutants grow" in text
