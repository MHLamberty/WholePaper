"""The system's own dialogs for choosing files and folders, and for showing a file in its folder."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

HIDE = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}


class NoDialog(OSError):
    pass


def command(*arguments) -> list[str]:
    """Run another part of this program, also when it is packed as an app."""
    if getattr(sys, "frozen", False):
        return [sys.executable, *arguments]
    python = Path(sys.executable)
    if python.name.lower() == "pythonw.exe":              # it has no channels to talk through
        python = python.with_name("python.exe")
    alone = ["-I"] if sys.flags.isolated else ["-P"]      # never import a file that happens to lie in the current folder
    return [str(python), *alone, "-X", "utf8", "-m", "wholepaper.app.main", *arguments]


def choose(what: str, start: str = "") -> list[str]:
    """`what` is pdfs, folder or export. An empty list means the user cancelled."""
    if sys.platform == "darwin":
        return _mac(what, start)
    try:
        done = subprocess.run(command("--dialog", what, start), capture_output=True, timeout=1800, **HIDE)
        if done.returncode:
            raise NoDialog(done.stderr.decode("utf8", "replace")[-300:])
        return json.loads(done.stdout.decode("utf8"))
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        raise NoDialog(str(e)) from e


def _mac(what, start):
    where = ' default location (POSIX file (item 1 of argv))' if start and Path(start).is_dir() else ""
    if what == "pdfs":
        ask = f'choose file with prompt "Choose PDFs to convert" of type {{"com.adobe.pdf"}}{where} with multiple selections allowed'
    else:
        prompt = "Choose a folder of PDFs" if what == "folder" else "Choose where to save the EPUBs"
        ask = f'choose folder with prompt "{prompt}"{where}'
    script = ["on run argv", "activate", f"set chosen to ({ask})", "if class of chosen is not list then set chosen to {chosen}", 'set out to ""',
              "repeat with f in chosen", "set out to out & POSIX path of f & linefeed", "end repeat", "return out", "end run"]
    done = subprocess.run(["osascript", *[a for line in script for a in ("-e", line)], start], capture_output=True, timeout=1800)
    if done.returncode:
        if b"-128" in done.stderr:                  # the user pressed Cancel
            return []
        raise NoDialog(done.stderr.decode("utf8", "replace")[-300:])
    return [line for line in done.stdout.decode("utf8").splitlines() if line]


def dialog(what: str, start: str) -> int:
    """Runs in a process of its own, because the window toolkit wants one to itself."""
    import tkinter
    from tkinter import filedialog
    root = tkinter.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    options = dict(parent=root, initialdir=start if start and Path(start).is_dir() else None)
    if what == "pdfs":
        chosen = list(filedialog.askopenfilenames(title="Choose PDFs to convert", filetypes=[("PDF files", "*.pdf")], **options))
    else:
        one = filedialog.askdirectory(title="Choose a folder of PDFs" if what == "folder" else "Choose where to save the EPUBs", **options)
        chosen = [one] if one else []
    sys.stdout.buffer.write(json.dumps([os.path.normpath(c) for c in chosen]).encode())
    sys.stdout.buffer.flush()
    return 0


def show(path):
    """Open the folder with this file selected."""
    path = Path(path)
    if sys.platform == "win32":
        if path.is_dir():
            os.startfile(path)
        else:
            explorer = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "explorer.exe")       # a bare name could find another program
            subprocess.Popen(f'explorer /select,"{path}"', executable=explorer)                 # a Windows file name cannot contain a quote
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)] if path.is_dir() else ["open", "-R", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path if path.is_dir() else path.parent)])
