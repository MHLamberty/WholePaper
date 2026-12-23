"""Pages to a book: running headers, joined paragraphs, floats, hyphens and scans."""
import io

import pytest
from PIL import Image
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from simple import BODY, put
from wholepaper.book import Para, Pic, make_book
from wholepaper.checks import Block
from wholepaper.inventory import open_pdf
from wholepaper.pages import read_page


def book(path, *pages, **options):
    """Each page is (draw, [(name, box), ...]): the drawing and what a layout model would report."""
    c = canvas.Canvas(str(path), pagesize=letter)
    for draw, _ in pages:
        draw(c)
        c.showPage()
    c.save()
    doc = open_pdf(path)
    kinds = {"page_header": "furniture", "page_footer": "furniture", "picture": "crop", "formula": "crop"}
    data = [read_page(doc, n, [Block(name, kinds.get(name, "text"), box) for name, box in blocks])
            for n, (_, blocks) in enumerate(pages)]
    b = make_book(data, doc.get_metadata_dict(), **options)
    # Every visible character ends up in exactly one place.
    for d in data:
        text = [i for p in b.paras() for w in p.words for n, t in w.pieces if n == d.index for i in t.ids]
        assert len(text) == len(set(text))
        loose = [c for c in d.chars if c.visible and c.id not in set(text)]
        areas = [p.box for p in b.pics() if p.page == d.index]
        assert all(any(a[0] <= max(0, (c.box[0] + c.box[2]) / 2) <= a[2] and a[1] <= (c.box[1] + c.box[3]) / 2 <= a[3]
                       for a in areas) for c in loose)
    return b


def said(item):
    return f"[{item.name}]" if isinstance(item, Pic) else item.text()


def lines(c, x, y, *text, lead=12):
    for k, t in enumerate(text):
        put(c, x, y - lead * k, t)


def test_paragraph_continues_past_a_figure_into_the_next_column(tmp_path):
    def draw(c):
        lines(c, 60, 700, "The cartilage was loaded and", "then the load was held while")
        c.rect(320, 600, 200, 100)
        lines(c, 320, 580, "Figure 1. The set-up.")
        lines(c, 320, 500, "images were taken again.", "This took one hour.")
    b = book(tmp_path / "a.pdf", (draw, [
        ("text", (58, 685, 230, 710)), ("picture", (319, 599, 521, 701)),
        ("caption", (318, 577, 450, 590)), ("text", (318, 485, 470, 510))]))
    assert [said(i) for i in b.items] == [
        "The cartilage was loaded and then the load was held while images were taken again. This took one hour.",
        "[picture]", "Figure 1. The set-up."]


def test_equation_keeps_its_place_inside_a_sentence(tmp_path):
    def draw(c):
        lines(c, 60, 700, "The stress is then")
        lines(c, 100, 670, "s = E e")
        lines(c, 60, 640, "where E is the stiffness.")
    b = book(tmp_path / "a.pdf", (draw, [
        ("text", (58, 697, 200, 710)), ("formula", (90, 665, 160, 682)), ("text", (58, 637, 220, 650))]))
    assert [said(i) for i in b.items] == ["The stress is then", "[formula]", "where E is the stiffness."]


def test_running_header_and_page_number_move_to_the_notes(tmp_path):
    def sheet(n):
        def draw(c):
            put(c, 60, 760, "Journal of Tests")
            put(c, 300, 30, str(n + 7))
            put(c, 60, 700, f"Body text of page {n}.")
            if n == 0:
                put(c, 60, 45, "Received 3 May")
        blocks = [("page_header", (58, 757, 200, 770)), ("page_footer", (298, 27, 320, 40)), ("text", (58, 697, 250, 710))]
        return draw, blocks + ([("page_footer", (58, 42, 200, 55))] if n == 0 else [])
    b = book(tmp_path / "a.pdf", *[sheet(n) for n in range(3)])
    assert [said(i) for i in b.items] == [f"Body text of page {n}." for n in range(3)]
    assert [said(i) for i in b.details] == ["Received 3 May"]
    assert [said(i) for i in b.notes] == [f"Journal of Tests {n}" for n in (7, 8, 9)]


def test_header_seen_once_stays_in_the_text(tmp_path):
    def sheet(n):
        return (lambda c: (put(c, 60, 760, ["Lemma one", "Odd words", "Other"][n]), put(c, 60, 700, "Body text."))), [
            ("page_header", (58, 757, 200, 770)), ("text", (58, 697, 250, 710))]
    b = book(tmp_path / "a.pdf", *[sheet(n) for n in range(3)])
    assert "Odd words" in [said(i) for i in b.items] and not b.notes


def test_line_end_hyphens(tmp_path):
    def draw(c):
        lines(c, 60, 700, "We used a well-known load. The defor-", "mation of this well-", "known tissue and the X-",
              "Ray data agree.")
    b = book(tmp_path / "a.pdf", (draw, [("text", (58, 660, 300, 712))]))
    assert said(b.items[0]) == "We used a well-known load. The deformation of this well-known tissue and the X-Ray data agree."
    assert b.hyphens == ["defor-mation"]


def test_new_paragraph_inside_one_block(tmp_path):
    def draw(c):
        lines(c, 60, 700, "First paragraph is short", "and it ends here.")
        lines(c, 72, 676, "Second one is indented")
        lines(c, 60, 664, "and goes on.")
    b = book(tmp_path / "a.pdf", (draw, [("text", (58, 660, 300, 712))]))
    assert [said(i) for i in b.items] == ["First paragraph is short and it ends here.", "Second one is indented and goes on."]


def test_scanned_page_is_kept_whole(tmp_path):
    def draw(c):
        im = Image.effect_noise((600, 800), 60)
        buf = io.BytesIO()
        im.save(buf, "PNG")
        t = c.beginText(60, 700)
        t.setTextRenderMode(3)
        t.setFont(BODY, 10)
        t.textLine("hidden words from a scanner")
        c.drawText(t)
        c.drawImage(ImageReader(buf), 0, 0, *letter)
    b = book(tmp_path / "a.pdf", (draw, [("text", (58, 697, 250, 710))]))
    assert [said(i) for i in b.items] == ["[page]"] and b.items[0].box == (0, 0, 612, 792)


def test_sideways_text_becomes_a_picture(tmp_path):
    def draw(c):
        put(c, 60, 700, "Normal text here.")
        c.translate(40, 200)
        c.rotate(90)
        put(c, 0, 0, "arXiv stamp on the side")
    b = book(tmp_path / "a.pdf", (draw, [("text", (58, 697, 250, 710)), ("page_header", (28, 198, 44, 330))]))
    assert sorted(said(i) for i in b.items) == ["Normal text here.", "[sideways]"]


def test_word_with_a_drawn_bar_is_a_picture_in_its_sentence(tmp_path):
    def draw(c):
        x = put(c, 60, 700, "the mean ")
        w = put(c, x, 700, "x")
        c.setLineWidth(0.5)
        c.line(x, 707.5, w, 707.5)
        put(c, w, 700, " of all samples")
    b = book(tmp_path / "a.pdf", (draw, [("text", (58, 697, 250, 709))]))
    assert [said(i) for i in b.items] == ["the mean \ufffc of all samples"]


def test_heading_levels_and_title(tmp_path):
    def draw(c):
        put(c, 60, 740, ("A Study of Tissue", BODY, 18, 0))
        put(c, 60, 700, "1 Introduction")
        put(c, 60, 660, "1.2 Earlier work")
        put(c, 60, 620, "Text.")
    b = book(tmp_path / "a.pdf", (draw, [("section_header", (58, 735, 300, 758)), ("section_header", (58, 697, 200, 710)),
                                        ("section_header", (58, 657, 200, 670)), ("text", (58, 617, 200, 630))]))
    assert b.title == "A Study of Tissue"
    assert [(i.kind, i.level) for i in b.items] == [("h", 1), ("h", 2), ("h", 3), ("p", 0)]


def test_one_picture_word_does_not_disturb_its_neighbours(tmp_path):
    """The whole line is one text object, so its other letters are masked one by one."""
    def draw(c):
        x = put(c, 60, 700, "Some long sentence with one odd word qux and a tail of more words")
        bar = 60 + c.stringWidth("Some long sentence with one odd word ", BODY, 10)
        c.line(bar, 709, bar + 15, 709)
        assert x < 500
    b = book(tmp_path / "a.pdf", (draw, [("text", (58, 697, 500, 709))]))
    assert [said(i) for i in b.items] == ["Some long sentence with one odd word \ufffc and a tail of more words"]


def test_unusual_word_between_tight_neighbours(tmp_path):
    """Letters of the lines above and below reach into the word's picture."""
    def draw(c):
        lines(c, 60, 700, "gypsy jumpy gyp quay", "tilde", "bdfhkl bdfhkl bdfhkl", lead=9.5)
        c.setFont(BODY, 10)
        c.drawString(61, 691.5, "~")
    b = book(tmp_path / "a.pdf", (draw, [("text", (58, 672, 300, 709))]))
    assert [said(i) for i in b.items] == ["gypsy jumpy gyp quay \ufffc bdfhkl bdfhkl bdfhkl"]


def test_figure_label_seen_as_a_heading_does_not_split_a_sentence(tmp_path):
    def draw(c):
        lines(c, 60, 700, "Only the 0.50 mm loading")
        c.rect(320, 600, 200, 100)
        lines(c, 320, 585, "FIGURE 4")
        lines(c, 320, 570, "Maps of all samples.")
        lines(c, 320, 500, "condition is shown.")
    b = book(tmp_path / "a.pdf", (draw, [
        ("text", (58, 697, 230, 710)), ("picture", (319, 599, 521, 701)), ("section_header", (318, 582, 400, 595)),
        ("caption", (318, 567, 450, 580)), ("text", (318, 497, 470, 510))]))
    assert [said(i) for i in b.items] == [
        "Only the 0.50 mm loading condition is shown.", "[picture]", "FIGURE 4 Maps of all samples."]
    assert b.items[2].kind == "caption"


def test_real_hyphens_are_kept_when_in_doubt(tmp_path):
    def draw(c):
        lines(c, 60, 700, "A complex image. We saw complex-", "valued data, MRI-", "derived strain, digital-image-",
              "correlation and defor-", "mation.")
    b = book(tmp_path / "a.pdf", (draw, [("text", (58, 648, 300, 712))]))
    assert said(b.items[0]) == ("A complex image. We saw complex-valued data, MRI-derived strain, "
                                "digital-image-correlation and deformation.")
    assert b.hyphens == ["defor-mation"]


def test_address_broken_over_a_line_has_no_space(tmp_path):
    def draw(c):
        lines(c, 60, 700, "See 47 (9), 2123. doi:10.1177/", "0363546519 and doi:10.1016/j.", "knee.2007.02.001 or this/",
              "that.")
    b = book(tmp_path / "a.pdf", (draw, [("text", (58, 660, 300, 712))]))
    assert said(b.items[0]) == "See 47 (9), 2123. doi:10.1177/0363546519 and doi:10.1016/j.knee.2007.02.001 or this/ that."


def test_side_panel_before_the_title_moves_to_the_details(tmp_path):
    def draw(c):
        put(c, 40, 740, "EDITED BY")
        lines(c, 40, 720, "A. Person")
        put(c, 200, 740, ("Strain in Tissue", BODY, 18, 0))
        for k in range(8):
            lines(c, 200, 700 - 12 * k, "this is the abstract of the paper.")
    b = book(tmp_path / "a.pdf", (draw, [
        ("section_header", (38, 737, 120, 750)), ("text", (38, 717, 120, 730)),
        ("section_header", (198, 735, 400, 756)), ("text", (198, 610, 420, 712))]))
    assert said(b.items[0]) == "Strain in Tissue" and len(b.items) == 2
    assert [said(i) for i in b.details] == ["EDITED BY", "A. Person"]
    assert all(i.level > 3 for i in b.details if i.kind == "h")


def test_text_the_model_missed_stays_text(tmp_path):
    def draw(c):
        lines(c, 60, 700, "KEYWORDS and more")
        lines(c, 60, 600, "Body text.")
    b = book(tmp_path / "a.pdf", (draw, [("text", (58, 597, 200, 610))]))
    assert [said(i) for i in b.items] == ["KEYWORDS and more", "Body text."]


def test_a_page_without_a_title_is_called_by_its_first_words(tmp_path):
    text = [f"Sentence number {k} says that the tissue was loaded again." for k in range(12)]
    b = book(tmp_path / "a.pdf", (lambda c: lines(c, 60, 700, *text), [("text", (58, 550, 500, 712))]))
    assert b.title == "Sentence number 0 says that the tissue was loaded again. Sentence number 1 says…"


# From a review of 51 real pages -------------------------------------------------------------------------------------

def sheets(n, *bodies, header="", foot=None, gap=60):
    """Pages with a header line, some body lines and a page number, and their blocks."""
    out = []
    for k in range(n):
        body = bodies[k % len(bodies)]
        def draw(c, k=k, body=body):
            if header:
                put(c, 60, 740, header.replace("#", str(50 + k)))
            lines(c, 60, 740 - gap, *body)
            if foot:
                put(c, 300, foot, str(4 + k))
        bottom = 740 - gap - 12 * (len(body) - 1)
        blocks = [("text", (58, bottom - 3, 400, 740 - gap + 10))]
        blocks += [("text", (58, 737, 400, 750))] if header else []
        blocks += [("text", (298, foot - 3, 320, foot + 10))] if foot else []
        out.append((draw, blocks))
    return out


def test_header_with_the_page_number_close_to_the_text(tmp_path):
    """'truncated SVD 4.2. Truncated SVD 51 is' : section names change too often to be seen on three pages."""
    heads = ["4.1. The SVD #", "4.2. Truncated SVD #", "Chapter 4. Methods #", "4.3. Selective SVD #"]
    pages = []
    for k, h in enumerate(heads):
        pages += sheets(1, ["This page holds a sentence that runs", "on to the next page and then it"], header=h.replace("#", str(50 + k)), gap=13)
    b = book(tmp_path / "a.pdf", *pages)
    assert len(b.items) == 1 and "SVD" not in b.items[0].text()
    assert "4.2. Truncated SVD 51" in " ".join(n.text() for n in b.notes)


def test_page_number_right_under_the_text(tmp_path):
    body = ["The strain energy", "density of the material is the"]
    b = book(tmp_path / "a.pdf", *sheets(4, body, foot=60, gap=655))
    assert [said(i) for i in b.items] == [" ".join(body * 4)]


def test_numbers_that_do_not_count_the_pages_stay(tmp_path):
    pages = []
    for number in ("12", "7", "31"):
        pages.append((lambda c, number=number: (lines(c, 60, 700, "A line of text."), put(c, 300, 60, number)),
                      [("text", (58, 697, 300, 710)), ("text", (298, 57, 320, 70)), ("text", (298, 57, 320, 70))][:2]))
    b = book(tmp_path / "a.pdf", *pages)
    assert "31" in " ".join(n.text() for n in b.notes + b.items)


def test_sentence_joins_over_the_rule_under_a_running_header(tmp_path):
    def one(c):
        lines(c, 60, 700, "The stress is discussed in the next")
    def two(c):
        c.rect(60, 742, 480, 0.6, fill=1)
        c.rect(300, 742, 1, 6, fill=1)
        lines(c, 60, 700, "section, where it is large.")
    b = book(tmp_path / "a.pdf", (one, [("text", (58, 697, 300, 710))]), (two, [("text", (58, 697, 300, 710))]))
    assert [said(i) for i in b.items if isinstance(i, Para)] == ["The stress is discussed in the next section, where it is large."]


def test_reference_with_hanging_lines_stays_whole(tmp_path):
    def draw(c):
        lines(c, 60, 700, "Smith, J., 2014. Fibres in tissue. J. Biomech.")
        lines(c, 72, 688, "47, 870-877.")
        lines(c, 60, 676, "Wood, K., 2015. Other matters of the same kind.")
        lines(c, 72, 664, "J. Tests 3, 4-5.")
    b = book(tmp_path / "a.pdf", (draw, [("list_item", (58, 661, 400, 710))]))
    assert [said(i) for i in b.items] == ["Smith, J., 2014. Fibres in tissue. J. Biomech. 47, 870-877.",
                                          "Wood, K., 2015. Other matters of the same kind. J. Tests 3, 4-5."]


def test_two_references_are_not_merged_at_a_page_break(tmp_path):
    def one(c): lines(c, 60, 700, "Smith, J., 2014. Fibres. doi: 10.1000/abc")
    def two(c): lines(c, 60, 700, "Wood, K., 2015. Other matters.")
    b = book(tmp_path / "a.pdf", (one, [("text", (58, 697, 400, 710))]), (two, [("text", (58, 697, 400, 710))]))
    assert len(b.items) == 2


def test_licence_line_does_not_cut_a_sentence(tmp_path):
    def draw(c):
        lines(c, 60, 700, "This is essential for the")
        put(c, 60, 660, "© 2021 Some Publisher. All rights reserved.")
        lines(c, 320, 700, "constraints of the model.")
    b = book(tmp_path / "a.pdf", (draw, [("text", (58, 697, 250, 710)), ("text", (58, 657, 310, 670)), ("text", (318, 697, 500, 710))]))
    assert said(b.items[0]) == "This is essential for the constraints of the model." and "©" in said(b.items[1])


def test_smaller_text_is_not_joined(tmp_path):
    def draw(c):
        put(c, 60, 700, ("INSA Rouen, Rouen, France", BODY, 7, 0))
        lines(c, 60, 670, "discussed. These are the")
    b = book(tmp_path / "a.pdf", (draw, [("text", (58, 697, 250, 710)), ("text", (58, 667, 250, 680))]))
    assert len(b.items) == 2


def test_hyphens_that_belong_to_the_word(tmp_path):
    def draw(c):
        lines(c, 60, 700, "The stress is high. See www.R-", "project.org for the plane-", "stress case.")
    b = book(tmp_path / "a.pdf", (draw, [("text", (58, 673, 400, 710))]))
    assert said(b.items[0]) == "The stress is high. See www.R-project.org for the plane-stress case."


def test_steps_and_algorithms_are_not_headings(tmp_path):
    def draw(c):
        for k, t in enumerate(("Step 3: Staggering", "Algorithm 2 Solve it", "3. Results")):
            put(c, 60, 700 - 40 * k, t)
    b = book(tmp_path / "a.pdf", (draw, [("section_header", (58, 697 - 40 * k, 250, 710 - 40 * k)) for k in range(3)]))
    assert [i.kind for i in b.items] == ["p", "p", "h"]


def test_title_from_the_properties_is_repaired(tmp_path):
    def draw(c): lines(c, 60, 700, "Some text.")
    b = book(tmp_path / "a.pdf", (draw, [("text", (58, 697, 250, 710))]))
    from wholepaper.book import _title
    assert _title({"Title": "Knee cartilage at 7â€¯Tesla"}, b.items) == "Knee cartilage at 7\u202fTesla"
    assert _title({"Title": "Adjoint methods for problems | SIAM Journal on Tests | Vol. 3"}, b.items) == "Adjoint methods for problems"


NAMES = "Introduction", "Methods", "Results", "Discussion"


def test_numbered_headings_that_keep_pace_with_the_pages_stay(tmp_path):
    pages = [(lambda c, k=k: lines(c, 60, 740, f"{k + 1} {NAMES[k]}"), [("section_header", (58, 737, 250, 750))]) for k in range(4)]
    b = book(tmp_path / "a.pdf", *pages)
    assert [said(i) for i in b.items] == [f"{k + 1} {NAMES[k]}" for k in range(4)] and not b.notes


@pytest.mark.parametrize("gap", [0, 5, 12])
def test_figure_under_a_header_rule_does_not_swallow_the_other_column(tmp_path, gap):
    def draw(c):
        c.rect(50, 735, 510, 0.8, fill=1)
        c.rect(60, 600, 200, 135 - gap)                    # touches the rule, or stays just below it
        lines(c, 60, 580, "Figure 1. The set-up.")
        lines(c, 60, 500, "The camera has a")
        lines(c, 320, 715, "resolution of twelve bits.")
        lines(c, 320, 600, "More text follows here.")
    b = book(tmp_path / "a.pdf", (draw, [
        ("picture", (59, 599, 261, 737 - gap)), ("caption", (58, 577, 250, 590)), ("text", (58, 497, 250, 510)),
        ("text", (318, 712, 500, 725)), ("text", (318, 597, 500, 610))]))
    figure = next(i for i in b.items if isinstance(i, Pic) and i.name == "picture")
    assert figure.box[2] < 300
    assert "The camera has a resolution of twelve bits." in [said(i) for i in b.items]


def test_figure_with_labels_keeps_its_place_in_the_drawing_order(tmp_path):
    """The left column was cut off below a figure in the right one."""
    def draw(c):
        lines(c, 60, 700, "Left one ends.")
        lines(c, 60, 400, "Left two ends.")
        c.rect(320, 500, 200, 200)
        put(c, 330, 600, "label")
        lines(c, 320, 480, "Figure 1. Right.")
        lines(c, 320, 400, "Right text ends.")
    b = book(tmp_path / "a.pdf", (draw, [
        ("text", (58, 697, 250, 710)), ("text", (58, 397, 250, 410)), ("picture", (319, 499, 521, 701)),
        ("caption", (318, 477, 500, 490)), ("text", (318, 397, 500, 410))]))
    assert [said(i) for i in b.items] == ["Left one ends.", "Left two ends.", "[picture]", "Figure 1. Right.", "Right text ends."]


def test_email_and_small_mark_do_not_cut_a_sentence(tmp_path):
    def draw(c):
        lines(c, 60, 700, "This has sparked an explosion")
        put(c, 60, 640, "someone@example.org (S. One).")
        c.rect(400, 640, 30, 8)
        lines(c, 320, 600, "of interest in the field.")
    b = book(tmp_path / "a.pdf", (draw, [("text", (58, 697, 250, 710)), ("text", (58, 637, 250, 650)), ("text", (318, 597, 500, 610))]))
    assert said(b.items[0]) == "This has sparked an explosion of interest in the field."


def test_logo_and_download_stamp_on_every_page_go_to_the_notes(tmp_path):
    def draw(n):
        def one(c):
            lines(c, 60, 700, "The cells of page %d were seen to" % n, "move apart.")
            lines(c, 60, 400, "More of page %d." % n)
            c.rect(60, 40, 25, 12, fill=1)
            c.rect(60, 500, 100, 50, fill=1)
        return one, [("text", (58, 684, 300, 712)), ("text", (58, 397, 300, 410)), ("picture", (59, 39, 86, 53)), ("picture", (59, 499, 161, 551))]
    b = book(tmp_path / "a.pdf", *(draw(n) for n in (1, 2, 3)))
    pictures = lambda items: [i.box[1] > 300 for i in items if isinstance(i, Pic)]
    assert pictures(b.items) == [True] * 3               # the figure in the text stays, though it is in one place too
    assert pictures(b.notes) == [False] * 3


def test_short_reference_with_a_line_ending_in_a_full_stop_is_one_reference(tmp_path):
    def draw(c):
        lines(c, 60, 700, "Wang, Z., Huan, X., 2020. Pattern dynamics. Theor.")
        lines(c, 75, 688, "Appl. Mech. Lett. 10 (3), 188.")
    b = book(tmp_path / "a.pdf", (draw, [("text", (58, 684, 400, 712))]))
    assert [said(i) for i in b.items] == ["Wang, Z., Huan, X., 2020. Pattern dynamics. Theor. Appl. Mech. Lett. 10 (3), 188."]


def test_two_references_in_one_block_are_parted_at_the_margin(tmp_path):
    def draw(c):
        lines(c, 60, 700, "Logg, A., 2010. Dolfin. ACM Trans.")
        lines(c, 75, 688, "https://doi.org/10.1145/1731022")
        lines(c, 60, 676, "Luetke, C., 2021. Ligament strain. J. Mech.")
        lines(c, 75, 664, "Behav. 12, 1.")
    b = book(tmp_path / "a.pdf", (draw, [("list_item", (58, 660, 400, 712))]))
    assert len(b.items) == 2 and said(b.items[1]).startswith("Luetke")


def test_small_print_under_a_column_does_not_cut_the_abstract(tmp_path):
    def draw(c):
        lines(c, 60, 700, "The methods of the last years", "are presented and")
        c.setFont(BODY, 7)
        c.drawString(60, 100, "A. One, University of Somewhere, Some Street 1")
        lines(c, 320, 700, "discussed. The end of it", "is then given here.")
    b = book(tmp_path / "a.pdf", (draw, [("text", (58, 684, 280, 712)), ("text", (58, 97, 300, 108)), ("text", (318, 684, 560, 712))]))
    assert said(b.items[0]).startswith("The methods of the last years are presented and discussed. The end")


def test_journal_name_in_larger_type_is_not_the_title(tmp_path):
    def draw(c):
        c.setFont(BODY, 18)
        c.drawString(150, 740, "Comput. Methods Appl. Mech. Engrg.")
        put(c, 150, 715, "journal homepage: www.example.org/locate/cma")
        c.setFont(BODY, 15)
        c.drawString(60, 670, "Mechanical identification of soft tissue")
        lines(c, 60, 600, "The first words of the paper are here.", "They go on for a second line and then", "for a third one that ends.")
    b = book(tmp_path / "a.pdf", (draw, [("section_header", (148, 735, 500, 756)), ("text", (148, 712, 450, 725)),
                                         ("section_header", (58, 666, 400, 684)), ("text", (58, 572, 400, 612))]))
    assert b.title == "Mechanical identification of soft tissue"
    assert said(b.items[0]) == b.title and said(b.details[0]).startswith("Comput.")
