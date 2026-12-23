"""File names and folders must work on Windows, macOS, Linux and memory cards."""
import zipfile

import pytest

from wholepaper.paths import LONGEST, epub_identifier, place, safe_name


@pytest.mark.parametrize("given, wanted", [
    ("Strain in cartilage: a review", "Strain in cartilage a review"), ("a/b\\c", "a b c"), ("  dots... ", "dots"), ("..", "paper"),
    ("", "paper"), ("CON", "paper CON"), ("nul.tar", "paper nul.tar"), ("\u202eevil\u0000name", "evil name"), ("-rf", "rf"),
    ("Dépôt α 日本", "Dépôt α 日本"), ("../../etc/passwd", "etc passwd"), ("line\nbreak\ttab", "line break tab")])
def test_safe_names(given, wanted):
    assert safe_name(given) == wanted


def test_long_names_are_cut_at_a_word():
    name = safe_name("cartilage " * 40)
    assert len(name) <= LONGEST and name.endswith("cartilage")
    assert len(safe_name("x" * 500)) <= LONGEST


def epub(path, identifier):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("OEBPS/book.opf", '<package xmlns="http://www.idpf.org/2007/opf"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
                                     f'<dc:identifier>{identifier}</dc:identifier></metadata></package>')
    return path


def test_only_the_same_paper_is_replaced(tmp_path):
    assert place(tmp_path, "a", ".epub", "one") == tmp_path / "a.epub"
    epub(tmp_path / "a.epub", "one")
    assert place(tmp_path, "a", ".epub", "one") == tmp_path / "a.epub"
    assert place(tmp_path, "a", ".epub", "two") == tmp_path / "a (2).epub"
    (tmp_path / "a (2).epub").write_text("something of the user")
    (tmp_path / "a (3).epub").mkdir()
    assert place(tmp_path, "a", ".epub", "two") == tmp_path / "a (4).epub"


def test_unreadable_books_have_no_identifier(tmp_path):
    (tmp_path / "x").write_text("no zip")
    assert epub_identifier(tmp_path / "x") is None and epub_identifier(tmp_path / "none") is None


@pytest.mark.parametrize("name", ["-con", "--nul", "COM¹", "con .x", "CONIN$", "aux.tar"])
def test_names_that_windows_keeps_for_itself(name):
    assert safe_name(name).startswith("paper")


def test_a_locked_or_odd_archive_with_the_wanted_name_is_left_alone(tmp_path):
    import zipfile
    book = tmp_path / "a.epub"
    with zipfile.ZipFile(book, "w") as z:
        z.writestr("OEBPS/book.opf", "<package/>")
    data = bytearray(book.read_bytes())
    data[6] |= 1                                        # says that it is encrypted
    data[data.rindex(b"PK\x01\x02") + 8] |= 1
    book.write_bytes(data)
    assert place(tmp_path, "a", ".epub", "x").name == "a (2).epub"
    data[6] &= 254
    data[data.rindex(b"PK\x01\x02") + 8] &= 254
    data[data.rindex(b"PK\x01\x02") + 10] = data[8] = 77            # an unknown way of packing
    book.write_bytes(data)
    assert place(tmp_path, "a", ".epub", "x").name == "a (2).epub"
