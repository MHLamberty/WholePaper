"""Start the WholePaper window, or pass new files to the one that is already open."""
from __future__ import annotations

import hmac
import json
import multiprocessing
import os
import secrets
import shutil
import subprocess
import sys
import urllib.request
import webbrowser
from pathlib import Path

from ..paths import config_folder, move_to_safe_folder


def open_window(address):
    """A window of its own if Edge or Chrome is there, else a tab in the usual browser."""
    if sys.platform == "win32":
        roots = [os.environ.get(k) for k in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA")]
        for tail in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"):
            for root in filter(None, roots):
                if (Path(root) / tail).is_file():
                    subprocess.Popen([str(Path(root) / tail), f"--app={address}", "--window-size=1180,820"])
                    return
    elif sys.platform == "darwin":
        for name in ("Google Chrome", "Microsoft Edge"):
            if Path(f"/Applications/{name}.app").exists():
                subprocess.Popen(["open", "-na", name, "--args", f"--app={address}", "--window-size=1180,820"])
                return
    else:
        for name in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
            if shutil.which(name):
                subprocess.Popen([name, f"--app={address}", "--window-size=1180,820"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return
    webbrowser.open(address)


def pass_on(note: Path, files) -> bool:
    """Give the files to a window that is already open. The note may be left over from a crash, so ask for proof first."""
    try:
        running = json.loads(note.read_text(encoding="utf8"))
        place, question = f"http://{running['host']}{running['base']}", "/hello/" + secrets.token_urlsafe(16)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(place + question, timeout=5) as r:
            if not hmac.compare_digest(r.read(200), hmac.new(running["secret"].encode(), question.encode(), "sha256").hexdigest().encode()):
                return False
        request = urllib.request.Request(
            f"{place}/api/open", json.dumps(dict(paths=files)).encode(),
            {"Cookie": f"{running['cookie']}={running['secret']}", "X-WholePaper": "1", "Content-Type": "application/json"})
        with opener.open(request, timeout=600) as r:       # a big folder on a slow drive takes its time
            return r.status == 200
    except (OSError, ValueError, KeyError, TypeError):
        return False


def main(argv=None) -> int:
    multiprocessing.freeze_support()
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["--worker"]:
        from ..worker import main as work
        return work()
    if argv[:1] == ["--dialog"]:
        from .pick import dialog
        return dialog(argv[1], argv[2] if len(argv) > 2 else "")
    if sys.platform == "darwin" and getattr(sys, "frozen", False) and "--stay" not in argv:
        # macOS opens an app only once. This short-lived start makes every click reach us, so a closed window can be opened again.
        subprocess.Popen([sys.executable, "--stay", *argv], start_new_session=True, stdin=subprocess.DEVNULL)
        return 0
    files = [str(Path(a).absolute()) for a in argv if not a.startswith("--") and not a.startswith("-psn_")]
    move_to_safe_folder()
    folder = config_folder()
    folder.mkdir(parents=True, exist_ok=True)
    if sys.stderr is None:                             # no console: keep problems in a file that can be sent with a report
        sys.stderr = open(folder / "problems.log", "a", encoding="utf8", errors="replace")
        if sys.stderr.tell() > 1_000_000:
            sys.stderr.truncate(0)
    quiet = "--no-window" in argv                      # for tests: print the address instead of opening a window
    note = folder / "running.json"
    if pass_on(note, files):
        return 0

    from .jobs import Library
    from .server import Server
    library = Library()
    server = Server(library, (lambda address: None) if quiet else open_window)
    part = folder / f"running.{os.getpid()}.part"
    with open(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf8") as f:      # it holds the secret
        json.dump(dict(host=server.host, base=server.base, cookie=server.cookie, secret=server.secret), f)
    os.replace(part, note)
    for f in files:
        library.add_folder(f) if Path(f).is_dir() else library.add_path(f)
    if quiet and sys.stdout:
        print(server.address, flush=True)
    server.show_window()
    try:
        server.serve_forever(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        library.close()
        try:
            if json.loads(note.read_text(encoding="utf8"))["secret"] == server.secret:
                note.unlink()
        except (OSError, ValueError, KeyError):
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
