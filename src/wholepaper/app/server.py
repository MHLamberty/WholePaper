"""Serves the window to this computer only.

Safety: it listens on 127.0.0.1, every request needs a secret made at start, requests from other
sites and other host names are refused, and a book is shown without scripts or outside links.
Everything lies under a path made at start. Browsers send cookies to every port of a computer, and
only the path keeps the secret from other programs that listen here.
"""
from __future__ import annotations

import hmac
import json
import posixpath
import secrets
import socket
import sys
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

from .. import __version__
from . import pick
from .jobs import Library

STATIC = Path(__file__).parent / "static"
FILES = {"/": "index.html", "/app.css": "app.css", "/app.js": "app.js", "/icon.svg": "icon.svg"}
PAGE_RULES = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; "
              "frame-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'")
BOOK_RULES = "default-src 'none'; img-src 'self'; style-src 'self' 'unsafe-inline'; form-action 'none'; base-uri 'none'; frame-ancestors 'self'; sandbox allow-same-origin"
LARGEST = 1 << 30              # bytes in one PDF
SMALL = 1 << 16                # bytes in one request with choices


class Refused(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version, sys_version = "WholePaper", ""
    timeout = 120

    def log_message(self, *_):
        pass

    # Replies ------------------------------------------------------------------------------------------------------

    def reply(self, body=b"", kind="application/json", status=200, rules=PAGE_RULES, **headers):
        if isinstance(body, dict):
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Security-Policy", rules)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cache-Control", "no-store")
        for k, v in headers.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def refuse(self, status, message):
        self.close_connection = True
        self.reply(dict(error=message), status=status, Connection="close")
        if self.command != "POST":
            return
        # Take in what is still being sent. Closing at once would cut the reply off on its way.
        end = time.monotonic() + 2
        try:
            self.wfile.flush()
            self.connection.shutdown(socket.SHUT_WR)
            self.connection.settimeout(0.5)
            while time.monotonic() < end and self.rfile.read1(1 << 16):
                pass
        except OSError:
            pass

    # Requests -----------------------------------------------------------------------------------------------------

    def ours(self) -> tuple[str, str]:
        """The path below the secret folder, and the query."""
        url = urlsplit(self.path)
        if not url.path.startswith(self.server.base + "/"):
            raise Refused(403, "Open WholePaper from its own icon.")
        return url.path[len(self.server.base):], url.query

    def allowed(self, path="", query="") -> bool:
        """Only this app's own page may ask. True if a fresh key opened the door."""
        if self.headers.get("Host") != self.server.host:
            raise Refused(403, "wrong host")
        origin = self.headers.get("Origin")
        if origin and origin != f"http://{self.server.host}" or self.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
            raise Refused(403, "wrong origin")
        if path == "/" and self.command == "GET" and self.server.take_key(parse_qs(query).get("key", [""])[0]):
            return True
        for one in self.headers.get("Cookie", "").split(";"):
            name, _, value = one.strip().partition("=")
            if name == self.server.cookie and hmac.compare_digest(value.encode("latin1", "replace"), self.server.secret.encode()):
                return False
        raise Refused(403, "Open WholePaper from its own icon.")

    def do_GET(self):
        base = self.server.base
        try:
            path, query = self.ours()
            if path.startswith("/hello/") and self.headers.get("Host") == self.server.host:       # see main.pass_on
                self.reply(self.server.prove(path).encode(), "text/plain")
            elif self.allowed(path, query):          # swap the key in the address for a cookie
                self.reply(status=303, Location=base + "/", Set_Cookie=f"{self.server.cookie}={self.server.secret}; HttpOnly; SameSite=Strict; Path={base}/")
            elif path in FILES:
                name = FILES[path]
                kind = {"html": "text/html; charset=utf-8", "css": "text/css; charset=utf-8", "js": "text/javascript; charset=utf-8", "svg": "image/svg+xml"}
                self.reply((STATIC / name).read_bytes(), kind[name.rsplit(".")[-1]])
            elif path == "/api/state":
                self.reply(self.server.state())
            elif path == "/api/events":
                self.events()
            elif path.startswith("/api/jobs/"):
                self.job_file(path.split("/")[3:])
            elif path.startswith("/book/"):
                self.book(path)
            else:
                raise Refused(404, "not found")
        except Refused as e:
            self.refuse(e.status, str(e))
        except (ConnectionError, TimeoutError):
            self.close_connection = True

    do_HEAD = do_GET

    def do_POST(self):
        library = self.server.library
        try:
            path, query = self.ours()
            self.allowed()
            if self.headers.get("X-WholePaper") != "1":       # a plain form of another site cannot set this
                raise Refused(403, "wrong origin")
            try:
                size = int(self.headers.get("Content-Length", ""))
            except ValueError:
                raise Refused(411, "The length is missing.") from None
            if path == "/api/add":
                self.receive(query, size)
                return
            if not 0 <= size <= SMALL:
                raise Refused(413, "The request is too large.")
            try:
                data = json.loads(self.rfile.read(size) or b"{}")
            except ValueError:
                raise Refused(400, "The request is damaged.") from None
            if not isinstance(data, dict):
                raise Refused(400, "The request is damaged.")
            self.reply(self.act(path, data, library) or {})
        except Refused as e:
            self.refuse(e.status, str(e))
        except pick.NoDialog as e:
            self.refuse(501, f"The file window could not open. {e}")
        except (KeyError, TypeError):
            self.refuse(404, "That paper is no longer in the list.")
        except (ValueError, OSError) as e:
            if isinstance(e, (ConnectionError, TimeoutError)):
                self.close_connection = True
                return
            self.refuse(400, str(e))

    def receive(self, query, size):
        """One PDF, sent as the body."""
        if not 0 < size <= LARGEST:
            raise Refused(413, "The file is empty." if size == 0 else "The file is larger than 1 GB.")
        query, left = parse_qs(query), size

        def block():
            nonlocal left
            data = self.rfile.read(min(left, 1 << 20))
            if left and not data:
                raise ConnectionError("the page stopped sending")
            left -= len(data)
            return data
        job = self.server.library.add_stream(query.get("name", ["paper.pdf"])[0], query.get("folder", [""])[0], block)
        self.reply(dict(id=job.id))

    def act(self, path, data, library):
        parts = path.strip("/").split("/")
        if path == "/api/start":
            library.start()
        elif path == "/api/cancel":
            library.cancel()
        elif path == "/api/settings":
            library.choose(data)
        elif path == "/api/model":
            library.fetch_model()
        elif path == "/api/quit":
            self.server.finish()
        elif path == "/api/clear":
            for j in [j["id"] for j in library.view()["jobs"] if j["status"] == "done"]:
                library.remove(j)
        elif path == "/api/open":                      # another start of the program passes its files on
            for p in data.get("paths", [])[:1000]:
                library.add_folder(p) if Path(p).is_dir() else library.add_path(Path(p).absolute())
            self.server.show_window()
        elif path == "/api/choose":
            what = data["what"]
            if what not in ("pdfs", "folder", "export"):
                raise Refused(404, "not found")
            with self.server.dialog:
                chosen = pick.choose(what, library.settings["export"] if what == "export" else self.server.last_folder)
            if not chosen:
                return dict(added=0, cancelled=True)
            if what == "export":
                library.choose(dict(export=chosen[0]))
                return dict(added=0)
            self.server.last_folder = str(Path(chosen[0]).parent)
            if what == "folder":
                return dict(added=library.add_folder(chosen[0]))
            return dict(added=sum(library.add_path(c) is not None for c in chosen))
        elif parts[:2] == ["api", "jobs"] and len(parts) == 4 and parts[2].isdigit():
            return self.job_action(int(parts[2]), parts[3], data, library)
        else:
            raise Refused(404, "not found")

    def job_action(self, number, action, data, library):
        job = library.jobs[number]
        if action == "start":
            library.edit(number, **{k: v for k, v in data.items() if k in ("given_title", "given_authors", "password")})
            library.start([number])
        elif action == "edit":
            library.edit(number, **{k: v for k, v in data.items() if k in ("given_title", "given_authors")})
        elif action == "cancel":
            library.cancel(number)
        elif action == "remove":
            library.remove(number)
        elif action == "show":
            files = [k["path"] for k in job.kinds.values() if k["path"]]
            wanted = job.kinds.get(data.get("kind"), {}).get("path") or (files[0] if files else None)
            if not wanted or not Path(wanted).exists():
                raise Refused(404, "The EPUB is no longer there. It may have been moved or deleted.")
            pick.show(wanted)
        elif action == "copy":
            with self.server.dialog:
                chosen = pick.choose("export", self.server.last_copy)
            if chosen:
                self.server.last_copy = chosen[0]
                return dict(copied=library.copy(number, chosen[0], data.get("kind")), folder=chosen[0])
        else:
            raise Refused(404, "not found")

    def events(self):
        """A line each time something changes. The open connection also tells that the window is open."""
        self.close_connection = True
        self.send_response(200)
        for k, v in (("Content-Type", "text/event-stream"), ("Cache-Control", "no-store"), ("Connection", "close"), ("X-Content-Type-Options", "nosniff")):
            self.send_header(k, v)
        self.end_headers()
        library, version = self.server.library, -1
        self.server.watch(+1)
        try:
            while not library.closed:
                if version != library.version:
                    state = self.server.state()
                    version = state["version"]
                    self.wfile.write(b"data: " + json.dumps(state).encode() + b"\n\n")
                    time.sleep(0.15)                  # many changes at once become one message
                elif not library.wait(version, 5):
                    self.wfile.write(b": still here\n\n")
                self.wfile.flush()
        except OSError:
            pass
        finally:
            self.server.watch(-1)

    def job_file(self, parts):
        """/api/jobs/3/pages/7 or /api/jobs/3/epub/x4"""
        try:
            job = self.server.library.jobs[int(parts[0])]
            if parts[1] == "pages":
                file = self.server.library.draw(job.id) / f"{int(parts[2])}.png"
                end = time.monotonic() + 60
                while not file.exists():
                    p = self.server.library.drawing.get(job.id)
                    if time.monotonic() > end or not p or p.poll() is not None and not file.exists():
                        raise Refused(404, "This page cannot be shown.")
                    time.sleep(0.1)
                self.reply(file.read_bytes(), "image/png")
            elif parts[1] == "epub":
                path = Path(job.kinds[parts[2]]["path"])
                self.reply(path.read_bytes(), "application/epub+zip", Content_Disposition=f"attachment; filename*=UTF-8''{quote(path.name)}")
            else:
                raise Refused(404, "not found")
        except (KeyError, ValueError, IndexError, TypeError):
            raise Refused(404, "not found") from None
        except OSError as e:
            raise Refused(404, "The EPUB is no longer there. It may have been moved or deleted.") from e

    def book(self, path):
        """/book/3/x4/OEBPS/part001.xhtml, straight out of the finished EPUB."""
        try:
            _, _, number, kind, name = path.split("/", 4)
            name = posixpath.normpath(unquote(name))
            with zipfile.ZipFile(self.server.library.jobs[int(number)].kinds[kind]["path"]) as z:
                body = z.read(name)
        except (KeyError, ValueError, TypeError, OSError, zipfile.BadZipFile) as e:
            raise Refused(404, "This part of the book cannot be opened.") from e
        kind = {"xhtml": "application/xhtml+xml", "css": "text/css", "png": "image/png", "opf": "application/xml", "ncx": "application/xml"}
        self.reply(body, kind.get(name.rsplit(".")[-1], "application/octet-stream"), rules=BOOK_RULES)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, library: Library, open_window=lambda address: None, port=0, patience=20.0):
        super().__init__(("127.0.0.1", port), Handler)
        self.library, self.open_window, self.patience = library, open_window, patience
        self.host = f"127.0.0.1:{self.server_address[1]}"
        self.base, self.secret = "/" + secrets.token_urlsafe(24), secrets.token_urlsafe(32)
        self.cookie, self.keys = f"wholepaper{self.server_address[1]}", {}
        self.dialog, self.last_folder, self.last_copy = threading.Lock(), "", ""
        self.windows, self.alone_since, self.counting = 0, time.monotonic() + 60, threading.Lock()

    @property
    def address(self) -> str:
        """Opens the page once, within a minute. Other users can see the address in the list of running programs."""
        key = secrets.token_urlsafe(32)
        with self.counting:
            self.keys[key] = time.monotonic() + 60
        return f"http://{self.host}{self.base}/?key={key}"

    def take_key(self, given) -> bool:
        with self.counting:
            return self.keys.pop(given, 0) > time.monotonic()

    def prove(self, question: str) -> str:
        """An answer that only a program that knows the secret can give."""
        return hmac.new(self.secret.encode(), question.encode(), "sha256").hexdigest()

    def state(self) -> dict:
        return self.library.view() | dict(program=__version__, system=sys.platform)

    def show_window(self):
        with self.counting:
            self.alone_since = time.monotonic() + 60 if not self.windows else self.alone_since        # the browser may be slow to start
        self.open_window(self.address)

    def watch(self, change):
        with self.counting:
            self.windows += change
            self.alone_since = time.monotonic()

    def service_actions(self):
        """Called about twice a second. Ends the program some time after its window was closed."""
        with self.counting:
            alone = self.windows == 0 and time.monotonic() - self.alone_since > self.patience
        if alone and not self.library.busy():
            self.finish()

    def finish(self):
        threading.Thread(target=self.shutdown, daemon=True).start()

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            super().handle_error(request, client_address)
