"""Where files go: settings, exports, and names that work on Windows, macOS, Linux and SD cards."""
from __future__ import annotations

import os
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path

RESERVED = {"con", "prn", "aux", "nul", "conin$", "conout$", *(f"com{k}" for k in range(1, 10)), *(f"lpt{k}" for k in range(1, 10))}
LONGEST = 120                 # letters in a file name, so that folders and endings still fit


def config_folder() -> Path:
    if os.environ.get("WHOLEPAPER_HOME"):
        return Path(os.environ["WHOLEPAPER_HOME"])
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / "WholePaper"
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/WholePaper"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "wholepaper"


def move_to_safe_folder():
    """Leave the folder the program was started in. It may hold downloaded files that Windows or Python would take for their own."""
    for name in ("WHOLEPAPER_HOME", "WHOLEPAPER_MODEL"):
        if os.environ.get(name):
            os.environ[name] = os.path.abspath(os.environ[name])
    if os.environ.get("PYTHONPATH"):
        os.environ["PYTHONPATH"] = os.pathsep.join(os.path.abspath(p) for p in os.environ["PYTHONPATH"].split(os.pathsep) if p)
    os.chdir(Path.home())


def documents_folder() -> Path:
    """The user's Documents folder, also when Windows keeps it in OneDrive."""
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
                return Path(os.path.expandvars(winreg.QueryValueEx(k, "Personal")[0]))
        except OSError:
            pass
    folder = Path.home() / "Documents"
    return folder if folder.is_dir() else Path.home()


def safe_name(text: str, fallback="paper") -> str:
    """A file name without the ending that every system and e-reader accepts."""
    text = unicodedata.normalize("NFC", text)
    text = "".join(" " if unicodedata.category(c) in ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp") else c for c in text)
    text = re.sub(r'[<>:"/\\|?*]+', " ", text)
    text = re.sub(r"\s+", " ", text).strip(" .").lstrip("- .")
    if len(text) > LONGEST:
        cut = text[:LONGEST]
        text = (cut.rsplit(" ", 1)[0] if " " in cut[40:] else cut).strip(" .")
    if not text or unicodedata.normalize("NFKC", text.split(".")[0]).strip().lower() in RESERVED:       # Windows reads ¹ as 1 here
        text = f"{fallback} {text}".strip()
    return text


def epub_identifier(path) -> str | None:
    """The identifier inside an EPUB, or None if it cannot be read."""
    try:
        with zipfile.ZipFile(path) as z:
            if z.getinfo("OEBPS/book.opf").file_size > 50_000_000:
                return None
            root = ET.fromstring(z.read("OEBPS/book.opf"))
        return root.findtext("{*}metadata/{http://purl.org/dc/elements/1.1/}identifier")
    except (OSError, KeyError, RuntimeError, EOFError, zlib.error, ET.ParseError, zipfile.BadZipFile):      # it may be anyone's file
        return None


def place(folder: Path, stem: str, ending: str, identifier: str) -> Path:
    """Where to save. An earlier conversion of the same PDF is replaced; any other file is left alone."""
    for k in range(1, 10000):
        path = folder / f"{stem}{'' if k == 1 else f' ({k})'}{ending}"
        if not os.path.lexists(path) or (path.is_file() and epub_identifier(path) == identifier):
            return path
    raise OSError(f"too many files named {stem} in {folder}")
