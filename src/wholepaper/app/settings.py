"""The choices the app remembers."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from ..convert import ENDING
from ..paths import config_folder, documents_folder

DEFAULTS = dict(kinds=["standard"], greek=False, beside=False, name_by="file", language="en", keep_unverified=False)


def default_export() -> str:
    return str(documents_folder() / "WholePaper")


def clean(new: dict, old: dict) -> dict:
    """`old` with the valid parts of `new`. Raises ValueError with a message for the user."""
    out = dict(old)
    for key in ("greek", "beside", "keep_unverified"):
        if key in new:
            out[key] = bool(new[key])
    if "kinds" in new:
        kinds = [k for k in ENDING if k in new["kinds"]]
        if not kinds:
            raise ValueError("Choose at least one kind of e-reader.")
        out["kinds"] = kinds
    if "name_by" in new and new["name_by"] in ("file", "title"):
        out["name_by"] = new["name_by"]
    if "language" in new:
        code = str(new["language"]).strip()
        if not re.fullmatch(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8}){0,3}", code):
            raise ValueError("Use a language code such as en, es or pt-BR.")
        out["language"] = code
    if "export" in new:
        text = str(new["export"]).strip().strip('"')
        folder = Path(text).expanduser()
        if not text or not folder.is_absolute():
            raise ValueError("Give the full path of a folder.")
        if folder.exists() and not folder.is_dir():
            raise ValueError("That is a file, not a folder.")
        out["export"] = str(folder)
    return out


def load() -> dict:
    base = dict(DEFAULTS, export=default_export())
    try:
        saved = json.loads((config_folder() / "settings.json").read_text(encoding="utf8"))
        return clean(saved, base)
    except (OSError, ValueError, TypeError, AttributeError):
        return base


def save(settings: dict):
    folder = config_folder()
    folder.mkdir(parents=True, exist_ok=True)
    part = folder / f"settings.{os.getpid()}.part"
    part.write_text(json.dumps(settings, indent=1), encoding="utf8")
    os.replace(part, folder / "settings.json")
