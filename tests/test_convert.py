"""Problems the user can act on, safe output names, and page numbers."""
import zipfile

import pytest
from reportlab.lib import pdfencrypt
from reportlab.pdfgen import canvas

from simple import page, put
from wholepaper import convert as c
from wholepaper.convert import CannotConvert, check_pdf, convert


@pytest.fixture
def fake(monkeypatch):
    class Fake:
        def __init__(self, *a): pass
        def detect(self, page): return [("text", 0.9, (58, 697, 450, 710))]
    monkeypatch.setattr("wholepaper.reader.Engine", Fake)


def locked(path, password):
    x = canvas.Canvas(str(path), encrypt=pdfencrypt.StandardEncryption(password, canPrint=0))
    x.drawString(60, 700, "Secret text.")
    x.save()
    return path


@pytest.mark.parametrize("data, code", [(b"", "not_pdf"), (b"hello", "not_pdf"), (b"%PDF-1.7\ngarbage", "not_pdf")])
def test_files_that_are_not_pdfs(tmp_path, data, code):
    (tmp_path / "a.pdf").write_bytes(data)
    with pytest.raises(CannotConvert) as e:
        check_pdf(tmp_path / "a.pdf")
    assert e.value.code == code


def test_missing_file(tmp_path):
    with pytest.raises(CannotConvert) as e:
        check_pdf(tmp_path / "a.pdf")
    assert e.value.code == "missing"


def test_password(tmp_path, fake):
    pdf = locked(tmp_path / "a.pdf", "open sesame")
    for given in (None, "wrong"):
        with pytest.raises(CannotConvert) as e:
            convert(pdf, tmp_path, None, password=given, jobs=1)
        assert e.value.code == "password"
    assert convert(pdf, tmp_path / "out", None, password="open sesame", jobs=1).ok


def test_output_folder_that_cannot_be_used(tmp_path, fake):
    page(tmp_path / "a.pdf", lambda x: put(x, 60, 700, "Some text."))
    (tmp_path / "file").write_text("")
    with pytest.raises(CannotConvert) as e:
        convert(tmp_path / "a.pdf", tmp_path / "file" / "sub", None, jobs=1)
    assert e.value.code == "folder"


def test_same_name_from_two_papers(tmp_path, fake):
    out = tmp_path / "out"
    for k, text in enumerate(("One paper.", "Another paper.")):
        (tmp_path / str(k)).mkdir()
        page(tmp_path / str(k) / "main.pdf", lambda x: put(x, 60, 700, text))
        for _ in range(2):                                   # converting again replaces its own book only
            convert(tmp_path / str(k) / "main.pdf", out, None, jobs=1)
    assert sorted(p.name for p in out.iterdir()) == ["main (2).epub", "main.epub"]


def test_named_by_title(tmp_path, fake):
    page(tmp_path / "a.pdf", lambda x: put(x, 60, 700, "Load: what is it?"))
    r = convert(tmp_path / "a.pdf", tmp_path, None, jobs=1, name_by="title")
    assert r.files["standard"].name == "Load what is it.epub"


def test_full_disk(tmp_path, fake, monkeypatch):
    page(tmp_path / "a.pdf", lambda x: put(x, 60, 700, "Some text."))
    def full(*a): raise OSError(28, "No space left on device")
    monkeypatch.setattr(c, "write_epub", full)
    with pytest.raises(CannotConvert) as e:
        convert(tmp_path / "a.pdf", tmp_path / "out", None, jobs=1)
    assert e.value.code == "space" and list((tmp_path / "out").iterdir()) == []


@pytest.mark.parametrize("kind", ["standard", "x4"])
def test_every_pdf_page_can_be_found_in_the_book(tmp_path, fake, kind):
    x = canvas.Canvas(str(tmp_path / "a.pdf"))
    for text in ("First page stops in the", "middle of a sentence.", "Third page."):
        put(x, 60, 700, text)
        x.showPage()
    x.save()
    r = convert(tmp_path / "a.pdf", tmp_path, None, (kind,), jobs=1)
    assert r.ok
    with zipfile.ZipFile(r.files[kind]) as z:
        nav, text = z.read("OEBPS/nav.xhtml").decode(), z.read("OEBPS/part001.xhtml").decode()
    for n in (1, 2, 3):
        assert f'#page{n}">{n}</a>' in nav and text.count(f'id="page{n}"') == 1


def pages(path, count):
    x = canvas.Canvas(str(path))
    for n in range(count):
        x.drawString(60, 700, f"Text of page {n + 1}.")
        x.rect(100, 300, 200, 100)
        x.showPage()
    x.save()
    return path


def contents(path):
    import re
    with zipfile.ZipFile(path) as z:
        return {n: re.sub(rb"modified\">[^<]+", b"", z.read(n)) for n in z.namelist()}


def test_two_kinds_at_once_give_the_same_books(tmp_path, fake, monkeypatch):
    pdf = pages(tmp_path / "a.pdf", 4)
    monkeypatch.setattr(c, "free_memory", lambda: None)
    monkeypatch.setattr(c.os, "cpu_count", lambda: 8)
    seen = []
    both = c.convert(pdf, tmp_path / "both", "", ("standard", "x4"), jobs=1, progress=lambda stage, *a: seen.append((stage, *a[:2])))
    assert ("checking", 2, 2) in seen and both.ok
    monkeypatch.setattr(c, "AT_ONCE_FROM", 99)
    single = c.convert(pdf, tmp_path / "single", "", ("standard", "x4"), jobs=1)
    for kind in ("standard", "x4"):
        assert contents(both.files[kind]) == contents(single.files[kind])
        assert both.results[kind] == single.results[kind]
    assert len(list((tmp_path / "both").iterdir())) == 2


def test_the_pdf_is_read_again_once_for_both_kinds(tmp_path, fake, monkeypatch):
    from wholepaper import verify
    read, again = [], verify.read_characters
    monkeypatch.setattr(verify, "read_characters", lambda doc, index: read.append(index) or again(doc, index))
    done = c.convert(pages(tmp_path / "a.pdf", 3), tmp_path / "out", "", ("standard", "x4"), jobs=1)
    assert done.ok and read == [0, 1, 2]


@pytest.mark.parametrize("cores", [1, 8])
def test_a_wrong_letter_is_found_in_both_kinds(tmp_path, fake, monkeypatch, cores):
    """The second reading must come from the PDF, never from the first one."""
    from dataclasses import replace
    first = c.read_pdf

    def misread(*a):
        data, meta = first(*a)
        token = data[2].texts[0].tokens[0]
        run = token.runs[0]
        data[2].texts[0].tokens[0] = replace(token, runs=[replace(run, text="X" + run.text[1:]), *token.runs[1:]])
        data[2].chars[0] = replace(data[2].chars[0], text="X")
        return data, meta
    monkeypatch.setattr(c, "read_pdf", misread)
    monkeypatch.setattr(c, "free_memory", lambda: None)
    monkeypatch.setattr(c.os, "cpu_count", lambda: cores)
    done = c.convert(pages(tmp_path / "a.pdf", 5), tmp_path / "out", "", ("standard", "x4"), jobs=1)
    assert not done.files
    assert all(any("differs from the PDF" in p for p in r.problems) for r in done.results.values()) and len(done.results) == 2


def test_one_kind_is_also_checked_by_several_helpers(tmp_path, fake, monkeypatch):
    pdf, pools, real = pages(tmp_path / "a.pdf", 5), [], c.ProcessPoolExecutor
    monkeypatch.setattr(c, "ProcessPoolExecutor", lambda n, *a: pools.append(n) or real(n, *a))
    monkeypatch.setattr(c, "free_memory", lambda: None)
    monkeypatch.setattr(c.os, "cpu_count", lambda: 12)
    done = c.convert(pdf, tmp_path / "out", "", ("standard",), jobs=1)
    assert done.ok and pools == [4]


def test_a_helper_that_dies_does_not_stop_the_paper(tmp_path, fake, monkeypatch):
    class Dead:
        def __init__(self, *a): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def submit(self, *a): raise c.BrokenProcessPool("gone")
    monkeypatch.setattr(c, "free_memory", lambda: None)
    monkeypatch.setattr(c.os, "cpu_count", lambda: 8)
    monkeypatch.setattr(c, "ProcessPoolExecutor", Dead)
    done = c.convert(pages(tmp_path / "a.pdf", 4), tmp_path / "out", "", ("standard", "x4"), jobs=1)
    assert done.ok and len(done.files) == 2


def test_a_full_disk_leaves_nothing_behind(tmp_path, fake, monkeypatch):
    def full(*a):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(c.os, "replace", full)
    with pytest.raises(c.CannotConvert, match="disk is full"):
        c.convert(pages(tmp_path / "a.pdf", 1), tmp_path / "out", "", ("standard", "x4"), jobs=1)
    assert not list((tmp_path / "out").iterdir())
