"""Build WholePaper.app and a .dmg. Run it on a Mac, with the packages from packaging/requirements.txt, reportlab and PyInstaller installed:

    python packaging/build_macos.py --model path/to/model --out dist

The result runs on the kind of Mac (Apple silicon or Intel) that built it.
"""
from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "src"), str(HERE)]
from common import collect_licences, everything, icon  # noqa: E402
from wholepaper import __version__  # noqa: E402
from wholepaper.model import complete  # noqa: E402


def build(out: Path, model: Path | None) -> Path:
    if model and not complete(model):
        raise SystemExit(f"{model} does not hold the expected model files")
    work = out / "work"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    icon(work / "icon.icns")
    collect_licences(everything(), work / "licences")
    arm = platform.machine() == "arm64"
    env = dict(os.environ, WHOLEPAPER_VERSION=__version__, WHOLEPAPER_ICON=str(work / "icon.icns"), WHOLEPAPER_LICENCES=str(work / "licences"),
               WHOLEPAPER_BUNDLE_MODEL=str(model.resolve()) if model else "", WHOLEPAPER_MACOS="14.0")      # the oldest that numpy, scipy and ONNX Runtime are built for
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--distpath", str(work / "dist"), "--workpath", str(work / "build"),
                    str(HERE / "macos/wholepaper.spec")], check=True, env=env)
    image = work / "image"
    image.mkdir()
    subprocess.run(["ditto", str(work / "dist/WholePaper.app"), str(image / "WholePaper.app")], check=True)      # keeps links and signatures
    os.symlink("/Applications", image / "Applications")
    dmg = out / f"WholePaper-{__version__}-macos-{'apple-silicon' if arm else 'intel'}.dmg"
    dmg.unlink(missing_ok=True)
    for k in range(5):                                   # "Resource busy" goes away by itself
        if not subprocess.run(["hdiutil", "create", "-ov", "-volname", "WholePaper", "-srcfolder", str(image), "-format", "UDZO", str(dmg)]).returncode:
            break
        time.sleep(10)
    return dmg


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--model", type=Path, help="folder with the layout model; without it the app offers to download it")
    a.add_argument("--out", type=Path, default=HERE.parent / "dist")
    o = a.parse_args()
    if sys.platform != "darwin":
        raise SystemExit("This script runs on a Mac. For Windows use packaging/build_windows.py.")
    dmg = build(o.out.resolve(), o.model)
    print(dmg, f"{dmg.stat().st_size / 1e6:.0f} MB")
