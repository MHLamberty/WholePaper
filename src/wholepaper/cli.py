"""Command line: wholepaper paper.pdf"""
from __future__ import annotations

import argparse
import os
import sys
import traceback
from collections import Counter
from pathlib import Path

from . import __version__
from .book import Pic
from .convert import ENDING, CannotConvert, convert
from .model import FILES, ModelError, fetch, find_model


def kinds(text):
    chosen = [k.strip() for k in text.split(",") if k.strip()]
    if not chosen or any(k not in ENDING for k in chosen):
        raise argparse.ArgumentTypeError(f"choose from {', '.join(ENDING)}")
    return chosen


def positive(text):
    if not text.isdecimal() or not int(text):
        raise argparse.ArgumentTypeError("give a whole number from 1")
    return int(text)


def describe(report) -> str:
    book, out = report.book, []
    whole = Counter(p.note.split(":")[0] for p in book.pages if p.note)
    pics = Counter(i.name for i in book.items if isinstance(i, Pic))
    words = sum(t.picture is not None for p in book.paras() for w in p.words for _, t in w.pieces)
    out.append(f"  Title: {book.title}")
    out.append(f"  Pages: {len(book.pages)}" + "".join(f"; {n} kept whole ({why})" for why, n in whole.items()))
    out.append(f"  Pictures: {sum(pics.values())}; words kept as pictures: {words}; line-end hyphens joined: {len(book.hyphens)}")
    hidden = sum(p.hidden for p in book.pages)
    if hidden:
        out.append(f"  Hidden in the PDF and left out: {hidden} characters")
    if book.unsure:
        out.append(f"  Bold or italic not named by the PDF, shown plain: about {sum(book.unsure.values())} letters")
    for kind, r in report.results.items():
        share = f"{r.as_text} of {r.characters} characters as text, the rest inside {r.pictures} pictures"
        if r.problems:
            out.append(f"  {kind}: NOT VERIFIED\n" + "\n".join(f"    - {p}" for p in r.problems[:10]))
        else:
            out.append(f"  {kind}: PARTIAL CHECK passed (checks 1, 2, 3, 6 and 7 of 7): {share}")
        if kind in report.files:
            out.append(f"    {report.files[kind]}")
    return "\n".join(out)


def _show(stage, done, total, page=None):
    if stage == "reading":
        print(f"\r  page {done} of {total}", end="\n" if done == total else "", flush=True)


def main(argv=None) -> int:
    os.environ.setdefault("PYTHONSAFEPATH", "1")             # page readers must not import files from the current folder
    a = argparse.ArgumentParser(prog="wholepaper", description="Turn research paper PDFs into EPUBs and check that nothing was lost.")
    a.add_argument("pdf", nargs="*", type=Path)
    a.add_argument("--version", action="version", version=f"wholepaper {__version__}")
    a.add_argument("--get-model", action="store_true", help="download the layout model (171 MB, once) from Hugging Face")
    a.add_argument("--for", dest="kinds", type=kinds, default=["standard"], metavar="KINDS",
                   help="standard (iPad, Kindle, Kobo, phones), x4 (Xteink X4 with CrossInk), or standard,x4")
    a.add_argument("--out", type=Path, help="folder for the EPUBs (default: beside each PDF)")
    a.add_argument("--greek", action="store_true", help="x4 only: keep Greek as text; needs Literata, Gentium or IBM Plex Serif on the reader")
    a.add_argument("--name-by", choices=("file", "title"), default="file", help="name each EPUB after the PDF file or the paper's title")
    a.add_argument("--title")
    a.add_argument("--authors")
    a.add_argument("--language", default="en")
    a.add_argument("--pages", type=positive, help="only the first N pages")
    a.add_argument("--jobs", type=positive, help="pages to read at the same time")
    a.add_argument("--model", type=Path, help="folder with the layout model")
    a.add_argument("--allow-unverified", action="store_true", help="write a file marked UNVERIFIED if a check fails")
    o = a.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    if not o.pdf and not o.get_model:
        a.error("name at least one PDF")
    if o.get_model:
        try:
            print(f"Downloading {sum(size for size, _ in FILES.values()) / 1e6:.0f} MB ...", flush=True)
            print(f"The layout model is in {fetch(o.model)}")
        except (ModelError, OSError) as e:
            print(f"wholepaper: {e}", file=sys.stderr)
            return 1
        if not o.pdf:
            return 0
    model = find_model(o.model)
    if not model:
        print("wholepaper: the layout model was not found. Get it once with: wholepaper --get-model", file=sys.stderr)
        return 1
    worst, password = 0, os.environ.get("WHOLEPAPER_PASSWORD")        # a password on the command line would be visible to others
    for pdf in o.pdf:
        print(pdf.name, flush=True)
        try:
            report = convert(pdf, o.out or pdf.parent, model, o.kinds, greek=o.greek, allow_unverified=o.allow_unverified, language=o.language,
                             title=o.title, authors=o.authors, pages=o.pages, jobs=o.jobs, name_by=o.name_by, password=password,
                             progress=_show if sys.stdout.isatty() else lambda *_: None)
        except CannotConvert as e:
            print(f"wholepaper: {pdf}: {e}", file=sys.stderr)
            worst = max(worst, 1)
            continue
        except Exception as e:                        # a fault in this program must not cost the user the other papers
            print(f"wholepaper: {pdf}: unexpected problem, please report it: {type(e).__name__}: {e}", file=sys.stderr)
            if os.environ.get("WHOLEPAPER_DEBUG"):
                traceback.print_exc()
            worst = max(worst, 1)
            continue
        print(describe(report), flush=True)
        worst = max(worst, 0 if report.ok else 2)
    return worst


if __name__ == "__main__":
    sys.exit(main())
