"""Parts shared by the Windows and macOS builds."""
from __future__ import annotations

import importlib.metadata as metadata
import re
import shutil
import sys
import tomllib
from pathlib import Path


def needed(name, seen=None) -> dict:
    """{name: distribution} of everything that `name` needs, itself included."""
    seen = {} if seen is None else seen
    key = re.sub(r"[-_.]+", "-", name).lower()
    if key in seen:
        return seen
    seen[key] = dist = metadata.distribution(name)
    for r in dist.requires or []:
        if "extra ==" in r:
            continue
        try:
            needed(re.match(r"[\w.-]+", r)[0], seen)
        except metadata.PackageNotFoundError:
            if ";" not in r:                      # with a condition, it may be for another system
                raise
    return seen


def everything() -> dict:
    """All packages that the finished program contains, found from pyproject.toml."""
    project = tomllib.loads((Path(__file__).resolve().parent.parent / "pyproject.toml").read_text(encoding="utf8"))["project"]
    out = {}
    for r in project["dependencies"]:
        needed(re.match(r"[\w.-]+", r)[0], out)
    return out


def collect_licences(third, folder: Path):
    """Copy the licence texts of Python and of every package into one folder."""
    folder.mkdir(parents=True, exist_ok=True)
    base = Path(sys.base_prefix)
    found = [p for p in (base / "LICENSE.txt", base / f"lib/python{sys.version_info.major}.{sys.version_info.minor}/LICENSE.txt") if p.is_file()]
    if not found:
        raise SystemExit("the licence text of Python was not found")
    shutil.copyfile(found[0], folder / "Python.txt")
    for key, dist in third.items():
        texts = 0
        for f in dist.files or []:
            source = Path(dist.locate_file(f))
            if re.match(r"(licen[cs]e|copying|notice|third.?party|bsd|apache)", source.name, re.I) and source.is_file() \
                    and source.suffix.lower() in ("", ".txt", ".md", ".apache", ".bsd", ".mit"):
                name = "-".join(p for p in Path(f).parts if not p.endswith(".dist-info") and p != "licenses")
                shutil.copyfile(source, folder / (f"{key}-{name}" + ("" if source.suffix in (".txt", ".md") else ".txt")))
                texts += 1
        if not texts:
            head = dist.metadata
            terms = head.get("License-Expression") or head.get("License") or "; ".join(c for c in head.get_all("Classifier") or [] if c.startswith("License"))
            if not terms:
                raise SystemExit(f"no licence found for {key}")
            (folder / f"{key}.txt").write_text(f"{head['Name']} {dist.version}\nLicence: {terms}\n{head.get('Home-page') or ''}\n", encoding="utf8")


def icon(path):
    """The app's icon as .ico or .icns, drawn like icon.svg."""
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (1024, 1024))
    d = ImageDraw.Draw(im)

    def box(x, y, w, h):
        return [16 * x, 16 * y, 16 * (x + w), 16 * (y + h)]
    d.rounded_rectangle(box(6, 4, 34, 46), 48, "white", "#22333b", 48)
    for y, w in ((14, 20), (21, 20), (28, 12)):
        d.rounded_rectangle(box(13, y - 1.5, w, 3), 24, "#22333b")
    d.rounded_rectangle(box(28, 22, 30, 38), 80, "#2456a6")
    d.rounded_rectangle(box(33, 27, 20, 25), 24, "#e4e9e7")
    for y, w in ((33, 12), (38, 12), (43, 7)):
        d.rounded_rectangle(box(37, y - 1.2, w, 2.4), 16, "#22333b")
    if Path(path).suffix == ".icns":
        im.save(path)
    else:
        im.save(path, sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
