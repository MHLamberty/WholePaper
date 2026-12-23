"""The list of papers and the one conversion that runs at a time."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from ..convert import ENDING
from ..model import ModelError, fetch, find_model
from ..paths import epub_identifier, place, safe_name
from . import settings as choices
from .pick import HIDE, command

PATIENCE = 4            # seconds to wait for helpers to let go of their files
ENDINGS = [e.replace(".epub", tail) for e in ENDING.values() for tail in (".epub", ".UNVERIFIED.epub")]
IDLE = ("waiting", "done", "attention", "failed", "cancelled")


def worker_command() -> list[str]:
    return command("--worker")


@dataclass
class Job:
    id: int
    name: str                        # file name shown to the user
    path: Path                       # the PDF that is read
    added_by_path: bool              # False if the page sent the file, so its own folder is unknown
    folder: str = ""                 # subfolder kept from an added folder
    status: str = "waiting"          # waiting, queued, running, done, attention, failed, cancelled
    stage: str = ""
    done: int = 0
    total: int = 0
    strip: list = field(default_factory=list)
    title: str = ""
    authors: str = ""
    given_title: str = ""            # typed by the user
    given_authors: str = ""
    code: str = ""                   # reason of a failure
    message: str = ""
    kinds: dict = field(default_factory=dict)
    facts: dict = field(default_factory=dict)
    saved_to: str = ""
    seconds: float = 0
    password: str | None = None

    def view(self) -> dict:
        out = {k: v for k, v in self.__dict__.items() if k not in ("password", "path")}
        return out | dict(path=str(self.path) if self.added_by_path else "")


class Library:
    def __init__(self, settings=None):
        self.lock = threading.RLock()
        self.changed = threading.Condition(self.lock)
        self.version = 0
        self.jobs: dict[int, Job] = {}
        self.next = 1
        self.settings = settings or choices.load()
        _remove_left_over()
        self.temp = Path(tempfile.mkdtemp(prefix="wholepaper-"))
        self.in_use = _hold(self.temp / "in-use")
        self.drafts = uuid.uuid4().hex                   # part of the names of unfinished books, so that only our own are removed
        self.process = None              # the running conversion
        self.current = 0
        self.closed = False
        self.model = dict(state="ready" if find_model() else "missing", done=0, total=0, message="")
        self.drawing: dict[int, subprocess.Popen] = {}
        threading.Thread(target=self._run, daemon=True).start()

    # What the page sees -------------------------------------------------------------------------------------------

    def touch(self):
        with self.lock:
            self.version += 1
            self.changed.notify_all()

    def view(self) -> dict:
        with self.lock:
            return dict(version=self.version, settings=self.settings, model=self.model, jobs=[j.view() for j in self.jobs.values()])

    def wait(self, version, seconds) -> bool:
        """True as soon as something changed after `version`."""
        with self.lock:
            return self.changed.wait_for(lambda: self.version != version or self.closed, seconds)

    def busy(self) -> bool:
        with self.lock:
            return self.model["state"] == "fetching" or any(j.status in ("queued", "running") for j in self.jobs.values())

    # Adding papers ------------------------------------------------------------------------------------------------

    def add_path(self, path, folder="") -> Job | None:
        path = Path(path)
        with self.lock:
            if any(j.added_by_path and os.path.normcase(j.path) == os.path.normcase(path) for j in self.jobs.values()):
                return None
            return self._add(Job(0, path.name, path, True, folder))

    def add_folder(self, folder) -> int:
        """Every PDF inside, keeping the subfolders for the export."""
        folder, count = Path(folder), 0
        for place, inside, names in os.walk(folder):
            inside[:] = sorted(d for d in inside if not d.startswith((".", "$")))
            for name in sorted(names):
                if name.lower().endswith(".pdf") and not name.startswith("."):
                    sub = Path(place).relative_to(folder)
                    keep = Path(safe_name(folder.name, "papers"), *[safe_name(p) for p in sub.parts])
                    count += self.add_path(Path(place) / name, str(keep)) is not None
        return count

    def add_stream(self, name, folder, read) -> Job:
        """A file sent by the page. `read` returns the next block, or nothing at the end."""
        name = Path(str(name).replace("\\", "/")).name or "paper.pdf"
        parts = [safe_name(p) for p in str(folder).replace("\\", "/").split("/") if p not in ("", ".", "..")]
        with self.lock:
            place = self.temp / str(self.next)
            number, self.next = self.next, self.next + 1
        place.mkdir()
        path = place / (safe_name(Path(name).stem) + ".pdf")
        try:
            with open(path, "wb") as f:
                while block := read():
                    f.write(block)
        except BaseException:
            shutil.rmtree(place, ignore_errors=True)
            raise
        return self._add(Job(number, name, path, False, str(Path(*parts)) if parts else ""))

    def _add(self, job) -> Job:
        with self.lock:
            if not job.id:
                job.id, self.next = self.next, self.next + 1
            self.jobs[job.id] = job
            self.touch()
        return job

    # Actions ------------------------------------------------------------------------------------------------------

    def start(self, ids=None):
        """Queue the waiting papers, or these ones again."""
        with self.lock:
            for j in self.jobs.values():
                if (ids is None and j.status == "waiting") or (ids is not None and j.id in ids and j.status in IDLE):
                    j.status, j.stage, j.done, j.total, j.strip, j.code, j.message, j.kinds, j.facts = "queued", "", 0, 0, [], "", "", {}, {}
            self.touch()

    def cancel(self, job_id=None):
        with self.lock:
            for j in self.jobs.values():
                if job_id in (None, j.id):
                    if j.status == "queued":
                        j.status = "waiting"
                    elif j.status == "running":
                        j.status = "cancelled"
                        if self.process and self.current == j.id:
                            self.process.kill()           # its helpers stop by themselves
            self.touch()

    def remove(self, job_id):
        with self.lock:
            self.cancel(job_id)
            job = self.jobs.pop(job_id, None)
            drawing = self.drawing.pop(job_id, None)
            self.touch()
        if drawing:
            drawing.kill()
        if job:
            shutil.rmtree(self.temp / str(job_id), ignore_errors=True)
            shutil.rmtree(self.temp / f"pages{job_id}", ignore_errors=True)

    def edit(self, job_id, **changes):
        with self.lock:
            job = self.jobs[job_id]
            for key in ("given_title", "given_authors"):
                if key in changes:
                    setattr(job, key, " ".join(str(changes[key]).split())[:500])
            if changes.get("password"):
                job.password = str(changes["password"])
            self.touch()

    def choose(self, new):
        with self.lock:
            self.settings = choices.clean(new, self.settings)
            choices.save(self.settings)
            self.touch()

    def copy(self, job_id, folder, kind=None) -> int:
        """Copy the finished books, or one kind, to another folder, such as a memory card. Other books there are left alone."""
        folder = Path(folder)
        with self.lock:
            files = [Path(k["path"]) for name, k in self.jobs[job_id].kinds.items() if k["path"] and kind in (None, name)]
        if not folder.is_dir():
            raise OSError("That folder is no longer there. Is the card or e-reader still connected?")
        for f in files:
            if folder.resolve() == f.parent.resolve():
                continue
            ending = next(e for e in sorted(ENDINGS, key=len, reverse=True) if f.name.endswith(e))
            draft = folder / f".wholepaper-{uuid.uuid4().hex}.part"
            try:
                shutil.copyfile(f, draft)
                os.replace(draft, place(folder, f.name[:-len(ending)], ending, epub_identifier(f) or "none"))
            finally:
                draft.unlink(missing_ok=True)
        return len(files)

    def draw(self, job_id) -> Path:
        """The folder that fills with pictures of the PDF's pages."""
        with self.lock:
            job, folder = self.jobs[job_id], self.temp / f"pages{job_id}"
            if job_id not in self.drawing:
                folder.mkdir(exist_ok=True)
                p = self.drawing[job_id] = self._spawn(dict(do="pages", pdf=str(job.path), folder=str(folder), password=job.password))
                threading.Thread(target=lambda: (p.stdout.read(), p.wait()), daemon=True).start()
        return folder

    def fetch_model(self):
        with self.lock:
            if self.model["state"] in ("ready", "fetching"):
                return
            self.model.update(state="fetching", done=0, message="")
        self.touch()

        def show(done, total):
            if done - self.model["done"] > total / 200 or done == total:
                self.model.update(done=done, total=total)
                self.touch()

        def run():
            try:
                fetch(progress=show)
                self.model.update(state="ready")
            except (ModelError, OSError) as e:
                self.model.update(state="missing", message=str(e))
            self.touch()
        threading.Thread(target=run, daemon=True).start()

    # The queue ----------------------------------------------------------------------------------------------------

    def _spawn(self, request):
        env = dict(os.environ, PYTHONIOENCODING="utf8", WHOLEPAPER_DRAFTS=self.drafts)
        p = subprocess.Popen(worker_command(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, **HIDE)
        p.stdin.write((json.dumps(request) + "\n").encode())
        p.stdin.flush()
        return p

    def export_folder(self, job) -> Path:
        if self.settings["beside"] and job.added_by_path:
            return job.path.parent
        return Path(self.settings["export"], job.folder)

    def _run(self):
        while True:
            with self.lock:
                self.changed.wait_for(lambda: self.closed or self._next() and self.model["state"] == "ready")
                if self.closed:
                    return
                job, s = self._next(), self.settings
                job.status, job.stage, self.current, job.saved_to = "running", "opening", job.id, str(self.export_folder(job))
                folder = self.export_folder(job)
                request = dict(do="convert", pdf=str(job.path), folder=str(folder), model=str(find_model()), kinds=s["kinds"], greek=s["greek"],
                               language=s["language"], name_by=s["name_by"], allow_unverified=s["keep_unverified"], title=job.given_title,
                               authors=job.given_authors, password=job.password)
                began = time.monotonic()
                try:
                    self.process = self._spawn(request)
                except OSError as e:
                    job.status, job.message = "failed", f"The converter could not start: {e}"
                    self.touch()
                    continue
                self.touch()
            finished = False
            for line in self.process.stdout:
                try:
                    finished = self._hear(job, json.loads(line)) or finished
                except (ValueError, KeyError):
                    continue
            self.process.wait()
            with self.lock:
                job.seconds, self.process, self.current = round(time.monotonic() - began, 1), None, 0
                if job.status == "running" and not finished:
                    job.status, job.code = "failed", "crashed"
                    job.message = "The converter stopped unexpectedly. The PDF may be damaged, or the computer ran out of memory."
                if job.status == "cancelled":
                    _sweep(folder, self.drafts)
                self.touch()

    def _next(self):
        return next((j for j in self.jobs.values() if j.status == "queued"), None)

    def _hear(self, job, m) -> bool:
        with self.lock:
            if job.status != "running":
                return True
            if m["event"] == "progress":
                job.stage, job.done = m["stage"], m["done"]
                if m["stage"] == "reading":                  # later stages count books, not pages
                    job.total = m["total"]
                if m.get("page"):
                    job.strip.append(m["page"])
            elif m["event"] == "error":
                job.status, job.code, job.message = "failed", m["code"], m["message"]
                if m.get("trace"):
                    print(f"{job.name}\n{m['trace']}", file=sys.stderr, flush=True)
            elif m["event"] == "done":
                job.title, job.authors, job.strip, job.kinds = m["title"], m["authors"], m["strip"], m["kinds"]
                job.facts = {k: m[k] for k in ("pictures", "words_as_pictures", "hidden", "unstyled")}
                job.status = "done" if m["ok"] else "attention"
            self.touch()
            return m["event"] in ("error", "done")

    def close(self):
        with self.lock:
            self.closed = True
            running = [self.process, *self.drawing.values()]
            self.changed.notify_all()
        for p in running:
            if p and p.poll() is None:
                p.kill()
                p.wait()
        end = time.monotonic() + PATIENCE
        while not (gone := _empty(self.temp)) and time.monotonic() < end:      # helpers may hold a file for a moment
            time.sleep(0.1)
        self.in_use.close()
        if gone:
            for _ in range(20):                           # another window may be looking at it right now
                shutil.rmtree(self.temp, ignore_errors=True)
                if not self.temp.exists():
                    break
                time.sleep(0.05)


def _hold(path):
    """An open file that shows other windows that this folder is in use. It is let go when the program ends, also in a crash."""
    if os.name != "posix":
        return open(path, "w")
    import fcntl
    f = open(f"{path}.new", "w")                         # locked before it gets its name, so nobody can come in between
    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    os.rename(f"{path}.new", path)
    return f


def _empty(folder) -> bool:
    """Remove everything but the mark, which stays until the rest is gone."""
    for p in folder.iterdir():
        if p.name != "in-use":
            if p.is_dir() and not p.is_symlink():
                shutil.rmtree(p, ignore_errors=True)
            else:
                try:
                    p.unlink()
                except OSError:
                    pass
    return all(p.name == "in-use" for p in folder.iterdir())


def _remove_left_over():
    """Copies of dropped PDFs stay behind if the program crashed."""
    for folder in Path(tempfile.gettempdir()).glob("wholepaper-*"):
        mark = folder / "in-use"
        try:
            if folder.is_symlink() or not mark.is_file() or os.name == "posix" and folder.stat().st_uid != os.getuid():
                continue
            if os.name == "posix":
                import fcntl
                with open(mark, "w") as f:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            else:
                os.replace(mark, folder / "left")            # Windows refuses this while the file is open
                os.replace(folder / "left", mark)
            if _empty(folder):
                shutil.rmtree(folder, ignore_errors=True)
        except OSError:
            continue


def _sweep(folder, drafts):
    """Remove the unfinished file of a cancelled job."""
    try:
        for f in Path(folder).glob(f".wholepaper-{drafts}-*.part"):
            f.unlink(missing_ok=True)
    except OSError:
        pass
