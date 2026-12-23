"""Hard cases for the page checks."""
import pytest
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from papers import BODY, BUILDERS, H, trimmed
from wholepaper.checks import Block, check, is_furniture
from wholepaper.inventory import inventory, open_pdf, whole_letter
from wholepaper.repair import repair
from wholepaper.underline import underlined

LINE = "the mean value x of the sample was 10 m and the rest"


def page_with(path, draw):
    """One line of text, plus whatever `draw` adds with no character behind it."""
    c = canvas.Canvas(str(path), pagesize=letter)
    c.setFont(BODY, 10)
    c.drawString(80, 600, LINE)
    left = c.stringWidth("the mean value ", BODY, 10) + 80
    draw(c, left, c.stringWidth("x", BODY, 10))
    c.showPage()
    c.save()
    width = c.stringWidth(LINE, BODY, 10)
    return inventory(open_pdf(path), 0), [Block("line", "text", (79, 596, 81 + width, 611))]


def rule(c, x0, y0, x1, y1, w=0.4):
    c.setLineWidth(w)
    c.line(x0, y0, x1, y1)


MARKS = {
    "overbar": lambda c, x, w: rule(c, x, 606.6, x + w, 606.6),
    "strike": lambda c, x, w: rule(c, x - 1, 602.5, x + w + 1, 602.5),
    "drawn_minus": lambda c, x, w: rule(c, x + w + 0.8, 603, x + w + 2.6, 603),
    "dot_accent": lambda c, x, w: c.circle(x + w / 2, 607.4, 0.5, stroke=0, fill=1),
    "prime": lambda c, x, w: rule(c, x + w + 0.4, 605, x + w + 1.2, 608),
}


def test_plain_line_raises_no_alarm(tmp_path):
    inv, blocks = page_with(tmp_path / "a.pdf", lambda *a: None)
    assert not check(inv, blocks).any


@pytest.mark.parametrize("name", MARKS)
def test_tiny_mark_against_a_letter(tmp_path, name):
    inv, blocks = page_with(tmp_path / "a.pdf", MARKS[name])
    assert check(inv, blocks).ink_regions


def test_underline_is_known_by_its_letter(tmp_path):
    inv, blocks = page_with(tmp_path / "a.pdf", lambda c, x, w: rule(c, x, 598.6, x + w, 598.6))
    assert "".join(inv.chars[i].text for i in underlined(inv)) == "x" and not check(inv, blocks).any
    others = {c.id for c in inv.chars if c.id not in underlined(inv)}
    assert check(inv, blocks, others).any                # a letter not written as text does not answer for its line


@pytest.mark.parametrize("grey", [0.90, 0.94, 0.96, 0.97, 0.98, 0.99])
def test_faint_line(tmp_path, grey):
    def draw(c, *_):
        c.setStrokeColorRGB(grey, grey, grey)
        rule(c, 100, 400, 300, 450, 0.5)
    inv, blocks = page_with(tmp_path / "a.pdf", draw)
    assert check(inv, blocks).ink_regions


BODY_BOX = (54, 90, 560, 700)


@pytest.mark.parametrize("text,box,pages,expected", [
    ("Author et al.", (54, 752, 200, 762), 4, True),            # running header
    ("103", (300, 26, 312, 35), 1, True),                       # page number
    ("Author et al.", (54, 752, 200, 762), 2, False),           # too few pages
    ("We now show that", (54, 701, 560, 713), 4, False),        # first body line, joined to text
    ("Corresponding author: a@b.org", (54, 40, 300, 50), 1, False),
    ("42", (300, 400, 312, 410), 1, False),                     # number in the body
])
def test_furniture_rule(text, box, pages, expected):
    assert is_furniture(text, box, [BODY_BOX], pages, H, 9) is expected


def test_repeated_first_line_high_on_page():
    body = (54, 90, 560, 738)
    line = (54, 740, 560, 750)   # inside the top margin band, normal line spacing
    assert not is_furniture("Lemma. Suppose that", line, [body], 4, H, 9)


def test_text_outside_the_page_is_not_visible(tmp_path):
    inv, blocks = page_with(tmp_path / "a.pdf", lambda c, *_: c.drawString(80, H + 40, "printer note"))
    f = check(inv, blocks)
    assert f.hidden_chars == len("printernote") and not f.any


def test_crop_touching_a_placed_line_is_not_cut(tmp_path):
    """The crop's top edge runs through letters that are already kept as text."""
    inv, blocks = page_with(tmp_path / "a.pdf", lambda c, *_: c.rect(100, 560, 80, 30))
    assert not check(inv, blocks + [Block("figure", "crop", (90, 550, 190, 602))]).cut_crops


def test_crop_through_its_own_drawing_is_cut(tmp_path):
    inv, blocks = page_with(tmp_path / "a.pdf", lambda c, *_: c.rect(100, 540, 80, 40))
    assert check(inv, blocks + [Block("figure", "crop", (90, 550, 190, 590))]).cut_crops


def test_crop_grows_to_its_drawing_and_no_further(tmp_path):
    inv, blocks = page_with(tmp_path / "a.pdf", lambda c, *_: c.rect(100, 540, 80, 40))
    fixed = repair(inv, blocks + [Block("figure", "crop", (110, 550, 170, 570))])
    x0, y0, x1, y1 = next(b.box for b in fixed if b.kind == "crop")
    assert x0 < 100 and y0 < 540 and x1 > 180 and y1 > 580
    assert x0 > 95 and y0 > 535 and x1 < 185 and y1 < 585
    assert not check(inv, fixed).any


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_shifted_or_rotated_page_keeps_its_text(tmp_path, rotation):
    """The visible area starts away from the PDF's own corner, as in many publisher files."""
    def draw(c, *_):
        c.setCropBox((63, 36, 580, 756))
        c.setPageRotation(rotation)
    inv, _ = page_with(tmp_path / "a.pdf", draw)
    assert all(c.visible for c in inv.chars)
    width, height = inv.doc[0].get_size()
    box = [f(c.box[i] for c in inv.chars) for i, f in enumerate((min, min, max, max))]
    assert box[0] > 0 and box[1] > 0 and box[2] < width and box[3] < height
    assert not check(inv, [Block("line", "text", tuple(box))]).any


PAGES = [("two_column", n) for n in range(4)] + [("maths", n) for n in range(2)] + [
    ("table_box_photo", 0), ("mpl_page", 0), ("awkward", 0)]


@pytest.mark.parametrize("name,n", PAGES)
def test_removed_block_is_noticed(tmp_path, name, n):
    path = tmp_path / "a.pdf"
    blocks = BUILDERS[name](path)[n]
    inv = inventory(open_pdf(path), n)
    assert not check(inv, blocks).any
    for b in blocks:
        assert check(inv, [o for o in blocks if o is not b]).any, b.name


def test_trimmed_table_is_noticed(tmp_path):
    truth = BUILDERS["table_box_photo"](tmp_path / "a.pdf")[0]
    inv = inventory(open_pdf(tmp_path / "a.pdf"), 0)
    table = next(b for b in truth if b.name == "table")
    for side in range(4):
        assert check(inv, [b for b in truth if b is not table] + [trimmed(table, side, 0.1)]).any


def test_character_kept_as_text_only_when_listed(tmp_path):
    """A character inside a text box counts as text only if it was really written as text."""
    inv, blocks = page_with(tmp_path / "a.pdf", lambda *a: None)
    ids = {c.id for c in inv.chars}
    assert not check(inv, blocks, ids).any
    f = check(inv, blocks, ids - {3})
    assert [c.id for c in f.unplaced_chars] == [3] and f.ink_regions


def test_character_details(tmp_path):
    def draw(c, *_):
        c.setFont("DejaVuSerif-Italic", 14)
        c.drawString(100, 500, "It")
        c.saveState()
        c.translate(300, 300)
        c.rotate(90)
        c.drawString(0, 0, "up")
        c.restoreState()
    inv, _ = page_with(tmp_path / "a.pdf", draw)
    first, slanted, turned = inv.chars[0], inv.chars[-4], inv.chars[-1]
    assert not first.italic and first.upright and abs(first.size - 10) < 0.1 and abs(first.origin[1] - 600) < 0.1
    assert slanted.text == "I" and slanted.italic and abs(slanted.size - 14) < 0.1
    assert turned.text == "p" and not turned.upright
    word = [c for c in inv.chars if c.text == "m"][0]       # "the mean": m starts a word
    assert word.space_before and not inv.chars[word.id + 1].space_before


def test_letters_returned_in_two_halves_are_joined():
    assert whole_letter("\ud835", "\udc4a") == "\U0001d44a"
    assert whole_letter("", "\udc4a") == "\ufffd"


def test_rule_beside_a_picture_word_is_still_a_plain_rule(tmp_path):
    inv, blocks = page_with(tmp_path / "a.pdf", lambda c, *_: c.line(80, 585, 300, 585))
    assert not check(inv, blocks + [Block("word", "crop", (90, 598, 110, 608))]).any
    assert check(inv, blocks + [Block("table", "crop", (90, 520, 110, 570))]).any


def test_ink_detection_matches_a_plain_window_filter():
    import numpy as np
    from scipy import ndimage

    from wholepaper.inventory import INK_STEP, marks
    rng = np.random.default_rng(0)
    a = (240 + rng.integers(0, 2, (90, 70, 3))).astype(np.uint8)
    a[20:40, 10:30, 1] = 90
    a[0, 0] = a[-1, -1] = 0
    b = a.astype(int)
    span = ndimage.maximum_filter(b, (3, 3, 1)) - ndimage.minimum_filter(b, (3, 3, 1))
    assert (marks(a) == (span.max(axis=2) >= INK_STEP)).all() and marks(a).any() and not marks(a).all()


def test_top_edge_of_a_framed_figure_is_not_a_header_rule(tmp_path):
    """The layout model found only the left part of a wide figure at the top of the page."""
    def draw(c, *_):
        c.setLineWidth(0.8)
        c.rect(60, 640, 490, 100)
        c.rect(80, 660, 100, 40, fill=1)
    inv, blocks = page_with(tmp_path / "a.pdf", draw)
    fixed = repair(inv, blocks + [Block("picture", "crop", (59, 639, 250, 738))])
    assert not [b for b in fixed if b.name == "rule"]
    assert any(b.box[0] < 61 and b.box[2] > 549 and b.box[3] > 739 for b in fixed if b.kind == "crop")


def test_letter_sticking_out_of_its_formula_is_not_given_to_the_text_below(tmp_path):
    inv, blocks = page_with(tmp_path / "a.pdf", lambda c, *_: (c.drawString(200, 635, "E = m"), c.drawString(230, 618, "k")))
    low = next(c for c in inv.chars if c.text == "k")
    fixed = repair(inv, blocks + [Block("formula", "crop", (198, low.box[3] - 1, 240, 647))])
    formula = next(b for b in fixed if b.name == "formula")
    assert formula.box[1] <= low.box[1] and next(b for b in fixed if b.kind == "text").box[3] < 612


def test_equation_that_the_layout_model_missed_becomes_one_picture(tmp_path):
    from dataclasses import replace
    inv, blocks = page_with(tmp_path / "a.pdf", lambda c, *_: (c.drawString(100, 500, "F = ("), c.drawString(160, 500, "T - u"), c.drawString(200, 500, ")"), c.drawString(400, 500, "(27)")))
    for k, c in enumerate(inv.chars):
        if c.text in "()" and c.box[0] < 300 and c.box[1] < 550:
            inv.chars[k] = replace(c, box=(c.box[0], 485, c.box[2], 515), origin=(c.origin[0], 515))
    fixed = repair(inv, blocks)
    made = [b for b in fixed if b.box[1] < 550]
    assert [(b.name, b.kind) for b in made] == [("formula", "crop")]
    assert made[0].box[0] < 101 and made[0].box[2] > 415
