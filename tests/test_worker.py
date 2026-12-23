"""The process that converts one paper for the app."""
import json
import os
import subprocess
import sys

import pytest

HELPERS = '''
from wholepaper.worker import private_channels
if __name__ == "__main__":
    import multiprocessing
    from concurrent.futures import ProcessPoolExecutor
    request, out = private_channels()
    print("noise of a library")
    with ProcessPoolExecutor(2, multiprocessing.get_context("spawn")) as pool:
        out.write(str(sum(pool.map(abs, request["numbers"]))) + "\\n")
    out.flush()
'''


def start(code, tmp_path):
    (tmp_path / "job.py").write_text(code)
    return subprocess.Popen([sys.executable, str(tmp_path / "job.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            env=dict(os.environ, PYTHONPATH="src"))


def test_helpers_start_while_the_app_keeps_the_line_open(tmp_path):
    p = start(HELPERS, tmp_path)
    p.stdin.write(b'{"numbers": [-1, -2]}\n')
    p.stdin.flush()                                           # and not closed, as in the app
    try:
        p.wait(60)
        assert p.stdout.read() == b"3" + os.linesep.encode()[-1:] and b"noise" in p.stderr.read()
    finally:
        p.kill()


def test_ends_when_the_app_is_gone(tmp_path):
    p = start("from wholepaper.worker import private_channels\nprivate_channels()\nimport time; time.sleep(100)", tmp_path)
    p.stdin.write(b"{}\n")
    p.stdin.close()
    try:
        assert p.wait(60) == 3
    finally:
        p.kill()


@pytest.mark.parametrize("make, code", [(lambda f: None, "missing"), (lambda f: f.write_bytes(b"x"), "not_pdf")])
def test_problems_are_told_in_plain_words(tmp_path, make, code):
    make(tmp_path / "a.pdf")
    request = dict(do="convert", pdf=str(tmp_path / "a.pdf"), folder=str(tmp_path), model="", kinds=["standard"])
    p = start("from wholepaper.worker import main\nmain()", tmp_path)
    p.stdin.write(json.dumps(request).encode() + b"\n")
    p.stdin.flush()
    said = json.loads(p.stdout.readline())
    p.wait(60)
    assert said["event"] == "error" and said["code"] == code
