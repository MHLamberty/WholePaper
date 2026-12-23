"""The finished EPUB is reopened and compared with the PDF. Every planted fault must be found."""
import io
import re
import zipfile

import pytest
from PIL import Image

from simple import BODY, ITALIC, put
from test_book import book, lines
from wholepaper.epub import write_epub
from wholepaper.verify import verify


def draw(c):
    put(c, 60, 740, ("A Study of Tissue & Load", BODY, 16, 0))
    put(c, 60, 700, "1 Methods")
    x = put(c, 60, 680, "Up to 10", ("5", BODY, 6.5, 4), " cells < 3 mm, ", ("very", ITALIC, 10, 0), " thin defor-")
    lines(c, 60, 668, "mation of the mean x was seen.")
    bar = 60 + c.stringWidth("mation of the mean ", BODY, 10)
    c.line(bar, 676, bar + 6, 676)                   # a bar over a letter: that word becomes a picture
    c.setFillColorRGB(0.8, 0.1, 0.1)
    c.rect(60, 540, 200, 100, fill=1)
    c.setFillColorRGB(0, 0, 0)
    lines(c, 60, 525, "Figure 1. A red box.")
    put(c, 60, 500, ("The angle \u03b8 is large.", "Greek", 10, 0))
    put(c, 60, 480, "2 Results")
    lines(c, 60, 460, "Nothing was lost.")
    put(c, 60, 30, "Received 3 May")
    assert x < 500


BLOCKS = [("section_header", (58, 735, 300, 756)), ("section_header", (58, 697, 200, 710)), ("text", (58, 664, 330, 692)),
          ("picture", (59, 539, 261, 641)), ("caption", (58, 521, 200, 535)), ("text", (58, 497, 200, 510)),
          ("section_header", (58, 477, 200, 490)), ("text", (58, 457, 200, 470)), ("page_footer", (58, 27, 200, 40))]


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    folder = tmp_path_factory.mktemp("epub")
    b = book(folder / "a.pdf", (draw, BLOCKS))
    return b, {kind: write_epub(b, folder / "a.pdf", folder / f"{kind}.epub", kind) for kind in ("standard", "x4")}, folder


def read(path):
    with zipfile.ZipFile(path) as z:
        return {n: z.read(n) for n in z.namelist()}


def text_of(path):
    return " ".join(re.sub(r"\s+", " ", v.decode("utf8")) for k, v in read(path).items() if k.endswith("xhtml") and "nav" not in k)


@pytest.mark.parametrize("kind", ["standard", "x4"])
def test_good_book_passes(made, kind):
    b, ledgers, folder = made
    r = verify(folder / f"{kind}.epub", b, ledgers[kind], folder / "a.pdf")
    assert r.problems == []
    assert r.characters == sum(c.visible for c in b.pages[0].chars)


def test_standard_text_and_pictures(made):
    _, _, folder = made
    t = text_of(folder / "standard.epub")
    assert "10<sup>5</sup> cells &lt; 3 mm, <i>very</i> thin deformation of the" in t
    assert "\u03b8" in t and "Tissue &amp; Load" in t and "Publication details" in t
    word = re.search(r'the mean <img[^>]*style="height:([\d.]+)em;vertical-align:-?[\d.]+em"[^>]*/> was seen', t)
    assert word and 0.5 < float(word[1]) < 1.6
    images = {k: Image.open(io.BytesIO(v)) for k, v in read(folder / "standard.epub").items() if k.endswith("png")}
    assert len(images) == 2 and any(i.mode == "RGB" and i.width > 700 for i in images.values())


def test_x4_has_no_pictures_inside_lines_and_small_grey_images(made):
    _, _, folder = made
    t = text_of(folder / "x4.epub")
    assert "Nothing was lost." in t and "\u03b8" not in t and "mean" not in t      # both became picture text
    assert not re.search(r"\w\s*<img", t)
    for k, v in read(folder / "x4.epub").items():
        if k.endswith("png"):
            i = Image.open(io.BytesIO(v))
            assert i.mode == "L" and i.width <= 440 and i.height <= 700
    assert re.search(r"Pictures in this part: \d", t)


def test_x4_keeps_greek_when_the_font_has_it(made, tmp_path):
    b, _, folder = made
    ledger = write_epub(b, folder / "a.pdf", tmp_path / "g.epub", "x4", greek=True)
    assert "\u03b8" in text_of(tmp_path / "g.epub")
    assert verify(tmp_path / "g.epub", b, ledger, folder / "a.pdf").problems == []


def replaced(old, new):
    def change(files):
        for k in files:
            if k.endswith("xhtml") and "nav" not in k and old in files[k]:
                files[k] = files[k].replace(old, new, 1)
                return
        raise AssertionError(f"{old} not found")
    return change


def png(files, which=0):
    return sorted(k for k in files if k.endswith("png"))[which]


def one_pixel(files):
    i = Image.open(io.BytesIO(files[png(files)])).convert("RGB")
    i.putpixel((3, 3), (1, 2, 3))
    buf = io.BytesIO()
    i.save(buf, "PNG")
    files[png(files)] = buf.getvalue()


def swap_images(files):
    a, b = png(files, 0), png(files, 1)
    files[a], files[b] = files[b], files[a]


FAULTS = {
    "missing word": replaced(b"lost", b""),
    "changed letter": replaced(b"Nothing", b"Nothink"),
    "raised letter flattened": replaced(b"<sup>5</sup>", b"5"),
    "italic lost": replaced(b"<i>very</i>", b"very"),
    "words swapped": replaced(b"was seen", b"seen was"),
    "space lost": replaced(b"Nothing was", b"Nothingwas"),
    "space added": replaced(b"Nothing", b"Noth ing"),
    "missing full stop": replaced(b"lost.", b"lost"),
    "extra text": replaced(b"Nothing", b"Nothing much"),
    "minus for hyphen": replaced(b"Received 3", b"Received 3-"),
    "picture tag removed": replaced(b"<img", b"<span"),
    "one pixel changed": one_pixel,
    "pictures swapped": swap_images,
    "picture file missing": lambda f: f.pop(png(f)),
    "stylesheet missing": lambda f: f.pop(next(k for k in f if k.endswith("css"))),
    "chapter dropped from the reading list": lambda f: f.update(
        {k: re.sub(rb"<itemref[^>]*/>", b"", v, count=1) for k, v in f.items() if k.endswith("opf")}),
    "broken markup": replaced(b"</p>", b"</q>"),
}


@pytest.mark.parametrize("name", FAULTS)
def test_planted_fault_is_found(made, tmp_path, name):
    b, ledgers, folder = made
    files = read(folder / "standard.epub")
    FAULTS[name](files)
    with zipfile.ZipFile(tmp_path / "bad.epub", "w") as z:
        for k, v in files.items():
            z.writestr(k, v)
    assert verify(tmp_path / "bad.epub", b, ledgers["standard"], folder / "a.pdf").problems


def test_paragraph_never_written_is_found(made, tmp_path):
    """The book itself is short, so the EPUB matches it. The PDF gives it away."""
    import copy
    b, _, folder = made
    short = copy.deepcopy(b)
    short.items = [i for i in short.items if "Nothing" not in getattr(i, "text", str)()]
    ledger = write_epub(short, folder / "a.pdf", tmp_path / "s.epub", "standard")
    problems = verify(tmp_path / "s.epub", short, ledger, folder / "a.pdf").problems
    assert any("15 characters" in p for p in problems)


def test_neighbouring_bold_words_share_one_tag(tmp_path):
    from simple import BOLD
    b = book(tmp_path / "a.pdf", (lambda c: put(c, 60, 700, ("FIGURE 1 Set-up", BOLD, 10, 0), " and the rest"),
                                  [("text", (58, 697, 300, 710))]))
    ledger = write_epub(b, tmp_path / "a.pdf", tmp_path / "b.epub")
    assert "><b>FIGURE 1 Set-up</b> and the rest</p>" in text_of(tmp_path / "b.epub")
    assert verify(tmp_path / "b.epub", b, ledger, tmp_path / "a.pdf").problems == []


def test_x4_uses_look_alike_signs_its_font_has(tmp_path):
    b = book(tmp_path / "a.pdf", (lambda c: put(c, 60, 700, ("At 4 \u02daC, 5 \u03bcm and \u0394T with Skin\u2122 glue", "Greek", 10, 0)),
                                  [("text", (58, 697, 400, 712))]))
    ledger = write_epub(b, tmp_path / "a.pdf", tmp_path / "x.epub", "x4")
    assert "At 4 \u00b0C, 5 \u00b5m and \u2206T with Skin<sup>TM</sup> glue" in text_of(tmp_path / "x.epub")
    assert verify(tmp_path / "x.epub", b, ledger, tmp_path / "a.pdf").problems == []
    ledger = write_epub(b, tmp_path / "a.pdf", tmp_path / "s.epub")
    assert "4 \u02daC, 5 \u03bcm and \u0394T with Skin\u2122" in text_of(tmp_path / "s.epub")       # exact elsewhere


def test_wide_gap_in_maths_is_not_a_fault(tmp_path):
    def draw(c):
        x = put(c, 60, 700, "where i = 1,")
        put(c, x + 3.5, 700, "N and so on")
    b = book(tmp_path / "a.pdf", (draw, [("text", (58, 697, 400, 712))]))
    ledger = write_epub(b, tmp_path / "a.pdf", tmp_path / "s.epub")
    assert verify(tmp_path / "s.epub", b, ledger, tmp_path / "a.pdf").problems == []


def test_style_the_pdf_does_not_name_is_reported(tmp_path):
    from dataclasses import replace

    from wholepaper.inventory import open_pdf
    from wholepaper.pages import unsure_letters
    b = book(tmp_path / "a.pdf", (lambda c: put(c, 60, 700, "Plain words and more of them ", ("odd words", "VeraIt", 10, 0)),
                                  [("text", (58, 697, 400, 712))]))
    page = b.pages[0]
    page.chars = [replace(c, font="AdvP4818C4", italic=False) if c.italic else c for c in page.chars]
    assert unsure_letters(page.chars) == {"AdvP4818C4": 8}
    b.unsure = {"AdvP4818C4": 8}
    write_epub(b, tmp_path / "a.pdf", tmp_path / "b.epub")
    assert "does not say whether these fonts are bold or italic" in text_of(tmp_path / "b.epub")
    assert "AdvP4818C4 (8 letters)" in text_of(tmp_path / "b.epub")
