# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""HTTP interface: serves the pages and answers their requests."""

import gzip
import http.server
import ipaddress
import json
import os
import re
import threading
import time
import traceback
import urllib.parse

from ..errors import UserError
from . import library, paths
from .access import SESSION_SECONDS

PROGRAM_NAME = "Ampsteuerung"
_MAX_REQUEST_BYTES = 4_000_000
_LOCKED = {"fehler": "Gesperrt. Bitte als Techniker anmelden."}
_UNKNOWN = {"fehler": "unbekannt"}
_WRONG_HOST = {"fehler": "Bitte die Adresse öffnen, die das Programm anzeigt"}
_TOO_LATE = {"fehler": "Nicht ausgeführt: Der Befehl kam zu spät an. Bitte noch einmal."}
_MAX_COMMAND_AGE_S = 3
_LOCAL_DOMAINS = (".local", ".lan", ".home", ".home.arpa", ".internal", ".fritz.box")
_SHUTDOWN_DELAY_S = 0.3
_COMPRESSION_LEVEL = 1
_MIN_COMPRESSED_BYTES = 1000
_CONTENT_TYPES = {".css": "text/css", ".js": "text/javascript", ".html": "text/html"}
_COMPRESSED_TYPES = ("application/json", *_CONTENT_TYPES.values())
_INVALID_REQUEST_ERRORS = (
    KeyError,
    TypeError,
    ValueError,
    IndexError,
    AttributeError,
    OSError,
)


def _find_ui_files():
    """{URL: (path, content type)}. A fixed list, so no request can reach other files."""
    files = {
        "/": (paths.PROGRAM / "index.html", "text/html"),
        "/setup": (paths.PROGRAM / "setup.html", "text/html"),
    }
    for path in (paths.PROGRAM / "ui").rglob("*.*"):
        if path.suffix in _CONTENT_TYPES:
            url = "/" + path.relative_to(paths.PROGRAM).as_posix()
            files[url] = (path, _CONTENT_TYPES[path.suffix])
    return files


_UI_FILES = _find_ui_files()


class RequestHandler(http.server.BaseHTTPRequestHandler):
    """Subclassed by create_handler(), which sets `app`."""

    protocol_version = "HTTP/1.1"
    app = None

    def log_message(self, *_):
        """No access log."""

    # ---------- Answers ----------

    def _answer(self, content, status=200, content_type="application/json", session=None):
        """session: token for a new cookie, '' deletes it."""
        if not isinstance(content, bytes):
            content = json.dumps(content, ensure_ascii=False).encode()
        is_compressed = self._should_compress(content, content_type)
        if is_compressed:
            content = gzip.compress(content, _COMPRESSION_LEVEL)
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        if is_compressed:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if session is not None:
            age = SESSION_SECONDS if session else 0
            cookie = f"technik={session}; HttpOnly; SameSite=Strict; Path=/; Max-Age={age}"
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(content)

    def _should_compress(self, content, content_type):
        """The page polls several times per second, which is a lot for a weak WLAN."""
        return (
            len(content) >= _MIN_COMPRESSED_BYTES
            and content_type in _COMPRESSED_TYPES
            and "gzip" in (self.headers.get("Accept-Encoding") or "")
            and not self.client_address[0].startswith("127.")
        )

    @property
    def _session(self):
        match = re.search(r"(?:^|;\s*)technik=([\w-]+)", self.headers.get("Cookie") or "")
        return match[1] if match else ""

    @property
    def _is_local_host(self):
        """A web site can point its own name to this computer (DNS rebinding) and would then count
        as our page. So only addresses and names from the local network are accepted."""
        host = urllib.parse.urlsplit("//" + (self.headers.get("Host") or "")).hostname or ""
        try:
            ipaddress.ip_address(host)
        except ValueError:
            return "." not in host or host.endswith(_LOCAL_DOMAINS)
        return True

    @property
    def _is_allowed(self):
        return self.app.access.is_allowed(self._session)

    # ---------- GET ----------

    def do_GET(self):  # noqa: N802  name required by http.server
        url = urllib.parse.urlparse(self.path)
        if not self._is_local_host:
            self._answer(_WRONG_HOST, 403)
        elif url.path in _UI_FILES:
            path, content_type = _UI_FILES[url.path]
            self._answer(path.read_bytes(), content_type=content_type)
        elif url.path == "/favicon.ico":
            self._answer(b"", content_type="image/x-icon")
        elif url.path == "/wer":
            self._answer({"programm": PROGRAM_NAME, "version": self.app.version})
        elif url.path == "/zugang":
            has_password = self.app.access.has_password
            self._answer({"passwort": has_password, "frei": self._is_allowed})
        elif self._is_allowed:
            self._answer_query(url)
        else:
            self._answer(_LOCKED, 401)

    def _answer_query(self, url):
        app = self.app
        queries = {
            "/stand": app.describe,
            "/verlauf": lambda: self._read_history(url.query),
            "/dateien": _list_recordings,
            "/bib": lambda: {"version": app.version, **library.describe()},
            "/live": app.live.status,
            "/messungen": library.read_measurements,
            "/auftrag": lambda: app.jobs.state,
        }
        if url.path in queries:
            self._answer(queries[url.path]())
        elif url.path == "/bibliothek.zip":
            self._answer(library.export_zip(), content_type="application/zip")
        elif url.path.startswith("/datei/"):
            self._answer_recording(urllib.parse.unquote(url.path[len("/datei/") :]))
        else:
            self._answer(_UNKNOWN, 404)

    def _read_history(self, query):
        id_ = urllib.parse.parse_qs(query).get("amp", [""])[0]
        amp = self.app.rig.find_by_id(id_)
        return {"punkte": list(amp.statistics.history) if amp else []}

    def _answer_recording(self, name):
        path = paths.DATA / os.path.basename(name)
        if not re.fullmatch(r"[\w.-]+\.csv", path.name) or not path.exists():
            self._answer(_UNKNOWN, 404)
            return
        self._answer(path.read_bytes(), content_type="text/csv")

    # ---------- POST ----------

    @property
    def _is_too_late(self):
        """After a hang of this computer or of the network, old commands arrive all at once. The
        page has reported them as failed long ago, so they must not change anything now. It sends
        the time in our clock, because the clock of a phone can differ."""
        sent_ms = self.headers.get("X-Amp-Zeit")
        return bool(sent_ms) and time.time() - float(sent_ms) / 1000 > _MAX_COMMAND_AGE_S

    def do_POST(self):  # noqa: N802  name required by http.server
        is_too_late = self._is_too_late  # Before the body: a large file may take its time
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(min(length, _MAX_REQUEST_BYTES))
        # Other web sites cannot send this header, so they cannot control the amplifiers
        is_from_page = self.headers.get("X-Amp") == "1" and self._is_local_host
        if not is_from_page or length > _MAX_REQUEST_BYTES:
            self.close_connection = True
            self._answer({"fehler": "nicht erlaubt"}, 403)
            return
        if is_too_late:
            self._answer(_TOO_LATE, 400)
            return
        try:
            self._run_command(self.path, json.loads(body or b"{}"))
        except UserError as error:
            self._answer({"fehler": str(error)}, 400)
        except _INVALID_REQUEST_ERRORS as error:
            traceback.print_exc()
            self._answer({"fehler": f"Ungültige Daten: {error or type(error).__name__}"}, 400)

    def _run_command(self, path, request):
        access = self.app.access
        if path == "/anmelden":
            session = access.log_in(str(request["passwort"]), self.client_address[0])
            self._answer({"ok": True}, session=session)
        elif not self._is_allowed:
            self._answer(_LOCKED, 401)
        elif path == "/abmelden":
            access.log_out(self._session)
            self._answer({"ok": True}, session="")
        elif path == "/passwort":
            self._answer({"ok": True}, session=access.set_password(str(request["neu"])))
        elif path == "/ende":
            failed = self.app.shut_down(reset=bool(request.get("zurueck")))
            self._answer({"ok": True, "offen": failed})
            # A moment later, so that this answer still reaches the page
            threading.Timer(_SHUTDOWN_DELAY_S, self.app.end_event.set).start()
        else:
            self._answer(self.app.commands.run(path, request))


def _list_recordings():
    files = sorted(paths.DATA.glob("*.csv"), reverse=True)
    return [{"name": file.name, "kb": round(file.stat().st_size / 1024)} for file in files]


def create_handler(app):
    return type("AppRequestHandler", (RequestHandler,), {"app": app})
