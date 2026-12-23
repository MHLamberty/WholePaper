"""One job in a process of its own, so a damaged PDF can never take the app down with it.

It reads one JSON request from standard input and writes one JSON message per line.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import traceback
from pathlib import Path

from .book import Pic
from .convert import CannotConvert, check_pdf, convert


def page_state(page) -> dict:
    """What became of one page, for the strip in the app."""
    area = page.width * page.height or 1
    share = sum(max(0, b.box[2] - b.box[0]) * max(0, b.box[3] - b.box[1]) for b in page.crops) / area
    why = page.note.split(":")[0]
    return dict(n=page.index + 1, state="whole" if why else "pictures" if share > 0.5 else "text", why=why, share=round(min(1, share), 2))


def summary(report) -> dict:
    book = report.book
    return dict(
        title=book.title, authors=book.authors, strip=[page_state(p) for p in book.pages],
        pictures=sum(isinstance(i, Pic) for i in book.items),
        words_as_pictures=sum(t.picture is not None for p in book.paras() for w in p.words for _, t in w.pieces),
        hidden=sum(p.hidden for p in book.pages if not p.note), unstyled=sum(book.unsure.values()),
        kinds={k: dict(characters=r.characters, as_text=r.as_text, pictures=r.pictures, problems=r.problems[:20],
                       path=str(report.files[k]) if k in report.files else None,
                       size=report.files[k].stat().st_size if k in report.files else 0) for k, r in report.results.items()})


def draw_pages(request, say):
    """Pictures of the PDF's pages, for comparing them with the book."""
    from .inventory import open_pdf
    count = check_pdf(request["pdf"], request.get("password"))
    doc, folder = open_pdf(request["pdf"]), Path(request["folder"])
    for n in range(count):
        page = doc[n]
        width, height = page.get_size()
        scale = min(3.0, 1400 / max(width, height, 1))
        part = folder / f"{n + 1}.part"
        page.render(scale=scale).to_pil().convert("RGB").save(part, "PNG")
        os.replace(part, folder / f"{n + 1}.png")
        page.close()
        say(event="page", n=n + 1)
    say(event="done")


def private_channels():
    """The app's request and a stream for the replies, kept away from libraries and helper processes.

    Helper processes must not inherit the input: on Windows they would freeze at start for as long as this one listens to it.
    """
    listen, out = os.fdopen(os.dup(0), "rb"), os.fdopen(os.dup(1), "w", encoding="utf8", newline="\n")
    nothing = os.open(os.devnull, os.O_RDWR)
    os.dup2(nothing, 0)
    os.dup2(2, 1)
    os.close(nothing)
    sys.stdin, sys.stdout = open(0, closefd=False), sys.stderr
    if sys.platform == "win32":
        import ctypes
        import msvcrt
        kernel = ctypes.WinDLL("kernel32")
        for number, fd in ((-10, 0), (-11, 1)):
            kernel.SetStdHandle(ctypes.c_ulong(number & 0xFFFFFFFF), ctypes.c_void_p(msvcrt.get_osfhandle(fd)))
    request = json.loads(listen.readline())
    threading.Thread(target=lambda: (listen.read(), os._exit(3)), daemon=True).start()     # the app is gone
    return request, out


def main() -> int:
    request, out = private_channels()

    def say(**message):
        out.write(json.dumps(message) + "\n")
        out.flush()

    try:
        if request["do"] == "pages":
            draw_pages(request, say)
            return 0
        report = convert(
            request["pdf"], request["folder"], request["model"], request["kinds"], greek=request.get("greek", False),
            language=request.get("language") or "en", title=request.get("title") or None, authors=request.get("authors") or None,
            name_by=request.get("name_by", "file"), password=request.get("password"), allow_unverified=request.get("allow_unverified", False),
            jobs=request.get("jobs"),
            progress=lambda stage, done, total, page=None: say(
                event="progress", stage=stage, done=done, total=total, page=page_state(page) if page else None))
        say(event="done", ok=report.ok, **summary(report))
        return 0
    except CannotConvert as e:
        say(event="error", code=e.code, message=str(e))
    except MemoryError:
        say(event="error", code="memory", message="The computer ran out of memory.")
    except Exception as e:
        say(event="error", code="crashed", message=f"Unexpected problem: {type(e).__name__}: {str(e)[:300]}", trace=traceback.format_exc()[-4000:])
    return 1
