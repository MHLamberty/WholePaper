"""PDF in, checked EPUB out."""
from __future__ import annotations

import multiprocessing
import os
import sys
import uuid
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, field
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as raw

from .book import Book, make_book
from .epub import identifier, write_epub
from .inventory import open_pdf, unlock
from .paths import place, safe_name
from .reader import PER_JOB, PER_POINT, SPARE, free_memory, read_pdf, stop_with_parent
from .verify import Result, read_again, verify

LARGEST = 4800 ** 2         # square points: three times an A0 poster
AT_ONCE_FROM = 4      # pages; for less, starting another process takes longer than it saves
MOST_HELPERS = 6      # that write and check
ENDING = {"standard": ".epub", "x4": ".x4.epub"}


class CannotConvert(Exception):
    """A reason the user can act on. `code` is one of: missing, not_pdf, password, empty, too_large, folder, space, model, crashed."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


@dataclass
class Report:
    book: Book
    files: dict[str, Path] = field(default_factory=dict)          # kind -> file written
    results: dict[str, Result] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not any(r.problems for r in self.results.values())


def check_pdf(pdf, password=None) -> int:
    """The number of pages, or a CannotConvert that says what is wrong."""
    pdf = Path(pdf)
    try:
        with open(pdf, "rb") as f:
            start = f.read(1024)
    except OSError as e:
        if sys.platform == "win32" and len(str(pdf.absolute())) >= 260:
            raise CannotConvert("missing", "The path to this file is too long for Windows. Move the PDF to a folder with a shorter path, then add it again.") from e
        raise CannotConvert("missing", f"The file cannot be opened: {e.strerror or e}") from e
    if b"%PDF-" not in start:
        raise CannotConvert("not_pdf", "This is not a PDF file.")
    unlock(pdf, password)
    try:
        doc = pdfium.PdfDocument(str(pdf), password=password)
    except pdfium.PdfiumError as e:
        if getattr(e, "err_code", None) == raw.FPDF_ERR_PASSWORD or "password" in str(e).lower():
            raise CannotConvert("password", "The password is wrong. Check capital letters and try again." if password else "This PDF needs a password.") from e
        raise CannotConvert("not_pdf", "The PDF is damaged and cannot be opened. Download it again, or open it in a PDF reader and save a new copy.") from e
    pages = len(doc)
    sizes = [doc.get_page_size(k) for k in range(pages)]
    doc.close()
    if not pages:
        raise CannotConvert("empty", "The PDF has no pages.")
    for k, (width, height) in enumerate(sizes, 1):
        if width * height > LARGEST:
            raise CannotConvert("too_large", f"Page {k} is {width / 72 * 2.54:.0f} x {height / 72 * 2.54:.0f} cm. That is too large to convert.")
    return pages


def convert(pdf, folder, model, kinds=("standard",), *, greek=False, allow_unverified=False, language="en",
            title=None, authors=None, pages=None, jobs=None, name_by="file", password=None,
            progress=lambda stage, done, total, page=None: None) -> Report:
    """`progress` is told the stage (reading, writing or checking), how far it is, and the page just read."""
    pdf, folder = Path(pdf), Path(folder)
    check_pdf(pdf, password)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        probe = folder / f".wholepaper-probe-{uuid.uuid4().hex}.part"
        probe.touch()
        probe.unlink()
    except OSError as e:
        raise CannotConvert("folder", f"Cannot save in {folder}: {e.strerror or e}. Choose another folder.") from e
    try:
        data, meta = read_pdf(pdf, model, jobs, pages, lambda done, total, page=None: progress("reading", done, total, page), password)
    except BrokenProcessPool as e:
        raise CannotConvert("crashed", "A page could not be read. The PDF may be damaged, or the computer ran out of memory.") from e
    report = Report(make_book(data, meta, title, authors))
    stem = safe_name(report.book.title if name_by == "title" else pdf.stem)
    # Written under another name first, so a failed check never leaves a book that looks finished.
    mine = os.environ.get("WHOLEPAPER_DRAFTS", "x")          # the app removes the drafts of a paper that it stops
    drafts = {kind: folder / f".wholepaper-{mine}-{uuid.uuid4().hex}.part" for kind in kinds}
    books = _books(report.book, pdf, drafts, greek, language, pages, password, progress)
    try:
        for kind, draft in drafts.items():
            result = report.results[kind] = next(books)
            if not result.problems or allow_unverified:
                ending = ENDING[kind] if not result.problems else ENDING[kind].replace(".epub", ".UNVERIFIED.epub")
                target = place(folder, stem, ending, identifier(pdf, kind))
                os.replace(draft, target)
                report.files[kind] = target
    except OSError as e:
        code = "space" if getattr(e, "errno", None) == 28 or getattr(e, "winerror", None) == 112 else "folder"
        reason = "The disk is full." if code == "space" else f"The EPUB cannot be saved in {folder}: {e.strerror or e}"
        raise CannotConvert(code, reason) from e
    finally:
        books.close()                                   # waits for a helper that is still writing
        for draft in drafts.values():
            draft.unlink(missing_ok=True)
    return report


_open = {}


def _start(pdf, password):
    stop_with_parent()
    unlock(pdf, password)
    _open["doc"] = open_pdf(pdf)


def _again(index):
    return read_again(_open["doc"], [index])


def _helpers(book) -> int:
    """How many processes to write and check a book with. One means that this process does it alone."""
    cores, memory = os.cpu_count() or 1, free_memory()
    if len(book.pages) < AT_ONCE_FROM or cores < 4:
        return 1
    room = MOST_HELPERS if memory is None else int((memory - SPARE) // (PER_JOB + PER_POINT * max(p.width * p.height for p in book.pages)))
    return max(1, min(MOST_HELPERS, max(2, cores // 3), len(book.pages), room))


def _books(book, pdf, drafts, greek, language, pages, password, progress):
    """The result for each draft in turn. All are compared with one second reading of the PDF."""
    left, helpers = list(drafts), _helpers(book)
    if helpers > 1:
        try:
            with ProcessPoolExecutor(helpers, multiprocessing.get_context("spawn"), _start, (str(pdf), password)) as pool:
                progress("writing", 0, len(drafts))
                written = [pool.submit(write_epub, book, pdf, drafts[kind], kind, greek, language) for kind in left]
                fresh = {}
                for part in [pool.submit(_again, p.index) for p in book.pages]:
                    fresh |= part.result()
                progress("checking", 0, len(drafts))
                checked = [pool.submit(verify, drafts[kind], book, w.result(), pdf, pages, fresh) for kind, w in zip(drafts, written)]
                for k, one in enumerate(checked):
                    result = one.result()
                    progress("checking", k + 1, len(drafts))
                    left.pop(0)
                    yield result
            return
        except BrokenProcessPool:                       # too little memory, perhaps: go on one by one
            pass
    unlock(pdf, password)
    fresh = None
    for kind in left:
        progress("writing", list(drafts).index(kind), len(drafts))
        ledger = write_epub(book, pdf, drafts[kind], kind, greek, language)
        progress("checking", list(drafts).index(kind), len(drafts))
        if fresh is None:
            doc = open_pdf(pdf)
            fresh = read_again(doc, [p.index for p in book.pages])
            doc.close()
        yield verify(drafts[kind], book, ledger, pdf, pages, fresh)
