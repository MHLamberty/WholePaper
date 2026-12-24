"""Read a whole PDF, several pages at a time."""
from __future__ import annotations

import ctypes
import multiprocessing
import os
import subprocess
import sys
import threading
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

from .inventory import metadata, open_pdf, unlock
from .layout import Engine, single
from .pages import PageData, read_page

PER_JOB = 0.8e9      # memory that one helper process needs
PER_POINT = 60       # and more for each square point of the largest page
SPARE = 1.5e9        # memory left for other programs
_open = {}


def stop_with_parent():
    """End this process when the one that started it is gone, so a cancelled job leaves nothing running."""
    parent = multiprocessing.parent_process()
    if parent:
        threading.Thread(target=lambda: (parent.join(), os._exit(1)), daemon=True).start()


def _start(path, model, threads, password=None):
    stop_with_parent()
    unlock(path, password)
    _open["doc"], _open["engine"] = open_pdf(path), Engine(model, threads)


def _one(index) -> PageData:
    page = _open["doc"][index]
    try:
        return read_page(_open["doc"], index, single(_open["engine"].detect(page)))
    finally:
        page.close()


def free_memory() -> float | None:
    """Bytes that programs can still use, or None if the system does not say."""
    try:
        if sys.platform == "win32":
            class Status(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in "abcdefg"]
            s = Status(length=ctypes.sizeof(Status))
            return float(s.b) if ctypes.WinDLL("kernel32").GlobalMemoryStatusEx(ctypes.byref(s)) else None
        if sys.platform == "darwin":                  # macOS frees memory on demand, so count half of what is built in
            return float(subprocess.check_output(["/usr/sbin/sysctl", "-n", "hw.memsize"], timeout=5)) / 2
        with open("/proc/meminfo", encoding="ascii") as f:
            return next(float(line.split()[1]) * 1024 for line in f if line.startswith("MemAvailable"))
    except (OSError, ValueError, StopIteration, subprocess.SubprocessError):
        return None


def workers(pages, jobs=None, largest=0.0) -> tuple[int, int]:
    """How many pages to read at once, and threads for each. Leaves some of the computer free. `largest` is a page's area."""
    cores, memory = os.cpu_count() or 2, free_memory()
    room = 5 if memory is None else max(1, int((memory - SPARE) // (PER_JOB + PER_POINT * largest)))
    jobs = min(jobs or max(1, min(5, cores // 4, room)), pages)
    return jobs, max(1, min(4, cores // (2 * jobs)))


def read_pdf(path, model, jobs=None, pages=None, progress=lambda done, total, page=None: None, password=None):
    """[PageData], and the PDF's own title and author fields."""
    unlock(path, password)
    doc = open_pdf(path)
    numbers = list(range(len(doc)))[:pages]
    meta = metadata(doc)
    sizes = [doc.get_page_size(n) for n in numbers]
    jobs, threads = workers(len(numbers), jobs, max((w * h for w, h in sizes), default=0.0))
    out = []
    progress(0, len(numbers))
    if jobs == 1:
        _start(path, model, threads, password)
        for n in numbers:
            data = _one(n)
            out.append(data)
            progress(len(out), len(numbers), data)
        return out, meta
    context = multiprocessing.get_context("spawn")
    for at_once in (jobs, 1):
        try:
            with ProcessPoolExecutor(at_once, context, _start, (str(path), str(model), threads, password)) as pool:
                for data in pool.map(_one, numbers[len(out):]):
                    out.append(data)
                    progress(len(out), len(numbers), data)
            return out, meta
        except BrokenProcessPool:                     # often too little memory: go on with one page at a time
            if at_once == 1:
                raise
