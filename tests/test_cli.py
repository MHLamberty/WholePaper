"""The command: what it writes, what it says, and what it refuses to do."""
import pytest

from simple import page, put
from wholepaper import cli, convert
from wholepaper.checks import Block


@pytest.fixture
def pdf(tmp_path, monkeypatch):
    page(tmp_path / "my paper.pdf", lambda c: put(c, 60, 700, "Some text here."))

    class Fake:                                     # the real model is tested on real papers
        def __init__(self, *a): pass
        def detect(self, page): return [("text", 0.9, (58, 697, 250, 710))]
    monkeypatch.setattr("wholepaper.reader.Engine", Fake)
    model = tmp_path / "model"
    model.mkdir()
    (model / "model.onnx").write_bytes(b"")
    monkeypatch.setenv("WHOLEPAPER_MODEL", str(model))
    return tmp_path / "my paper.pdf"


def test_writes_the_standard_book_beside_the_pdf(pdf, capsys):
    assert cli.main([str(pdf)]) == 0
    assert (pdf.parent / "my paper.epub").exists() and not (pdf.parent / "my paper.x4.epub").exists()
    said = capsys.readouterr().out
    assert "PARTIAL CHECK" in said and "VERIFIED" not in said


def test_writes_both_kinds_to_a_folder(pdf, tmp_path):
    assert cli.main([str(pdf), "--for", "standard,x4", "--out", str(tmp_path / "new")]) == 0
    assert sorted(p.name for p in (tmp_path / "new").iterdir()) == ["my paper.epub", "my paper.x4.epub"]


def test_failed_check_leaves_no_book(pdf, monkeypatch, capsys):
    (pdf.parent / "my paper.epub").write_text("older book")
    monkeypatch.setattr(convert, "verify", lambda *a: convert.Result(problems=["3 characters of page 1 are missing"]))
    assert cli.main([str(pdf)]) == 2
    assert (pdf.parent / "my paper.epub").read_text() == "older book"       # an older file is left alone
    assert {p.suffix for p in pdf.parent.iterdir() if p.is_file()} == {".pdf", ".epub"}
    assert "NOT VERIFIED" in capsys.readouterr().out
    assert cli.main([str(pdf), "--allow-unverified"]) == 2
    assert (pdf.parent / "my paper.UNVERIFIED.epub").exists()


def test_plain_errors(tmp_path, pdf, monkeypatch, capsys):
    assert cli.main([str(tmp_path / "none.pdf")]) == 1
    (tmp_path / "bad.pdf").write_text("not a pdf")
    assert cli.main([str(tmp_path / "bad.pdf")]) == 1
    monkeypatch.setenv("WHOLEPAPER_MODEL", str(tmp_path / "nowhere"))
    assert cli.main([str(pdf)]) == 1
    said = capsys.readouterr().err
    assert "none.pdf" in said and "bad.pdf" in said and "layout model" in said and "Traceback" not in said


def test_unknown_kind_is_refused(pdf):
    with pytest.raises(SystemExit):
        cli.main([str(pdf), "--for", "kobo9"])
