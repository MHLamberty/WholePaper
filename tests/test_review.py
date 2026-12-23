"""Pages on which an independent review of the rules found real text in the wrong place."""
from dataclasses import replace

from papers import BODY
from simple import page, put
from test_book import book, lines, said
from wholepaper.checks import Block
from wholepaper.inventory import inventory, open_pdf
from wholepaper.order import reading_order
from wholepaper.repair import repair
from wholepaper.text import _hangs, _lines


def at(x0, y, x1, n=1, name="text", lead=12):
    return name, (x0 - 2, y - 3 - lead * (n - 1), x1, y + 10)


def big(c, y, text, size=18):
    put(c, 60, y, (text, BODY, size, 0))


def everything(items):
    return " | ".join(said(i) for i in items)


def test_footnotes_that_count_like_pages_stay_in_the_text(tmp_path):
    def sheet(n):
        def draw(c):
            lines(c, 60, 700, "Left column text is here.")
            put(c, 60, 80, (str(n + 1), BODY, 5, 3), (" The code is at example.org for all.", BODY, 8, 0))
            lines(c, 320, 700, "Right column text is here.")
            lines(c, 320, 80, "End of page %s in the deep zone." % "abc"[n])
        return draw, [at(60, 700, 280), at(60, 80, 300, name="footnote" if n else "text"), at(320, 700, 560), at(320, 80, 560)]
    b = book(tmp_path / "a.pdf", *[sheet(n) for n in range(3)])
    assert everything(b.items).count("The code is at") == 3 and everything(b.items).count("in the deep zone") == 3


def test_body_line_beside_a_page_number_stays_in_the_text(tmp_path):
    def sheet(n):
        def draw(c):
            lines(c, 60, 700, "Left column text is here.")
            lines(c, 60, 60, "End of page %s in the deep zone." % "abc"[n])
            put(c, 540, 58, str(n + 11))
        return draw, [at(60, 700, 280), at(60, 60, 300), at(540, 58, 560, name="page_footer")]
    b = book(tmp_path / "a.pdf", *[sheet(n) for n in range(3)])
    assert everything(b.items).count("in the deep zone") == 3


def test_project_homepage_or_database_name_does_not_cost_the_title(tmp_path):
    for k, after in enumerate(("Jane Doe, John Roe. Project homepage: https://example.org/strain",
                               "Background: strain matters. Methods: PubMed and ScienceDirect were searched for all the papers.")):
        def draw(c):
            big(c, 740, "Learning Strain Fields from Images")
            lines(c, 60, 700, after)
            big(c, 600, "1 Introduction", 14)
            lines(c, 60, 580, *["The strain in soft tissue matters for many uses."] * 12)
        b = book(tmp_path / f"{k}.pdf", (draw, [("section_header", (58, 735, 420, 758)), at(60, 700, 560), ("section_header", (58, 597, 200, 614)), at(60, 580, 500, 12)]))
        assert b.title == "Learning Strain Fields from Images" and after in everything(b.items)


def test_placeholder_is_not_a_title(tmp_path):
    def draw(c):
        big(c, 740, "Learning Strain Fields from Images")
        lines(c, 60, 600, *["The strain in soft tissue matters for many uses."] * 3)
        c.setTitle("Unbekannt")
    assert book(tmp_path / "a.pdf", (draw, [("section_header", (58, 735, 420, 758)), at(60, 600, 500, 3)])).title == "Learning Strain Fields from Images"


def test_references_beginning_with_a_small_letter_stay_apart(tmp_path):
    def draw(c):
        lines(c, 60, 700, "Setton, L.A., 1999. Altered mechanics. 7, 2-14.", "https://doi.org/10.1053/joca.1998.0170")
        lines(c, 60, 670, "van Turnhout, M.C., 2010. Collagen. J. Biomech.", "https://doi.org/10.1016/j.jbiomech.2010.01.009")
        lines(c, 60, 640, "de Visser, S.K., 2008. Strain and water. 5, 6.")
    b = book(tmp_path / "a.pdf", (draw, [at(60, 700, 500, 2, "list_item"), at(60, 670, 500, 2, "list_item"), at(60, 640, 500, 1, "list_item")]))
    assert len(b.items) == 3


def test_bullet_and_keywords_are_not_joined_to_the_next_column(tmp_path):
    for k, (text, kind) in enumerate((("\u2022 short scan time", "list_item"), ("Keywords: cartilage, strain, MRI", "text"))):
        def draw(c):
            lines(c, 60, 700, "The method has these merits.")
            lines(c, 60, 660, text)
            lines(c, 320, 700, "The samples were taken from a knee.")
        b = book(tmp_path / f"{k}.pdf", (draw, [at(60, 700, 280), at(60, 660, 280, name=kind), at(320, 700, 560)]))
        assert said(b.items[-1]) == "The samples were taken from a knee."


def test_last_lines_of_two_columns_are_not_headings():
    left, right = (54, 294), (318, 558)
    box = lambda side, top, low: (side[0], low, side[1], top)
    boxes = [box(left, 740, 520), box(left, 512, 500), box(right, 740, 520), box(right, 512, 500),
             (54, 300, 558, 480), (54, 280, 558, 296), box(left, 260, 60), box(right, 260, 60)]
    assert reading_order(boxes) == list(range(8)) == reading_order(boxes, [10 * k for k in range(8)])


def test_raised_letters_before_addresses_in_tight_lines(tmp_path):
    for size, lead in ((8, 9), (9, 10), (10, 12)):
        def draw(c):
            for k, (n, t) in enumerate((("a", "Department of Bone, Paris"), ("b", "Department of Skin, Rome"), ("c", "Department of Knee, Bonn"))):
                put(c, 60, 700 - lead * k, (n, BODY, size * 0.65, 4), (t, BODY, size, 0))
        inv = page(tmp_path / f"{size}.pdf", draw)
        assert ["".join(c.text for c in sorted(r, key=lambda c: c.origin[0]))[:2] for _, _, r in _lines(inv.chars)] == ["aD", "bD", "cD"]


def tall(inv):
    for k, c in enumerate(inv.chars):
        if c.text in "()":
            y = c.origin[1]
            inv.chars[k] = replace(c, box=(c.box[0], y - 10, c.box[2], y + 15), origin=(c.origin[0], y + 15))
    return inv


def one(path, draw):
    page(path, draw)
    return inventory(open_pdf(path), 0)


def test_missed_equation_does_not_take_text_from_the_other_column(tmp_path):
    def draw(c):
        lines(c, 60, 560, "Left text goes on.")
        lines(c, 90, 600, "F = (")
        lines(c, 130, 600, "T - u")
        lines(c, 170, 600, ")")
        lines(c, 320, 600, "This line of the right column was missed.")
    inv = tall(one(tmp_path / "a.pdf", draw))
    made = repair(inv, [Block(*(lambda n, b: (n, "text", b))(*at(60, 560, 280)))])
    formula = [b for b in made if b.name == "formula"]
    assert len(formula) == 1 and formula[0].box[2] < 200
    assert any(b.kind == "text" and b.box[0] > 310 for b in made)


def test_missed_prose_with_a_tall_bracket_stays_text(tmp_path):
    inv = tall(one(tmp_path / "a.pdf", lambda c: lines(
        c, 60, 700, "The first line of the missed text is here,", "and the load ( F / A ) is then known to all,", "so that the third line can end the thought.")))
    made = repair(inv, [])
    assert {b.kind for b in made} == {"text"} and len(made) <= 3                          # the pieces of the line are together again


def test_missed_line_under_an_equation_is_not_torn_apart(tmp_path):
    def draw(c):
        lines(c, 60, 730, "The stress in the tissue is given by the law")
        lines(c, 150, 700, "s = E e + p I")
        lines(c, 60, 684, "where E is the stiffness of the tissue and p is the pressure.")
    inv = one(tmp_path / "a.pdf", draw)
    made = repair(inv, [Block("text", "text", (58, 727, 400, 740)), Block("formula", "crop", (140, 691, 260, 712))])
    assert next(b for b in made if b.name == "formula").box[1] > 688


def test_small_abstract_at_the_top_is_not_a_footnote(tmp_path):
    def draw(c):
        big(c, 740, "Strain in Cartilage")
        for k in range(6):
            put(c, 60, 700 - 11 * k, ("The abstract is set in small type and goes", BODY, 8.5, 0))
        lines(c, 320, 700, *["The introduction starts here at once."] * 14)
    b = book(tmp_path / "a.pdf", (draw, [("section_header", (58, 735, 420, 758)), ("text", (58, 642, 300, 710)), at(320, 700, 560, 14)]))
    assert b.items[1].kind == "p"


def test_letters_of_a_font_with_a_wrong_size_do_not_count_as_tall(tmp_path):
    inv = page(tmp_path / "a.pdf", lambda c: put(c, 60, 700, "word"))
    assert not any(_hangs(replace(c, size=1.0)) for c in inv.chars)
