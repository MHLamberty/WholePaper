"""Try a finished program as a user would: convert a small paper, look at the book, open the app and quit it.

    python packaging/smoke.py --cli "path/to/wholepaper-cli" [--app "path/to/WholePaper"] [--keep folder]

Needs reportlab, which draws the sample paper.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path


def sample(path):
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path), pagesize=letter)
    c.setTitle("A small paper about cartilage")
    c.setFont("Helvetica-Bold", 18)
    c.drawString(72, 700, "A small paper about cartilage")
    for page in range(2):
        c.setFont("Helvetica", 11)
        for k in range(12):
            c.drawString(72, 660 - 14 * k, f"Line {k + 1} of page {page + 1} says that the tissue was loaded, held and measured again.")
        for x in range(60):
            c.line(120 + 5 * x, 260 + x % 7 * 9, 125 + 5 * x, 260 + (x + 1) % 7 * 9)
        c.rect(110, 240, 320, 100)
        c.setFont("Helvetica", 9)
        c.drawString(110, 222, f"Figure {page + 1}. Force against time.")
        c.showPage()
    c.save()


def look(epub):
    with zipfile.ZipFile(epub) as z:
        text = " ".join(re.sub(r"<[^>]+>", " ", z.read(n).decode()) for n in z.namelist() if re.search(r"part\d+\.xhtml", n))
        pictures = sum(n.endswith(".png") for n in z.namelist())
    text = " ".join(text.split())
    for page in (1, 2):
        for k in range(12):
            assert f"Line {k + 1} of page {page} says" in text, (page, k)
    assert pictures >= 2, "a figure is missing"


def try_app(command, home):
    env = dict(os.environ, WHOLEPAPER_HOME=str(home))
    p = subprocess.Popen([*command, "--stay", "--no-window"], env=env, stdin=subprocess.DEVNULL)
    try:
        note, deadline = home / "running.json", time.time() + 60
        while not note.exists():
            assert time.time() < deadline and p.poll() in (None, 0), "the app did not start"
            time.sleep(0.5)
        running = json.loads(note.read_text(encoding="utf8"))
        headers = {"Cookie": f"{running['cookie']}={running['secret']}", "X-WholePaper": "1", "Content-Type": "application/json"}
        ask = lambda path, data=None: urllib.request.urlopen(urllib.request.Request(f"http://{running['host']}{running['base']}{path}", data, headers), timeout=20).read()
        assert b"WholePaper" in ask("/")
        ask("/api/quit", b"{}")
        assert p.wait(30) == 0
        while note.exists():                  # on Windows the .exe only starts the app, so watch the app's own file
            assert time.time() < deadline + 60, "the app did not quit"
            time.sleep(0.5)
    finally:
        if p.poll() is None:
            p.kill()


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--cli", required=True, help="the program; arguments that belong to it follow after |")
    a.add_argument("--app")
    a.add_argument("--keep", type=Path)
    o = a.parse_args()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        folder = o.keep or Path(t) / "books é"
        folder.mkdir(parents=True, exist_ok=True)
        sample(Path(t) / "sample paper.pdf")
        subprocess.run([*o.cli.split("|"), str(Path(t) / "sample paper.pdf"), "--for", "standard,x4", "--out", str(folder)], check=True, stdin=subprocess.DEVNULL)
        look(folder / "sample paper.epub")
        assert (folder / "sample paper.x4.epub").stat().st_size > 1000
        if o.app:
            (Path(t) / "home").mkdir()
            try_app(o.app.split("|"), Path(t) / "home")
    print("the finished program works")
    sys.exit(0)
