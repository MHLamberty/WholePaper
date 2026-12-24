"""PDFs that are odd, damaged or made to do harm. Each case once broke the program or its book."""
import os
import re
import zipfile
from concurrent.futures.process import BrokenProcessPool

import pytest
from reportlab.lib.colors import Color
from reportlab.pdfgen import canvas

from simple import BODY, page, put
from test_book import book, lines
from test_silent_loss import WIDE, made, pictures
from wholepaper import cli, reader
from wholepaper.book import Pic
from wholepaper.convert import CannotConvert, check_pdf, convert
from wholepaper.epub import write_epub
from wholepaper.pictures import x4_recipes
from wholepaper.verify import verify


def raw_pdf(path, *objects, info=""):
    """A PDF from its objects; the first must be the catalog."""
    out, at = b"%PDF-1.7\n", []
    for k, o in enumerate(objects, 1):
        at.append(len(out))
        out += f"{k} 0 obj\n".encode() + (o if isinstance(o, bytes) else o.encode("latin1")) + b"\nendobj\n"
    start = len(out)
    out += f"xref\n0 {len(at) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{a:010} 00000 n \n".encode() for a in at)
    path.write_bytes(out + f"trailer <</Size {len(at) + 1}/Root 1 0 R{info}>>\nstartxref\n{start}\n%%EOF".encode("latin1"))


def stream(data, more=""):
    return f"<<{more}/Length {len(data)}>>\nstream\n{data}\nendstream"


@pytest.fixture
def model(tmp_path, monkeypatch):
    class Fake:
        def __init__(self, *a): pass
        def detect(self, page): return [("text", 0.9, (58, 640, 560, 712))]
    monkeypatch.setattr("wholepaper.reader.Engine", Fake)
    folder = tmp_path / "model"
    folder.mkdir()
    (folder / "model.onnx").write_bytes(b"")
    monkeypatch.setenv("WHOLEPAPER_MODEL", str(folder))


# Text that is not what it seems

def test_font_without_a_code_table_is_not_guessed(tmp_path):
    glyph = stream("600 0 0 0 500 700 d1 50 0 400 90 re 50 300 400 90 re f")
    raw_pdf(tmp_path / "a.pdf", "<</Type/Catalog/Pages 2 0 R>>", "<</Type/Pages/Kids[3 0 R]/Count 1>>",
            "<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F1 5 0 R/F2 6 0 R>>>>>>",
            stream("BT /F1 10 Tf 60 700 Td (when x ) Tj /F2 10 Tf (2) Tj /F1 10 Tf ( y the test ends) Tj ET"),
            "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
            "<</Type/Font/Subtype/Type3/FontBBox[0 0 600 700]/FontMatrix[.001 0 0 .001 0 0]/FirstChar 50/LastChar 50/Widths[600]"
            "/Encoding<</Type/Encoding/Differences[50/a50]>>/CharProcs<</a50 7 0 R>>/Resources<<>>>>", glyph)
    from wholepaper.inventory import inventory, open_pdf
    from wholepaper.text import words
    out = words(inventory(open_pdf(tmp_path / "a.pdf"), 0).chars)
    assert ["pic" if t.picture else "".join(r.text for r in t.runs) for t in out] == ["when", "x", "pic", "y", "the", "test", "ends"]


def test_bars_on_neighbouring_lines_stay_in_their_words(tmp_path):
    def draw(c):
        for k in range(3):
            x = put(c, 60, 700 - 11 * k, "with a mean ")
            put(c, x, 700 - 11 * k, "x of this group")
            c.setLineWidth(0.5)
            c.line(x, 706.8 - 11 * k, x + 6, 706.8 - 11 * k)
    b, text, problems = made(tmp_path, (draw, [("text", (58, 672, 300, 712))]))
    assert not [i for i in b.items if isinstance(i, Pic)] and len(pictures(b)) == 3
    assert len(re.findall(r"mean <img [^>]*/> of", text)) == 2 or len(re.findall(r"mean <img [^>]*/> of", text)) == 3
    assert problems == []


def test_text_hidden_under_other_text_is_left_out(tmp_path):
    def draw(c):
        put(c, 60, 700, "OLD VERSION HERE")
        c.setFillGray(1)
        c.rect(50, 690, 300, 25, stroke=0, fill=1)
        c.setFillGray(0)
        put(c, 60.5, 700, "The true sentence.")
    b, text, problems = made(tmp_path, (draw, WIDE))
    assert "The true sentence." in text and "OLD" not in text and pictures(b) == [] and problems == []


def test_words_painted_over_within_a_sentence_are_left_out(tmp_path):
    line = "The patient got the OLD VALUE dose on Sunday."
    from reportlab.pdfbase.pdfmetrics import stringWidth
    x = 60 + stringWidth("The patient got the ", BODY, 10)

    def draw(c):
        put(c, 60, 700, line)
        c.setFillGray(1)
        c.rect(x - 1, 695, stringWidth("OLD VALUE", BODY, 10) + 1, 16, stroke=0, fill=1)
        c.setFillGray(0)
        put(c, x + 8, 700, "NEW")
    b, text, problems = made(tmp_path, (draw, WIDE))
    assert "got the NEW dose on Sunday." in text and pictures(b) == [] and problems == []


def test_text_drawn_twice_is_not_lost(tmp_path):
    def draw(c):
        for _ in range(2):
            put(c, 60, 700, "Printed twice for bold.")
    b, text, problems = made(tmp_path, (draw, WIDE))
    assert ("Printed twice for bold." in text or pictures(b)) and problems == []


def test_columns_of_upright_letters_stay_a_picture(tmp_path):
    def draw(c):
        for k, word in enumerate(("measure", "samples", "thicker")):
            for j, ch in enumerate(word):
                put(c, 200 - 16 * k, 700 - 11 * j, ch)
    b, _, problems = made(tmp_path, (draw, [("text", (160, 625, 215, 712))]))
    assert [getattr(i, "name", i) for i in b.items] == ["sideways"] and problems == []


def test_hyphens_that_belong_to_a_word_stay(tmp_path):
    text = ["It is a well known fact that each t-", "test and p-", "value of this well-", "known co-", "operative cart-", "ilage \u03b1-", "helix is fine"]
    _, html, _ = made(tmp_path, (lambda c: [put(c, 60, 700 - 12 * k, (t, "Greek", 10, 0)) for k, t in enumerate(text)], [("text", (58, 620, 400, 712))]))
    html = html.split('class="wp-note')[0]
    for word in ("t-test", "p-value", "well-known", "cartilage", "\u03b1-helix"):
        assert word in html


# What the book does not show is said in its notes

def test_comments_and_shading_are_reported(tmp_path):
    def draw(c):
        c.setFillColor(Color(1, 1, 0.6))
        c.rect(50, 690, 400, 30, stroke=0, fill=1)
        c.setFillGray(0)
        put(c, 60, 700, "A sentence on a yellow ground.")
        c.textAnnotation("please <redo> this", (500, 600, 520, 620), 1)
    _, text, problems = made(tmp_path, (draw, [("text", (59, 697, 250, 710))]))
    assert "Comment on page 1: please &lt;redo&gt; this" in text and "Shading" in text and problems == []


# Metadata and page sizes

def test_control_characters_in_the_title_do_no_harm(tmp_path):
    b = book(tmp_path / "a.pdf", (lambda c: put(c, 60, 700, "Some words."), WIDE), title="Bad \x01\x08 title \uffff & <b>", authors="Au\x0bthor \ud835")
    ledger = write_epub(b, tmp_path / "a.pdf", tmp_path / "a.epub")
    assert verify(tmp_path / "a.epub", b, ledger, tmp_path / "a.pdf").problems == []


def test_broken_title_does_not_stop_the_conversion(tmp_path, model):
    raw_pdf(tmp_path / "a.pdf", "<</Type/Catalog/Pages 2 0 R>>", "<</Type/Pages/Kids[3 0 R]/Count 1>>",
            "<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
            stream("BT /F1 10 Tf 60 700 Td (Some words here.) Tj ET"), "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
            "<</Title<FEFF004CD835004F>>>", info="/Info 6 0 R")
    assert convert(tmp_path / "a.pdf", tmp_path / "out", None, jobs=1).ok


def test_huge_page_is_refused_in_plain_words(tmp_path):
    c = canvas.Canvas(str(tmp_path / "a.pdf"), pagesize=(14400, 14400))
    c.drawString(60, 700, "x")
    c.save()
    with pytest.raises(CannotConvert) as e:
        check_pdf(tmp_path / "a.pdf")
    assert e.value.code == "too_large" and "page 1" in str(e.value).lower()


def test_letter_on_the_edge_of_the_page(tmp_path):
    def draw(c):
        put(c, 60, 700, "Some words.")
        c.rect(-20, 300, 60, 60, fill=1)
        put(c, -6, 500, "Mm")
    _, _, problems = made(tmp_path, (draw, [("text", (58, 697, 200, 710)), ("picture", (0, 490, 20, 512))]))
    assert problems == []


# The command line

def test_one_bad_file_does_not_stop_the_others(tmp_path, model, monkeypatch, capsys):
    for n in "ab":
        page(tmp_path / f"{n}.pdf", lambda c: put(c, 60, 700, "Some words."))
    real = cli.convert

    def fail(pdf, *a, **k):
        if pdf.name == "a.pdf":
            raise RuntimeError("surprise")
        return real(pdf, *a, **k)
    monkeypatch.setattr(cli, "convert", fail)
    assert cli.main([str(tmp_path / "a.pdf"), str(tmp_path / "b.pdf")]) == 1
    assert (tmp_path / "b.epub").exists() and "surprise" in capsys.readouterr().err


@pytest.mark.parametrize("option", [["--pages", "0"], ["--pages", "-1"], ["--jobs", "0"], ["--jobs", "x"]])
def test_numbers_that_make_no_sense(tmp_path, option):
    with pytest.raises(SystemExit):
        cli.main([str(tmp_path / "a.pdf"), *option])


# Memory

def test_fewer_pages_at_once_when_memory_is_short(monkeypatch):
    monkeypatch.setattr(reader.os, "cpu_count", lambda: 32)
    monkeypatch.setattr(reader, "free_memory", lambda: 3e9)
    assert reader.workers(50)[0] == 1
    monkeypatch.setattr(reader, "free_memory", lambda: 64e9)
    assert reader.workers(50)[0] == 5
    monkeypatch.setattr(reader, "free_memory", lambda: None)
    assert reader.workers(50)[0] >= 1


def test_an_ordinary_laptop_reads_several_pages_at_once(monkeypatch):
    monkeypatch.setattr(reader.os, "cpu_count", lambda: 16)
    monkeypatch.setattr(reader, "free_memory", lambda: 5e9)
    assert reader.workers(50)[0] == 4
    assert reader.workers(50, largest=20e6)[0] == 1          # posters need far more


@pytest.mark.parametrize("own, used", [(None, "1"), ("3", "3")])
def test_helpers_do_not_reserve_memory_for_every_processor(own, used):
    import subprocess
    import sys
    env = {k: v for k, v in os.environ.items() if k != "OPENBLAS_NUM_THREADS"} | {"PYTHONPATH": "src"} | ({"OPENBLAS_NUM_THREADS": own} if own else {})
    out = subprocess.run([sys.executable, "-c", "import wholepaper, sys, os; print('numpy' in sys.modules, os.environ['OPENBLAS_NUM_THREADS'])"],
                         env=env, capture_output=True, text=True, timeout=60)
    assert out.stdout.split() == ["False", used], out.stderr


def test_free_memory_is_a_sensible_number():
    assert reader.free_memory() is None or 1e7 < reader.free_memory() < 1e14


def test_reading_goes_on_one_by_one_after_a_helper_dies(tmp_path, monkeypatch):
    c = canvas.Canvas(str(tmp_path / "a.pdf"))
    for k in range(3):
        c.drawString(60, 700, f"Page {k}")
        c.showPage()
    c.save()
    pools = []

    class Pool:
        def __init__(self, jobs, *a): pools.append(jobs); self.first = len(pools) == 1
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def map(self, work, numbers):
            for n in numbers:
                if self.first and n == 1:
                    raise BrokenProcessPool()
                yield n
    monkeypatch.setattr(reader, "ProcessPoolExecutor", Pool)
    monkeypatch.setattr(reader, "free_memory", lambda: None)
    out, _ = reader.read_pdf(tmp_path / "a.pdf", None, jobs=2)
    assert out == [0, 1, 2] and pools == [2, 1]


# Small screens

def test_tall_table_is_also_shown_in_readable_parts(tmp_path):
    box = (50, 50, 560, 740)
    recipes = x4_recipes(0, box, 9)
    assert recipes[0]["box"] == box and len(recipes) > 2
    tops = [(r["box"][3], r["box"][1]) for r in recipes[1:]]
    assert tops[0][0] == box[3] and tops[-1][1] == box[1]
    assert all(low + 9 < high for (_, low), (high, _) in zip(tops, tops[1:]))      # they overlap by more than a line


def test_small_picture_is_shown_once():
    assert len(x4_recipes(0, (50, 500, 250, 640), 10)) == 1
