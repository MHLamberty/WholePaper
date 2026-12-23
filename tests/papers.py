"""Generate PDFs whose true layout is known.

Each builder writes a PDF and returns {page_index: [Block, ...]}, the layout a
perfect engine would report. Boxes are PDF points, origin bottom-left.
"""
from __future__ import annotations

import io
import random
from dataclasses import replace
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from wholepaper.checks import Block

W, H = letter
FONT_DIR = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
for name in ("DejaVuSerif", "DejaVuSerif-Italic", "DejaVuSans"):
    pdfmetrics.registerFont(TTFont(name, str(FONT_DIR / f"{name}.ttf")))
BODY = "DejaVuSerif"

WORDS = (
    "the measured response of each sample was compared with a model that "
    "includes diffusion and surface loss while keeping temperature fixed so "
    "efficient first-order fits could be obtained for all conditions tested "
    "here and the residual error stayed below the noise floor"
).split()


def prose(rng: random.Random, n: int) -> str:
    return " ".join(rng.choice(WORDS) for _ in range(n)).capitalize() + "."


class Page:
    def __init__(self, c: canvas.Canvas):
        self.c, self.blocks = c, []

    def para(self, name, x, top, width, text, size=9, font=BODY, kind="text"):
        lines = simpleSplit(text, font, size, width)
        self.c.setFont(font, size)
        lead = size * 1.25
        for i, line in enumerate(lines):
            self.c.drawString(x, top - size - i * lead, line)
        bottom = top - size - (len(lines) - 1) * lead - size * 0.3
        wide = max(pdfmetrics.stringWidth(s, font, size) for s in lines)
        self.blocks.append(Block(name, kind, (x - 1, bottom, x + wide + 1, top + 1)))
        return bottom

    def crop(self, name, box):
        self.blocks.append(Block(name, "crop", box))


def plot(c, x, y, w, h, rng, pale=False):
    """Vector line chart with axes, ticks, labels and markers."""
    c.setLineWidth(0.7)
    c.line(x + 30, y + 22, x + w - 4, y + 22)
    c.line(x + 30, y + 22, x + 30, y + h - 4)
    c.setFont("DejaVuSans", 6)
    for i in range(5):
        tx = x + 30 + i * (w - 40) / 4
        c.line(tx, y + 22, tx, y + 19)
        c.drawCentredString(tx, y + 11, f"{i * 5}")
    c.drawCentredString(x + w / 2, y + 2, "Time (min)")
    for colour in ((0.1, 0.3, 0.8), (0.85, 0.85, 0.6) if pale else (0.8, 0.2, 0.1)):
        c.setStrokeColorRGB(*colour)
        p = c.beginPath()
        for i in range(30):
            px = x + 32 + i * (w - 42) / 29
            py = y + 30 + (h - 45) * rng.random()
            (p.moveTo if i == 0 else p.lineTo)(px, py)
        c.drawPath(p)
    c.setStrokeColorRGB(0, 0, 0)


def two_column(path: Path):
    rng, out = random.Random(1), {}
    c = canvas.Canvas(str(path), pagesize=letter)
    for n in range(4):
        p = Page(c)
        p.para("header", 54, H - 30, 400, "Author et al. / Journal of Tests", 8, kind="furniture")
        p.para("pageno", W / 2, 34, 40, str(101 + n), 8, kind="furniture")
        for col, x in enumerate((54, 318)):
            y = H - 72
            if n and col:
                plot(c, x, y - 150, 240, 150, rng, pale=n == 2)
                p.crop(f"fig{n}", (x - 1, y - 151, x + 241, y + 1))
                y = p.para(f"caption{n}", x, y - 158, 240, f"Figure {n}. {prose(rng, 12)}", 8) - 12
            for k in range(4 if y > 600 else 3):
                y = p.para(f"p{col}{k}", x, y, 240, prose(rng, 45)) - 10
            if col == 0:
                c.setLineWidth(0.5)
                c.line(x, 92, x + 80, 92)
                p.para("footnote", x, 88, 240, "1 Present address: Example Institute.", 7)
        out[n] = p.blocks
        c.showPage()
    c.save()
    return out


def maths(path: Path):
    rng, out = random.Random(2), {}
    c = canvas.Canvas(str(path), pagesize=letter)
    for n in range(2):
        p, y = Page(c), H - 80
        for k in range(4):
            y = p.para(f"p{k}", 80, y, 440, prose(rng, 60), 10) - 22
            # display equation: fraction bar plus a radical drawn as a path
            c.setFont("DejaVuSerif-Italic", 11)
            c.drawString(230, y - 14, "k  =")
            c.drawString(272, y - 6, "a + b")
            c.line(268, y - 11, 312, y - 11)
            c.drawString(280, y - 23, "2c")
            path_ = c.beginPath()
            for i, (dx, dy) in enumerate(((0, -14), (3, -20), (7, -4), (34, -4))):
                (path_.moveTo if i == 0 else path_.lineTo)(320 + dx, y + dy)
            c.drawPath(path_)
            c.drawString(330, y - 16, "x")
            c.setFont(BODY, 10)
            c.drawString(490, y - 14, f"({k + 1})")
            p.crop(f"eq{k}", (228, y - 28, 512, y + 4))
            y -= 44
        # inline symbol drawn as a shape inside a paragraph, with no character
        c.setFont(BODY, 10)
        c.drawString(80, y - 10, "Here the operator")
        c.circle(181, y - 7, 3.2)
        c.line(178, y - 7, 184, y - 7)
        c.drawString(190, y - 10, "acts on the state and 10")
        c.setFont(BODY, 6.5)
        c.drawString(326, y - 6, "5")
        p.blocks.append(Block("inline_para", "text", (79, y - 14, 334, y + 2)))
        p.crop("inline_symbol", (176.5, y - 11.5, 185.5, y - 2.5))
        out[n] = p.blocks
        c.showPage()
    c.save()
    return out


def table_box_photo(path: Path):
    rng = random.Random(3)
    c = canvas.Canvas(str(path), pagesize=letter)
    p, y = Page(c), H - 70
    y = p.para("p0", 60, y, 480, prose(rng, 60), 10) - 16
    top = y
    c.setLineWidth(0.6)
    c.line(60, y, 540, y)
    c.setFont(BODY, 8)
    for r in range(6):
        for k in range(6):
            c.drawString(64 + k * 80, y - 12, f"{rng.random() * 100:.2f}" if r else f"Col {k}")
        y -= 16
        if r in (0, 5):
            c.line(60, y, 540, y)
    p.crop("table", (59, y - 1.5, 541, top + 1.5))
    y -= 24
    c.setFillColorRGB(0.92, 0.95, 1)
    c.rect(60, y - 92, 480, 92, stroke=0, fill=1)
    c.setFillColorRGB(0, 0, 0)
    p.para("tinted_box", 70, y - 8, 455, "Key point. " + prose(rng, 50), 9)
    y -= 112
    noise = np.random.default_rng(0).normal(0, 25, (240, 360))
    gy, gx = np.mgrid[0:240, 0:360]
    photo = np.clip(120 + 60 * np.sin(gx / 25) * np.cos(gy / 30) + noise, 0, 255)
    buf = io.BytesIO()
    Image.fromarray(photo.astype("uint8")).save(buf, "PNG")
    c.drawImage(ImageReader(buf), 60, y - 200, 300, 200)
    p.crop("photo", (59, y - 201, 361, y + 1))
    p.para("photo_caption", 60, y - 208, 400, "Figure 1. " + prose(rng, 14), 8)
    c.showPage()
    c.save()
    return {0: p.blocks}


def mpl_page(path: Path):
    """Different PDF producer: mathtext, embedded fonts, bar and scatter plots."""
    rng = np.random.default_rng(4)
    fig = plt.figure(figsize=(8.5, 11))
    boxes = []

    def text(name, x, y, s, size=10, kind="text"):
        boxes.append((name, kind, fig.text(x, y, s, fontsize=size, va="top")))

    prng = random.Random(4)
    for k, y in enumerate((0.94, 0.86)):
        body = "\n".join(" ".join(prng.choice(WORDS) for _ in range(13)) for _ in range(4))
        text(f"p{k}", 0.1, y, body)
    text("equation", 0.35, 0.77, r"$\int_0^\infty \frac{e^{-x^2}}{\sqrt{x+1}}\,dx = \sum_n \alpha_n$", 14, "crop")
    ax = fig.add_axes([0.14, 0.45, 0.3, 0.22])
    ax.bar(range(6), rng.random(6), color="0.8")
    ax.set_xlabel("Group")
    ax2 = fig.add_axes([0.58, 0.45, 0.3, 0.22])
    ax2.scatter(rng.random(40), rng.random(40), s=4)
    ax2.set_ylabel(r"$\beta$ (a.u.)")
    text("caption", 0.1, 0.38, "Figure 1. Group means (left) and samples (right).", 9)
    fig.canvas.draw()
    r = fig.canvas.get_renderer()
    k = 72 / fig.dpi
    blocks = []
    for name, kind, art in boxes + [("bars", "crop", ax), ("scatter", "crop", ax2)]:
        b = art.get_tightbbox(r) if art in (ax, ax2) else art.get_window_extent(r)
        blocks.append(Block(name, kind, (b.x0 * k - 2, b.y0 * k - 2, b.x1 * k + 2, b.y1 * k + 2)))
    fig.savefig(path)
    plt.close(fig)
    return {0: blocks}


def awkward(path: Path):
    """White, hidden, pale and sideways text."""
    rng = random.Random(5)
    c = canvas.Canvas(str(path), pagesize=letter)
    p, y = Page(c), H - 70
    y = p.para("p0", 60, y, 480, prose(rng, 60), 10) - 14
    c.setFillColorRGB(1, 1, 1)
    c.setFont(BODY, 9)
    c.drawString(60, y - 10, "white text that nobody can see")
    c.setFillColorRGB(0, 0, 0)
    c.saveState()          # hidden mode would otherwise leak into later text
    t = c.beginText(60, y - 30)
    t.setTextRenderMode(3)
    t.setFont(BODY, 9)
    t.textLine("hidden text layer")
    c.drawText(t)
    c.restoreState()
    y -= 44
    c.setFillColorRGB(0.8, 0.8, 0.8)
    y = p.para("pale", 60, y, 480, "Pale grey note: " + prose(rng, 20), 9) - 14
    c.setFillColorRGB(0, 0, 0)
    c.beginForm("boxed")   # text stored inside a reusable form object
    p.para("form_text", 60, y, 480, "Stored in a form: " + prose(rng, 30), 9)
    c.endForm()
    c.doForm("boxed")
    c.saveState()
    c.translate(575, 300)
    c.rotate(90)
    c.setFont(BODY, 8)
    c.drawString(0, 0, "Sideways margin note kept as an image")
    c.restoreState()
    wide = pdfmetrics.stringWidth("Sideways margin note kept as an image", BODY, 8)
    p.crop("sideways", (566, 299, 579, 301 + wide))
    c.showPage()
    c.save()
    return {0: p.blocks}


BUILDERS = {
    "two_column": two_column,
    "maths": maths,
    "table_box_photo": table_box_photo,
    "mpl_page": mpl_page,
    "awkward": awkward,
}


def trimmed(b: Block, side: int, frac: float) -> Block:
    x0, y0, x1, y1 = b.box
    dx, dy = (x1 - x0) * frac, (y1 - y0) * frac
    return replace(b, box=[(x0 + dx, y0, x1, y1), (x0, y0 + dy, x1, y1),
                           (x0, y0, x1 - dx, y1), (x0, y0, x1, y1 - dy)][side])
