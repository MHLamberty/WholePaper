"""Citations and mentions of figures, tables, equations and sections lead to their places in the book."""
import re
import time
import types
import zipfile

import pytest
from reportlab.pdfgen import canvas

from simple import BODY, put
from test_book import book, lines
from wholepaper import jumps
from wholepaper.epub import write_epub
from wholepaper.jumps import find_jumps
from wholepaper.verify import verify

REFS = ["References", "[1] Mow, V.C., 1980. Biphasic creep. J. Biomech.", "[2] Fung, Y.C., 1993. Biomechanics. Springer.",
        "[3] Setton, L.A., 1999. Altered mechanics. 7, 2.", "[4] Mow, V.C., 1984. Fluid transport. J. Biomech."]


def paper(tmp_path, *body, refs=REFS, extra=None, blocks=(), kind="standard"):
    """A page with these lines, each a paragraph, and the references on a second page. Returns the links as {text: start of its target}."""
    def first(c):
        for k, t in enumerate(body):
            put(c, 60, 700 - 24 * k, t)
        if extra:
            extra(c)

    def second(c):
        for k, t in enumerate(refs):
            put(c, 60, 700 - 24 * k, t)
    rows = lambda n: [("section_header" if n == len(body) and body[k].endswith("Methods") else "text", (58, 696 - 24 * k, 560, 710 - 24 * k)) for k in range(n)]
    b = book(tmp_path / "a.pdf", (first, rows(len(body)) + list(blocks)),
             (second, [("section_header", (58, 696, 560, 710))] + [("list_item", box) for _, box in rows(len(refs))[1:]]))
    ledger = write_epub(b, tmp_path / "a.pdf", tmp_path / "a.epub", kind)
    assert verify(tmp_path / "a.epub", b, ledger, tmp_path / "a.pdf").problems == []
    with zipfile.ZipFile(tmp_path / "a.epub") as z:
        files = {n[6:]: z.read(n).decode() for n in z.namelist() if re.search(r"part\d+\.xhtml", n)}
    out = {}
    for text in files.values():
        for file, place, words in re.findall(r'<a href="(part\d+\.xhtml)#(\w+)">(.*?)</a>', text):
            m = re.search(rf'id="{place}"[^>]*>(.*?)</', files[file], re.S)
            out[re.sub("<.*?>", "", words)] = re.sub("<[^>]*>", "", m[1])[:14] if "<img" not in m[1] else re.search(r'alt="(\w+)', m[1])[1]
    return out


def test_numbered_citations(tmp_path):
    found = paper(tmp_path, "Cartilage creeps [1, 3] as shown before [2].", "It also swells [1-4], but [7] is unknown.")
    assert found == {"[1": "[1] Mow, V.C.,", "3]": "[3] Setton, L.", "[2]": "[2] Fung, Y.C.", "4]": "[4] Mow, V.C.,"}


def test_an_interval_is_no_citation(tmp_path):
    assert paper(tmp_path, "The angle lies in [0, 1] and the load in [0.5, 2].") == {}


def test_names_and_years(tmp_path):
    refs = ["References", "Mow, V.C., Kuei, S.C., 1980. Biphasic creep. J. Biomech.", "Fung, Y.C., 1993. Biomechanics. Springer.",
            "Ch\u00e9rel, L.A., Roe, B., 1999a. Altered mechanics. 7, 2.", "Ch\u00e9rel, L.A., Roe, B., 1999b. Healing. 8, 2."]
    found = paper(tmp_path, "It creeps (Mow et al., 1980; Fung, 1993) and Fung (1993) agrees.", "Fung\u2019s (1993) view holds.",
                  "Ch\u00e9rel and Roe (1999a, b) differ, as do Smith et al. (1999).", refs=refs)
    assert found["Mow et al., 1980"].startswith("Mow") and found["Fung, 1993"].startswith("Fung") and found["Fung (1993"].startswith("Fung") and found["Fung\u2019s (1993"].startswith("Fung")
    assert found["Ch\u00e9rel and Roe (1999a"].startswith("Ch\u00e9rel") and not any("Smith" in k for k in found)


def test_two_works_of_one_year_are_not_guessed(tmp_path):
    refs = ["References", "Mow, V.C., 1980. Biphasic creep. J. Biomech.", "Mow, V.C., 1980. Another paper. J. Biomech.", "Fung, Y.C., 1993. Biomechanics."]
    assert not any("1980" in k for k in paper(tmp_path, "It creeps (Mow, 1980), see Fung (1993).", refs=refs))


def test_figures_tables_and_sections(tmp_path):
    def extra(c):
        c.setFillColorRGB(0.8, 0.1, 0.1)
        c.rect(60, 420, 200, 100, fill=1)
        c.setFillColorRGB(0, 0, 0)
        put(c, 60, 405, "Fig. 1. The setup with two plates.")
        put(c, 60, 380, "Table 2. Loads.")
        c.rect(60, 320, 200, 50, fill=1)
    found = paper(tmp_path, "2 Methods", "The setup (Fig. 1a) and the loads in Table 2 are described in Section 2.",
                  "Figures 1 and 9 show it, unlike Fig. 1 of Smith et al. (2001).", extra=extra,
                  blocks=[("picture", (59, 419, 261, 521)), ("caption", (58, 401, 300, 415)), ("caption", (58, 377, 300, 390)), ("picture", (59, 319, 261, 371))])
    assert found["Fig. 1a"] == "Figure" and found["Figures 1"] == "Figure" and found["Table 2"] == "Table 2. Loads"
    assert found["Section 2"] == "2 Methods" and "9" not in found and "Fig. 1" not in found


def test_equation_by_its_number(tmp_path):
    def extra(c):
        put(c, 200, 600, "a = b + c")
        put(c, 500, 600, "(3)")
    found = paper(tmp_path, "The sum follows from Eq. (3) at once.", extra=extra, blocks=[("formula", (190, 595, 520, 612))])
    assert found == {"Eq. (3)": "Equation"}


def linked(tmp_path, monkeypatch, words, refs, left=60, top=664, before="It creeps under load", rise=4):
    """A page whose raised or plain `words` carry a link of the PDF itself to a place on the second page."""
    def extra(c):
        x = put(c, 60, 640, before)
        e = put(c, x, 640, (words, BODY, 6.5 if rise else 10, rise))
        c.linkAbsolute("", "second", (x, 638, e, 652))
        put(c, e, 640, " as 10", ("3", BODY, 6.5, 4), " cells do.")
    real, shown = canvas.Canvas.showPage, []

    def show(self):
        shown.append(1)
        if len(shown) == 2:
            self.bookmarkPage("second", fit="XYZ", left=left, top=top)
        real(self)
    monkeypatch.setattr(canvas.Canvas, "showPage", show)
    return paper(tmp_path, "Intro text.", refs=refs, extra=extra, blocks=[("text", (58, 636, 400, 652))])


PLAIN = ["References", "1. Mow, V.C., 1980. Biphasic creep. J. Biomech.", "2. Fung, Y.C., 1993. Biomechanics. Springer."]


def test_link_stored_in_the_pdf_is_used(tmp_path, monkeypatch):
    """Raised numbers cannot be told from exponents, but the PDF itself says where they lead."""
    assert linked(tmp_path, monkeypatch, "2", PLAIN) == {"2": "2. Fung, Y.C.,"}


def test_stored_link_that_lands_next_to_its_target(tmp_path, monkeypatch):
    """Many PDFs name a height that is a line or a column off, so the number decides."""
    assert linked(tmp_path, monkeypatch, "2", PLAIN, top=688) == {"2": "2. Fung, Y.C.,"}


def test_stored_link_whose_target_does_not_fit_is_left_out(tmp_path, monkeypatch):
    assert linked(tmp_path, monkeypatch, "7", PLAIN) == {}


@pytest.mark.parametrize("words", [";", "),", "swiftly"])
def test_stored_link_on_other_words_is_left_out(tmp_path, monkeypatch, words):
    assert linked(tmp_path, monkeypatch, words, PLAIN, rise=0) == {}


def test_stored_link_to_a_heading_by_its_words(tmp_path, monkeypatch):
    assert linked(tmp_path, monkeypatch, "References", PLAIN, rise=0, top=712) == {"References": "References"}


def test_old_accents_and_double_names(tmp_path):
    """Some fonts store an accent as a letter of its own."""
    refs = ["References", "Gr\u00e9diac, M., 1989. Virtual fields. C. R. Acad.", "Mow N\u00fa\u00f1ez, C.N., Roe, B., 2021. Strain. J. Biomech."]
    found = paper(tmp_path, "The method (Gre\u00b4diac, 1989) was used by Mow N\u00fa\u00f1ez et al. (2021).", refs=refs)
    assert found["Gre\u00b4diac, 1989"].startswith("Gr\u00e9diac") and found["Mow N\u00fa\u00f1ez et al. (2021"].startswith("Mow")


def test_x4_has_the_links_but_no_web_addresses(tmp_path):
    found = paper(tmp_path, "Cartilage creeps [1] and swells [3].", kind="x4")
    assert found["[1]"].startswith("[1]") and found["[3]"].startswith("[3]")


def test_entries_do_not_link_to_themselves(tmp_path):
    b = book(tmp_path / "a.pdf", (lambda c: lines(c, 60, 700, *REFS, lead=24), [("section_header", (58, 696, 560, 710))] +
                                  [("list_item", (58, 696 - 24 * k, 560, 710 - 24 * k)) for k in range(1, 5)]))
    assert find_jumps(b) == {}


@pytest.mark.parametrize("text", ["Nothing is cited here at all.", "\u03b8 [", "Fig.", "[1", "et al. (1999)"])
def test_odd_text_does_no_harm(tmp_path, text):
    paper(tmp_path, text.replace("\u03b8", "x"), refs=["References", "none"])


def test_paragraph_that_starts_with_a_drawn_mark(tmp_path):
    def extra(c):
        c.rect(62, 641, 5, 5, fill=1)                    # a drawn bullet: a word without letters
        put(c, 74, 640, "It creeps under load [1].")
    found = paper(tmp_path, "Intro text.", extra=extra, blocks=[("text", (58, 636, 400, 652))])
    assert found == {"[1]": "[1] Mow, V.C.,"}


def test_one_name_or_several_tell_works_of_one_year_apart(tmp_path):
    refs = ["References", "Holz, G.A., 2000. Nonlinear solids. Wiley.", "Holz, G.A., Gasser, T.C., Ogden, R.W., 2000. A new framework. J. Elast.",
            "Holz, G.A., Weiss, J.A., 2000. Ligaments. J. Biomech."]
    found = paper(tmp_path, "It is stiff (Holz, 2000).", "So say Holz et al. (2000).", "And Holz and Weiss (2000).", refs=refs)
    assert found == {"Holz, 2000": "Holz, G.A., 20", "Holz et al. (2000": "Holz, G.A., Ga", "Holz and Weiss (2000": "Holz, G.A., We"}


@pytest.mark.parametrize("number", ["(2.3)", "\u00f02:3\u00de"])
def test_equation_number_in_an_old_font(tmp_path, number):
    """Some fonts store the brackets and the point of an equation number as other signs."""
    def extra(c):
        put(c, 200, 600, "a = b + c")
        put(c, 495, 600, number)
    assert paper(tmp_path, "It follows from Eq. (2.3) at once.", extra=extra, blocks=[("formula", (190, 595, 520, 612))]) == {"Eq. (2.3)": "Equation"}


def test_two_numbers_in_one_picture_of_equations(tmp_path):
    def extra(c):
        for y, n in ((600, 3), (580, 4)):
            put(c, 200, y, "a = b(1) + c")
            put(c, 500, y, f"({n})")
    found = paper(tmp_path, "Use Eq. (3) and then Eq. (4), not Eq. (1).", extra=extra, blocks=[("formula", (190, 575, 520, 612))])
    assert found == {"Eq. (3)": "Equation", "Eq. (4)": "Equation"}


def test_caption_inside_the_picture(tmp_path):
    def extra(c):
        c.rect(60, 420, 200, 100, fill=1)
        put(c, 60, 405, "Fig. 2 Setup of the test")
    found = paper(tmp_path, "The setup is shown in Fig. 2.", extra=extra, blocks=[("picture", (59, 400, 261, 521))])
    assert found == {"Fig. 2": "Figure"}


def test_label_alone_above_its_table(tmp_path):
    def extra(c):
        put(c, 60, 405, "Table 6")
        c.rect(60, 300, 200, 95, fill=1)
    found = paper(tmp_path, "The loads are in Table 6.", extra=extra, blocks=[("text", (58, 401, 261, 416)), ("picture", (59, 299, 261, 396))])
    assert found == {"Table 6": "Table 6"}


def test_figures_of_the_supplement(tmp_path):
    found = paper(tmp_path, "It adapts (Figs S1A and S2B), see also (S1B Fig) and S1 Table.", "S1 Fig. A) Sensitivity of flies.", "S2 Fig. A) Controls.",
                  "S1 Table. Genotypes.")
    assert found["Figs S1A"].startswith("S1 Fig") and found["S2B"].startswith("S2 Fig") and found["S1B Fig"].startswith("S1 Fig")
    assert found["S1 Table"].startswith("S1 Table")


def test_heading_in_spaced_letters(tmp_path):
    assert paper(tmp_path, "Cartilage creeps [1].", refs=["r e f e r e n c e s"] + REFS[1:]) == {"[1]": "[1] Mow, V.C.,"}


def test_a_date_is_no_citation(tmp_path):
    refs = ["References", "May, V.C., 2024. Creep. J. Biomech.", "June, Y.C., 2024. Solids. Springer."]
    assert paper(tmp_path, "Received 21 May 2024; accepted 26 June 2024.", refs=refs) == {}


def test_raised_mark_leads_to_the_footnote_and_not_to_equation_1(tmp_path, monkeypatch):
    refs = ["References", "Mow, V.C., 1980. Biphasic creep. J. Biomech.", "Eq. follows", "1 These loads were small."]
    shown = canvas.Canvas.drawString

    def number(self, x, y, text, *a, **k):                # the third line becomes an equation with the number 1
        return shown(self, x, y, "a = b + c (1)" if text == "Eq. follows" else text, *a, **k)
    monkeypatch.setattr(canvas.Canvas, "drawString", number)
    assert linked(tmp_path, monkeypatch, "1", refs, top=638) == {"1": "1 These loads "}


def test_section_of_another_work(tmp_path):
    assert paper(tmp_path, "2 Methods", "This is available [1, Sec. 1.5, 2] and elsewhere.") == {}


@pytest.mark.parametrize("text", ["A" + "a" * 4000, "Aa, " * 1500, "Fig. " + "1, " * 2000, "[1 " * 1500 + "Fig. 1", "Aa Bb " * 1000 + "(1999", "[" + "1," * 2000,
                                  "Fig. 1." + "1." * 2000, "S1 " * 2000, "Mow (1980" + ", 1980" * 1000 + ")", "Aa et al. " * 800], ids=lambda t: t[:12])
def test_patterns_stay_quick_on_strange_text(text):
    """A hostile file must not be able to keep the program busy."""
    start = time.perf_counter()
    for p in (jumps.CITED, jumps.MENTION, jumps.BRACKETS, jumps.SUPPLEMENT, jumps.EQUATION, jumps.LIST_HEADING, jumps.LABEL):
        sum(1 for _ in p.finditer(text))
    list(jumps._mentions(types.SimpleNamespace(texts=[jumps._Text(text)], entries=[], numbered=True, items=[types.SimpleNamespace(kind="p")],
                                               one=lambda *a: None, works=lambda *a: [], names={}), 0))
    assert time.perf_counter() - start < 1.5
