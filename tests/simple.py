"""Small PDFs made without matplotlib, which is slow to load."""
from importlib.util import find_spec
from pathlib import Path

from reportlab.lib.pagesizes import letter
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from wholepaper.inventory import inventory, open_pdf

for name in ("Vera", "VeraIt", "VeraBd"):        # shipped with reportlab
    pdfmetrics.registerFont(TTFont(name, name + ".ttf"))
_mpl = Path(find_spec("matplotlib").submodule_search_locations[0])      # found without loading it
pdfmetrics.registerFont(TTFont("Greek", str(_mpl / "mpl-data/fonts/ttf/DejaVuSans.ttf")))
BODY, ITALIC, BOLD = "Vera", "VeraIt", "VeraBd"


def page(path, draw):
    c = canvas.Canvas(str(path), pagesize=letter)
    draw(c)
    c.showPage()
    c.save()
    return inventory(open_pdf(path), 0)


def put(c, x, y, *parts):
    """Each part is (text, font, size, rise) or plain text. Returns the end position."""
    for p in parts:
        text, font, size, rise = (p, BODY, 10, 0) if isinstance(p, str) else p
        c.setFont(font, size)
        c.drawString(x, y + rise, text)
        x += c.stringWidth(text, font, size)
    return x
