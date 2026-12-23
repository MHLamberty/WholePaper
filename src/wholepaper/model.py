"""Find the layout model, or fetch it once and check its fingerprint."""
from __future__ import annotations

import hashlib
import os
import sys
import urllib.request
from pathlib import Path

from .paths import config_folder

NAME = "docling-project/docling-layout-heron-onnx"
SOURCE = f"https://huggingface.co/{NAME}/resolve/main/"
FILES = {                       # file: (size in bytes, SHA-256)
    "config.json": (878, "c6e67b6cdf64fa245779d0409bb994aa96e8c1790e15ec07a65843628e232180"),
    "preprocessor_config.json": (445, "54d086cf0d7d371f7fac36e5d3a0dae31e211298affc816106cc376506799d58"),
    "model.onnx": (171220471, "59c81a3a2923042d85034ffc487f8f47e4854117e879aef89b2b9f728fb4922a"),
}


class ModelError(OSError):
    pass


def complete(folder) -> bool:
    try:
        return all((Path(folder) / n).stat().st_size == size for n, (size, _) in FILES.items())
    except OSError:
        return False


def find_model(given=None) -> Path | None:
    """The folder to use. A folder named by the user is used or refused, never silently replaced."""
    given = given or os.environ.get("WHOLEPAPER_MODEL")
    if given:
        return Path(given) if (Path(given) / "model.onnx").is_file() else None
    beside = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "model"      # put there by the installer
    return next((p for p in (beside, config_folder() / "model") if complete(p)), None)


def fetch(folder=None, progress=lambda done, total: None, source=None, files=None) -> Path:
    """Download the model. A file is put in place only if its fingerprint is right."""
    folder, files, source = Path(folder or config_folder() / "model"), files or FILES, source or SOURCE
    folder.mkdir(parents=True, exist_ok=True)
    total, done = sum(size for size, _ in files.values()), 0
    for name, (size, digest) in files.items():
        target, part = folder / name, folder / f"{name}.{os.getpid()}.part"
        if target.is_file() and target.stat().st_size == size and _digest(target) == digest:
            done += size
            progress(done, total)
            continue
        seen, got = hashlib.sha256(), 0
        try:
            request = urllib.request.Request(source + name, headers={"User-Agent": "wholepaper"})
            with urllib.request.urlopen(request, timeout=60) as r, open(part, "wb") as f:
                while block := r.read(1 << 18):
                    got += len(block)
                    if got > size:
                        break
                    seen.update(block)
                    f.write(block)
                    progress(done + got, total)
            if got != size or seen.hexdigest() != digest:
                raise ModelError(f"{name} is not the expected file (wrong size or fingerprint), so it was not used")
            os.replace(part, target)
        except ModelError:
            raise
        except OSError as e:
            raise ModelError(f"could not download {name}: {getattr(e, 'reason', None) or e}") from e
        finally:
            part.unlink(missing_ok=True)
        done += size
    return folder


def _digest(path) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()
