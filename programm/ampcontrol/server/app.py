# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Puts the parts of the program together and runs it."""

import argparse
import http.server
import json
import signal
import sys
import threading
import time
import urllib.request
import webbrowser

from ..errors import UserError
from ..protocol.backups import AutomaticBackups
from ..protocol.environment import environment
from . import paths
from .access import Access
from .commands import Commands
from .jobs import JobRunner
from .live_session import LiveSession
from .network import NetworkRelease
from .rig import Rig
from .web import PROGRAM_NAME, create_handler

_DEFAULT_PORT = 8770
_BROWSER_DELAY_S = 0.5


class App:
    def __init__(self, version, port, *, uses_simulator=False):
        self.version = version
        self.end_event = threading.Event()
        environment.is_ending = False  # In the Android app it can start again in the same process
        AutomaticBackups.folder = str(paths.AUTOMATIC_BACKUPS)
        self.access = Access()
        self.jobs = JobRunner()
        self.rig = Rig(listens_for_ipds=not uses_simulator)
        self.live = LiveSession(self.rig, self.jobs)
        handler = create_handler(self)
        self.network = NetworkRelease(port + 1, handler)
        self.commands = Commands(self)
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
        self.server.daemon_threads = True

    def describe(self):
        """Answer to /stand, which the page asks for several times per second."""
        job = self.jobs.state
        return {
            "zeit": round(time.time() * 1000),  # Comes back with every command, see web.py
            "version": self.version,
            **self.rig.describe(),
            "auftrag": {key: job.get(key) for key in ("fertig", "text", "anteil")},
            "adresse": self.network.addresses,
            "netz": self.network.is_on,
        }

    def shut_down(self, *, reset):
        self.live.end()
        self.jobs.finish()
        return self.rig.shut_down(reset=reset)

    def run(self):
        """Serve requests until end_event is set."""
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        while not self.end_event.wait(0.5):
            pass
        if not self.rig.stop_event.is_set():
            self.shut_down(reset=False)  # Ended from outside: the amplifiers keep their state
        self.server.shutdown()


def _parse_arguments():
    parser = argparse.ArgumentParser(description="Ampsteuerung für CVR und IPD")
    parser.add_argument("--cvr", action="append", default=[], metavar="IP")
    parser.add_argument("--ipd", action="append", default=[], metavar="IP")
    parser.add_argument("--netz", action="store_true", help="gleich im Netz freigeben")
    parser.add_argument("--port", type=int, default=_DEFAULT_PORT)
    parser.add_argument("--kein-browser", action="store_true")
    parser.add_argument("--test", help=argparse.SUPPRESS)  # Ports of the simulator: ipd,pc,cvr
    return parser.parse_args()


def _is_already_running(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/wer", timeout=1.5) as answer:
            return json.load(answer).get("programm") == PROGRAM_NAME
    except (OSError, ValueError):
        return False  # Nothing there, or another program


def _use_simulator(ports):
    ipd, pc, cvr = (int(port) for port in ports.split(","))
    environment.ipd_port = ipd
    environment.cvr_answer_port = pc
    environment.cvr_port = cvr
    environment.ipd_pause_s = environment.cvr_pause_s = 0.05


def _redirect_output():
    """Without a window (pythonw on Windows) there is no output, so write to a file."""
    if sys.stdout is None or sys.stderr is None:
        path = paths.DATA / "programm.log"
        log = open(path, "a", encoding="utf-8", buffering=1)  # noqa: SIM115  open until the end
        sys.stdout = sys.stderr = log


def _stop_on_signals(event):
    # In the Android app the program runs in another thread, where signals are not possible
    if threading.current_thread() is not threading.main_thread():
        return
    for name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda *_: event.set())


def _open_network(app):
    try:
        app.network.switch(True, store=False)
    except UserError as error:
        print(error)


def start(version, on_start=lambda app: None):
    """Start the program and return when it has ended."""
    arguments = _parse_arguments()
    paths.DATA.mkdir(parents=True, exist_ok=True)
    _redirect_output()
    url = f"http://localhost:{arguments.port}"
    if _is_already_running(arguments.port):  # Second start: only show the page
        print("Läuft schon:", url)
        if not arguments.kein_browser:
            webbrowser.open(url)
        return
    if arguments.test:
        _use_simulator(arguments.test)
    for folder in (paths.LIBRARY / "Eigene", paths.MEASUREMENTS):
        folder.mkdir(parents=True, exist_ok=True)
    try:
        app = App(version, arguments.port, uses_simulator=bool(arguments.test))
    except OSError as error:
        sys.exit(f"Port {arguments.port} ist belegt: {error}")
    on_start(app)
    fixed = [("CVR", ip) for ip in arguments.cvr] + [("IPD", ip) for ip in arguments.ipd]
    app.rig.start(fixed)
    print(f"{PROGRAM_NAME} {version}: {url}", flush=True)
    if arguments.netz or app.network.was_on():
        _open_network(app)
    if not arguments.kein_browser:
        threading.Timer(_BROWSER_DELAY_S, webbrowser.open, (url,)).start()
    _stop_on_signals(app.end_event)
    app.run()
