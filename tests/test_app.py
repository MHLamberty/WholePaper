"""The window's server: who may talk to it, what it accepts, and how papers move through the list."""
import http.client
import json
import sys
import textwrap
import threading
import time
import zipfile

import pytest

from wholepaper.app import jobs, main, pick, server, settings

WORKER = textwrap.dedent('''
    import json, sys, time
    r = json.loads(sys.stdin.readline())
    say = lambda **m: print(json.dumps(m), flush=True)
    if r["do"] == "pages":
        open(r["folder"] + "/1.png", "wb").write(b"PNG"); sys.exit()
    name = open(r["pdf"]).read()
    say(event="progress", stage="reading", done=1, total=2, page=dict(n=1, state="text", why="", share=0))
    if name == "slow": time.sleep(60)
    if name == "crash": sys.exit(5)
    if name == "locked" and r["password"] != "yes": say(event="error", code="password", message="This PDF needs a password."); sys.exit(1)
    import os, zipfile
    os.makedirs(r["folder"], exist_ok=True)
    path = os.path.join(r["folder"], "made.epub")
    with zipfile.ZipFile(path, "w") as z: z.writestr("OEBPS/part001.xhtml", "<p/>")
    say(event="done", ok=name != "bad", title=r["title"] or "T", authors="", strip=[], pictures=0, words_as_pictures=0, hidden=0, unstyled=0,
        kinds={"standard": dict(characters=1, as_text=1, pictures=0, problems=[], path=path, size=1)})
''')


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("WHOLEPAPER_HOME", str(tmp_path / "home"))
    monkeypatch.chdir(".")                          # the program moves to a safe folder; go back afterwards
    monkeypatch.setattr(jobs, "find_model", lambda *a: tmp_path)
    monkeypatch.setattr(jobs, "worker_command", lambda: [sys.executable, "-I", "-S", "-c", WORKER])
    library = jobs.Library(dict(settings.DEFAULTS, export=str(tmp_path / "out")))
    s = server.Server(library)
    threading.Thread(target=s.serve_forever, args=(0.05,), daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()
    library.close()
    assert not library.temp.exists()


def ask(s, method, path, body=None, inside=True, **headers):
    base = {"Host": s.host, "Cookie": f"{s.cookie}={s.secret}", "X-WholePaper": "1"}
    base.update({k.replace("_", "-"): v for k, v in headers.items()})
    c = http.client.HTTPConnection(*s.server_address, timeout=20)
    data = json.dumps(body).encode() if isinstance(body, dict) else body
    c.putrequest(method, (s.base if inside else "") + path, skip_host=True, skip_accept_encoding=True)
    for k, v in base.items():
        if v is not None:
            c.putheader(k, v)
    if method == "POST" and "Content-Length" not in base:
        c.putheader("Content-Length", str(len(data or b"")))
    c.endheaders(data)
    r = c.getresponse()
    out = r.status, r.read(), dict(r.getheaders())
    c.close()
    return out


def paper(folder, name, text="fine"):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(text)
    return folder / name


def until(s, number, *wanted):
    end = time.monotonic() + 30
    while time.monotonic() < end:
        job = s.library.jobs[number]
        if job.status in wanted:
            return job
        time.sleep(0.05)
    raise AssertionError(f"still {s.library.jobs[number].status}")


# Who may talk to it ------------------------------------------------------------------------------------------------

def test_the_secret_opens_the_page_once_and_becomes_a_cookie(app):
    status, _, headers = ask(app, "GET", app.address.split(app.base)[1], Cookie=None)
    assert status == 303 and headers["Location"] == app.base + "/" and "HttpOnly" in headers["Set-Cookie"] and "SameSite=Strict" in headers["Set-Cookie"]
    status, body, headers = ask(app, "GET", "/")
    assert status == 200 and b"WholePaper" in body and "default-src 'none'" in headers["Content-Security-Policy"]


@pytest.mark.parametrize("path", ["/", "/?key=wrong", "/?key=%FF", "/api/state", "/api/events", "/book/1/x4/OEBPS/a", "/app.js"])
def test_strangers_are_refused(app, path):
    assert ask(app, "GET", path, Cookie=None)[0] == 403
    assert ask(app, "GET", path, Cookie=f"{app.cookie}=wrong")[0] == 403


@pytest.mark.parametrize("headers", [dict(Host="evil.example"), dict(Host="localhost:80"), dict(Host=None), dict(Origin="http://evil.example"),
                                     dict(Origin="null"), dict(Sec_Fetch_Site="cross-site"), dict(Sec_Fetch_Site="same-site"), dict(X_WholePaper=None)])
def test_other_sites_cannot_act(app, headers):
    assert ask(app, "POST", "/api/settings", dict(greek=True), **headers)[0] == 403
    assert app.library.settings["greek"] is False


def test_only_this_computer(app):
    assert app.server_address[0] == "127.0.0.1"


# What it accepts ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["../../evil.pdf", "..\\..\\evil.pdf", "C:\\Windows\\evil.pdf", "/etc/evil.pdf", "evil\x00.pdf", "con.pdf"])
def test_sent_files_stay_in_the_private_folder(app, name):
    from urllib.parse import urlencode
    status, body, _ = ask(app, "POST", "/api/add?" + urlencode(dict(name=name, folder="../../up/..\\x")), b"%PDF-")
    job = app.library.jobs[json.loads(body)["id"]]
    assert status == 200 and app.library.temp in job.path.resolve().parents or job.path.parent.parent == app.library.temp
    assert job.path.read_bytes() == b"%PDF-" and ".." not in job.folder


@pytest.mark.parametrize("length, code", [("0", 413), ("-5", 413), ("99999999999", 413), ("x", 411)])
def test_sizes_are_checked_before_reading(app, length, code):
    assert ask(app, "POST", "/api/add?name=a.pdf", b"", Content_Length=length)[0] == code
    assert app.library.jobs == {}


@pytest.mark.parametrize("path, body, code", [("/api/settings", b"{", 400), ("/api/settings", b"[]", 400), ("/api/nothing", b"{}", 404),
                                              ("/api/jobs/99/start", b"{}", 404), ("/api/jobs/x/start", b"{}", 404), ("/api/choose", b"{}", 404),
                                              ("/api/settings", b'{"kinds": 5}', 404), ("/api/settings", b" " * 70000, 413)])
def test_damaged_requests(app, path, body, code):
    status, said, _ = ask(app, "POST", path, body)
    assert status == code and json.loads(said)["error"]
    assert ask(app, "GET", "/api/state")[0] == 200


def test_books_are_shown_without_scripts_and_nothing_else_is_served(app, tmp_path):
    app.library.add_path(paper(tmp_path, "a.pdf"))
    app.library.start()
    until(app, 1, "done")
    status, _, headers = ask(app, "GET", "/book/1/standard/OEBPS/part001.xhtml")
    rules = headers["Content-Security-Policy"]
    assert status == 200 and "sandbox" in rules and "allow-scripts" not in rules and "script-src" not in rules and "default-src 'none'" in rules
    for path in ("/book/1/standard/../../../a.pdf", "/book/1/standard/%2e%2e/%2e%2e/a.pdf", "/book/1/x4/OEBPS/part001.xhtml", "/book/2/standard/a",
                 "/api/jobs/1/epub/x4", "/api/jobs/1/pages/../../x", "/api/jobs/1/pages/0", "/static/app.js", "/../server.py"):
        assert ask(app, "GET", path)[0] == 404, path


# How papers move through the list ------------------------------------------------------------------------------------

def test_folder_keeps_its_subfolders(app, tmp_path):
    for name in ("top.pdf", "week 1/A.PDF", "week 1/deep/b.pdf", "week 1/notes.txt", ".hidden/c.pdf", "week 1/._a.pdf"):
        paper((tmp_path / "Lessons" / name).parent, (tmp_path / "Lessons" / name).name)
    assert app.library.add_folder(tmp_path / "Lessons") == 3
    assert app.library.add_folder(tmp_path / "Lessons") == 0                   # not twice
    assert [j.folder.replace("\\", "/") for j in app.library.jobs.values()] == ["Lessons", "Lessons/week 1", "Lessons/week 1/deep"]
    app.library.start()
    assert until(app, 3, "done").saved_to == str(tmp_path / "out/Lessons/week 1/deep")


def test_results_and_failures(app, tmp_path):
    for k, text in enumerate(("fine", "bad", "crash", "locked")):
        app.library.add_path(paper(tmp_path, f"{k}.pdf", text))
    app.library.start()
    assert until(app, 1, "done").kinds["standard"]["path"]
    assert until(app, 2, "attention")
    assert until(app, 3, "failed").code == "crashed"
    assert until(app, 4, "failed").code == "password"
    ask(app, "POST", "/api/jobs/4/start", dict(password="yes", given_title="  My \n title "))
    assert until(app, 4, "done").title == "My title"
    assert "yes" not in json.dumps(app.state()["jobs"][3]).replace("Bytes", "")      # the password is never sent back


def test_stop_and_go_on(app, tmp_path):
    for k, text in enumerate(("slow", "fine")):
        app.library.add_path(paper(tmp_path, f"{k}.pdf", text))
    app.library.start()
    until(app, 1, "running")
    began = time.monotonic()
    ask(app, "POST", "/api/jobs/1/cancel", {})
    until(app, 2, "done")
    assert app.library.jobs[1].status == "cancelled" and time.monotonic() - began < 25
    app.library.start([1])
    until(app, 1, "running")
    ask(app, "POST", "/api/jobs/1/remove", {})
    assert 1 not in app.library.jobs


def test_beside_the_pdf_and_copies(app, tmp_path, monkeypatch):
    app.library.choose(dict(beside=True))
    app.library.add_path(paper(tmp_path / "here", "a.pdf"))
    app.library.start()
    assert until(app, 1, "done").saved_to == str(tmp_path / "here")
    (tmp_path / "card").mkdir()
    monkeypatch.setattr(pick, "choose", lambda what, start="": [str(tmp_path / "card")])
    assert json.loads(ask(app, "POST", "/api/jobs/1/copy", {})[1])["copied"] == 1
    assert zipfile.is_zipfile(tmp_path / "card" / "made.epub")


def test_changes_reach_the_page(app, tmp_path):
    c = http.client.HTTPConnection(*app.server_address, timeout=20)
    c.request("GET", app.base + "/api/events", headers={"Cookie": f"{app.cookie}={app.secret}"})
    r = c.getresponse()
    first = json.loads(r.fp.readline().removeprefix(b"data: "))
    assert first["jobs"] == [] and app.windows == 1
    app.library.add_path(paper(tmp_path, "<img src=x onerror=alert(1)>.pdf" if sys.platform != "win32" else "a&b.pdf"))
    r.fp.readline()
    assert len(json.loads(r.fp.readline().removeprefix(b"data: "))["jobs"]) == 1
    c.close()


def test_choices_are_checked_and_remembered(app, tmp_path):
    for bad in (dict(kinds=[]), dict(export="relative/folder"), dict(export=""), dict(language="en\"><script>")):
        assert ask(app, "POST", "/api/settings", bad)[0] == 400
    assert ask(app, "POST", "/api/settings", dict(kinds=["x4", "junk"], export=str(tmp_path / "new"), name_by="title"))[0] == 200
    again = settings.load()
    assert again["kinds"] == ["x4"] and again["export"] == str(tmp_path / "new") and again["name_by"] == "title"
    (tmp_path / "home/settings.json").write_text("{damaged")
    assert settings.load()["kinds"] == ["standard"]


def test_ends_after_its_window_is_closed(app):
    app.patience, app.alone_since = 0.2, time.monotonic()
    done = []
    app.finish = lambda: done.append(1)
    time.sleep(1)
    assert done
    app.windows = 1
    done.clear()
    time.sleep(0.4)
    assert not done


def test_second_start_hands_over_its_files(app, tmp_path):
    note = tmp_path / "running.json"
    note.write_text(json.dumps(dict(host=app.host, base=app.base, cookie=app.cookie, secret=app.secret)))
    opened = []
    app.open_window = opened.append
    assert main.pass_on(note, [str(paper(tmp_path, "a.pdf"))])
    assert len(app.library.jobs) == 1 and opened[0].startswith(f"http://{app.host}{app.base}/?key=")
    note.write_text(json.dumps(dict(host="127.0.0.1:9", cookie="a", secret="b")))
    assert not main.pass_on(note, []) and not main.pass_on(tmp_path / "none", [])


def test_every_click_on_a_mac_reaches_the_app(monkeypatch):
    from wholepaper.app import main
    started = []
    import multiprocessing.spawn                       # noqa: F401  loaded while pretending, it could start no helpers in later tests
    monkeypatch.setattr(main.sys, "platform", "darwin")
    monkeypatch.setattr(main.sys, "frozen", True, raising=False)
    monkeypatch.setattr(main.subprocess, "Popen", lambda command, **k: started.append(command))
    assert main.main(["a.pdf"]) == 0
    assert started == [[main.sys.executable, "--stay", "a.pdf"]]


# Findings of the security review ------------------------------------------------------------------------------------

def test_the_key_in_the_address_works_once_and_is_not_the_cookie(app):
    path = app.address.split(app.base)[1]
    assert app.secret not in path
    assert ask(app, "GET", path, Cookie=None)[0] == 303
    assert ask(app, "GET", path, Cookie=None)[0] == 403


def test_an_old_key_is_refused(app, monkeypatch):
    path = app.address.split(app.base)[1]
    later = time.monotonic() + 3600
    monkeypatch.setattr(server.time, "monotonic", lambda: later)
    assert ask(app, "GET", path, Cookie=None)[0] == 403


def test_the_cookie_is_not_sent_to_other_servers_on_this_computer(app):
    headers = ask(app, "GET", app.address.split(app.base)[1], Cookie=None)[2]
    assert len(app.base) > 20 and f"Path={app.base}/" in headers["Set-Cookie"]
    assert ask(app, "GET", "/api/state", inside=False)[0] == 403


def test_a_strange_cookie_of_another_program_does_not_lock_the_user_out(app):
    assert ask(app, "GET", "/api/state", Cookie=f'prefs={{"a":1}}; {app.cookie}={app.secret}')[0] == 200


def test_files_go_only_to_a_window_that_knows_the_secret(app, tmp_path):
    note = tmp_path / "note.json"
    right = dict(host=app.host, base=app.base, cookie=app.cookie, secret=app.secret)
    note.write_text(json.dumps(right | dict(secret="stale")))
    assert main.pass_on(note, [str(tmp_path / "a.pdf")]) is False
    assert not app.library.jobs
    note.write_text(json.dumps(right))
    assert main.pass_on(note, [str(tmp_path / "a.pdf")]) is True


def test_a_copy_never_replaces_another_book(app, tmp_path):
    paper(tmp_path, "a.pdf")
    job = app.library.add_path(tmp_path / "a.pdf")
    app.library.start()
    until(app, job.id, "done")
    card = tmp_path / "card"
    card.mkdir()
    (card / "made.epub").write_bytes(b"another book")
    assert app.library.copy(job.id, card) == 1
    assert (card / "made.epub").read_bytes() == b"another book"
    assert (card / "made (2).epub").exists() and len(list(card.iterdir())) == 2


def test_a_copy_to_a_card_that_was_taken_out(app, tmp_path):
    paper(tmp_path, "a.pdf")
    job = app.library.add_path(tmp_path / "a.pdf")
    app.library.start()
    until(app, job.id, "done")
    with pytest.raises(OSError, match="no longer there"):
        app.library.copy(job.id, tmp_path / "card")
    assert not (tmp_path / "card").exists()


def test_workers_do_not_import_files_from_the_current_folder(tmp_path):
    import subprocess
    (tmp_path / "json.py").write_text("print('PLANTED')")
    command = pick.command("--worker")
    done = subprocess.run(command, input=b"{}\n", capture_output=True, cwd=tmp_path, timeout=60)
    assert b"PLANTED" not in done.stdout


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_only_the_real_explorer_is_started(tmp_path, monkeypatch):
    started = []
    monkeypatch.setattr(pick.subprocess, "Popen", lambda command, **k: started.append((command, k)))
    pick.show(tmp_path / "a.epub")
    command, options = started[0]
    assert options["executable"].lower().endswith("windows\\explorer.exe") and str(tmp_path / "a.epub") in command


def test_files_of_a_crashed_run_are_removed_and_those_of_another_window_are_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(jobs.tempfile, "tempdir", str(tmp_path))
    crashed = tmp_path / "wholepaper-old"
    crashed.mkdir()
    (crashed / "in-use").write_text("")
    (crashed / "private.pdf").write_text("x")
    stranger = tmp_path / "wholepaper-notes"
    stranger.mkdir()
    one = jobs.Library(dict(settings.DEFAULTS, export=str(tmp_path)))
    two = jobs.Library(dict(settings.DEFAULTS, export=str(tmp_path)))
    try:
        assert not crashed.exists() and stranger.exists() and one.temp.exists()
    finally:
        one.close()
        two.close()
    assert not one.temp.exists() and not two.temp.exists()


# Findings of the interface review -------------------------------------------------------------------------------------

def test_a_path_that_cannot_be_found_is_shown_not_dropped(app, tmp_path):
    note = tmp_path / "home" / "running.json"
    note.parent.mkdir(exist_ok=True)
    note.write_text(json.dumps(dict(host=app.host, base=app.base, cookie=app.cookie, secret=app.secret)))
    assert main.main([str(tmp_path / "gone.pdf")]) == 0
    assert [j.name for j in app.library.jobs.values()] == ["gone.pdf"]


def test_the_number_of_pages_is_not_mixed_up_with_the_number_of_books(app, tmp_path):
    job = app.library.add_path(tmp_path / "a.pdf")
    job.status = "running"
    app.library._hear(job, dict(event="progress", stage="reading", done=1, total=1, page=dict(n=1, state="text")))
    app.library._hear(job, dict(event="progress", stage="writing", done=0, total=2))
    assert job.total == 1


def test_clear_finished_keeps_the_papers_that_need_a_look(app, tmp_path):
    for name, status in (("a.pdf", "done"), ("b.pdf", "failed"), ("c.pdf", "attention"), ("d.pdf", "cancelled")):
        app.library.add_path(tmp_path / name).status = status
    ask(app, "POST", "/api/clear", {})
    assert [j.name for j in app.library.jobs.values()] == ["b.pdf", "c.pdf", "d.pdf"]


def test_one_kind_can_be_copied(app, tmp_path):
    job = app.library.add_path(tmp_path / "a.pdf")
    (tmp_path / "card").mkdir()
    for kind in ("standard", "x4"):
        (tmp_path / f"{kind}.epub").write_text(kind)
        job.kinds[kind] = dict(path=str(tmp_path / f"{kind}.epub"))
    assert app.library.copy(job.id, tmp_path / "card", "x4") == 1
    assert [f.name for f in (tmp_path / "card").iterdir()] == ["x4.epub"]


@pytest.mark.parametrize("code, fine", [("en", True), ("pt-BR", True), ("zh-Hant", True), ("English", False), ("Klingon", False), ("e", False), ("en-", False)])
def test_language_codes(code, fine):
    if fine:
        assert settings.clean(dict(language=code), dict(settings.DEFAULTS))["language"] == code
    else:
        with pytest.raises(ValueError, match="language"):
            settings.clean(dict(language=code), dict(settings.DEFAULTS))


# Findings of the second security review -----------------------------------------------------------------------------

def test_closing_waits_until_the_copies_are_gone(tmp_path, monkeypatch):
    lib = jobs.Library(dict(settings.DEFAULTS, export=str(tmp_path)))
    f = open(lib.temp / "private.pdf", "w")
    threading.Timer(0.7, f.close).start()                 # a helper that needs a moment to end
    lib.close()
    assert not lib.temp.exists()


def test_copies_that_could_not_be_removed_are_removed_at_the_next_start(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs.tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(jobs, "PATIENCE", 0.2)
    lib = jobs.Library(dict(settings.DEFAULTS, export=str(tmp_path)))
    real = jobs.shutil.rmtree
    (lib.temp / "private.pdf").write_text("x")
    monkeypatch.setattr(jobs, "_empty", lambda folder: False)
    lib.close()
    assert (lib.temp / "in-use").exists()                 # so the next start knows the folder
    monkeypatch.undo()
    monkeypatch.setattr(jobs.tempfile, "tempdir", str(tmp_path))
    jobs._remove_left_over()
    assert not lib.temp.exists() and real is jobs.shutil.rmtree


def test_a_window_opened_again_gets_time_to_connect(app):
    app.patience = 0.2
    time.sleep(0.5)
    app.show_window()
    time.sleep(0.6)
    assert ask(app, "GET", "/api/state")[0] == 200


def test_a_big_folder_is_handed_over_only_once(app, tmp_path, monkeypatch):
    note = tmp_path / "note.json"
    note.write_text(json.dumps(dict(host=app.host, base=app.base, cookie=app.cookie, secret=app.secret)))
    monkeypatch.setattr(app.library, "add_folder", lambda p: time.sleep(6))
    assert main.pass_on(note, [str(tmp_path)]) is True


def test_a_stopped_paper_does_not_remove_the_draft_of_another_program(app, tmp_path):
    (tmp_path / "a.pdf").write_text("slow")
    job = app.library.add_path(tmp_path / "a.pdf")
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / ".wholepaper-other.part").write_text("x")
    app.library.start()
    until(app, job.id, "running")
    app.library.cancel(job.id)
    time.sleep(0.5)
    assert (tmp_path / "out" / ".wholepaper-other.part").exists()
