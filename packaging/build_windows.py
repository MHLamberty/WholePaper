"""Build the Windows app folder, a portable zip and the installer.

Run it on Windows with the Python that has WholePaper and its requirements installed:

    python packaging/build_windows.py --model path/to/model --out dist

The app folder holds a copy of this Python, so users need nothing else. The C# parts are compiled
with the compiler that every Windows has. Nothing is downloaded.
"""
from __future__ import annotations

import argparse
import compileall
import io
import re
import shutil
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
CSC = Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")
sys.path[:0] = [str(REPO / "src"), str(HERE)]
from common import collect_licences, everything, icon  # noqa: E402
from wholepaper import __version__  # noqa: E402
from wholepaper.model import FILES, complete  # noqa: E402

RUNTIME = ["python.exe", "pythonw.exe", "python3.dll", f"python{sys.version_info.major}{sys.version_info.minor}.dll",
           "vcruntime140.dll", "vcruntime140_1.dll", "LICENSE.txt"]
UNUSED = {"test", "tests", "idlelib", "ensurepip", "lib2to3", "turtledemo", "pydoc_data", "venv", "site-packages", "__pycache__"}
UNUSED_DLL = re.compile(r"_test|_ctypes_test|xxlimited|sqlite", re.I)


def compile_cs(source, out, work, *options):
    text = work / source.name
    text.write_text(source.read_text(encoding="utf8").replace("@VERSION@", __version__), encoding="utf8")
    subprocess.run([str(CSC), "/nologo", "/optimize", "/platform:x64", f"/win32icon:{work / 'icon.ico'}", f"/out:{out}", *options, str(text)], check=True)


def build(out: Path, model: Path | None):
    app, work = out / "WholePaper", out / "work"
    for folder in (app, work):
        if folder.exists():
            shutil.rmtree(folder)
    work.mkdir(parents=True)
    runtime, packages = app / "runtime", app / "runtime/Lib/site-packages"
    base = Path(sys.base_prefix)
    runtime.mkdir(parents=True)
    for name in RUNTIME:
        if (base / name).exists():
            shutil.copyfile(base / name, runtime / name)
    skip = lambda folder, names: [n for n in names if n in UNUSED or n.endswith((".pyc", ".pdb", ".sym")) or UNUSED_DLL.search(n)]
    for name in ("DLLs", "Lib", "tcl"):
        shutil.copytree(base / name, runtime / name, ignore=skip, copy_function=shutil.copyfile, dirs_exist_ok=True)

    third = everything()
    collect_licences(third, app / "licences")
    for dist in third.values():
        for f in dist.files or []:
            source = Path(dist.locate_file(f))
            parts = Path(f).parts
            if parts[0] == ".." or "__pycache__" in parts or "tests" in parts or source.suffix in (".pyi", ".pdb", ".lib") or not source.is_file():
                continue
            target = packages / f
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
    shutil.copytree(REPO / "src/wholepaper", packages / "wholepaper", ignore=skip)
    shutil.copyfile(REPO / "LICENSE", app / "LICENSE.txt")
    shutil.copyfile(REPO / "NOTICE", app / "NOTICE.txt")
    if model:
        if not complete(model):
            raise SystemExit(f"{model} does not hold the expected model files")
        (packages / "wholepaper/model").mkdir()
        for name in FILES:
            shutil.copyfile(model / name, packages / "wholepaper/model" / name)
    compileall.compile_dir(runtime / "Lib", quiet=2, workers=0, invalidation_mode=__import__("py_compile").PycInvalidationMode.UNCHECKED_HASH,
                           stripdir=str(runtime))
    icon(work / "icon.ico")
    compile_cs(HERE / "windows/Launcher.cs", app / "WholePaper.exe", work, "/target:winexe", "/define:WINDOW", "/r:System.Windows.Forms.dll")
    compile_cs(HERE / "windows/Launcher.cs", app / "wholepaper-cli.exe", work, "/target:exe")
    return app, work


def pack(app: Path, work: Path, out: Path):
    archive = out / f"WholePaper-{__version__}-windows-x64-portable.zip"
    files = sorted(f for f in app.rglob("*") if f.is_file())
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for f in files:
            z.write(f, "WholePaper/" + f.relative_to(app).as_posix())
    inner = work / "payload.zip"
    with zipfile.ZipFile(inner, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for f in files:
            z.write(f, f.relative_to(app).as_posix())
    setup = out / f"WholePaper-{__version__}-windows-x64-setup.exe"
    compile_cs(HERE / "windows/Setup.cs", work / "setup.exe", work, "/target:winexe", "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll",
               "/r:System.IO.Compression.dll", "/r:System.IO.Compression.FileSystem.dll")
    with open(setup, "wb") as f:
        f.write((work / "setup.exe").read_bytes())
        with open(inner, "rb") as z:
            shutil.copyfileobj(z, f, 1 << 20)
        f.write(struct.pack("<q", inner.stat().st_size) + b"WPSETUP1")
    return archive, setup


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--model", type=Path, help="folder with the layout model; without it the app offers to download it")
    a.add_argument("--out", type=Path, default=REPO / "dist")
    a.add_argument("--folder-only", action="store_true", help="stop after the app folder")
    o = a.parse_args()
    if sys.platform != "win32":
        raise SystemExit("This script runs on Windows. For macOS use packaging/build_macos.py.")
    app, work = build(o.out.resolve(), o.model)
    print(app, f"{sum(f.stat().st_size for f in app.rglob('*') if f.is_file()) / 1e6:.0f} MB", flush=True)
    if not o.folder_only:
        for f in pack(app, work, o.out.resolve()):
            print(f, f"{f.stat().st_size / 1e6:.0f} MB")
    shutil.rmtree(work)
