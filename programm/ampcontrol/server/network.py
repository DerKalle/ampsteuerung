# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Opens the page to phones and other computers, switchable at any time."""

import contextlib
import http.server
import socket
import threading

from ..errors import UserError
from ..storage import write_json
from .paths import DATA, read_json

# Connecting a UDP socket sends nothing but shows the own address in that direction
_PROBE_ADDRESSES = ("10.255.255.255", "192.168.255.255", "169.254.255.255")


def _own_ip_addresses():
    addresses = []
    # Some computers do not know their own name. The probes below are enough then
    with contextlib.suppress(OSError):
        addresses += socket.gethostbyname_ex(socket.gethostname())[2]
    for probe in _PROBE_ADDRESSES:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as connection:
            try:
                connection.connect((probe, 1))
                addresses.append(connection.getsockname()[0])
            except OSError:
                continue  # No network in this direction
    unique = dict.fromkeys(addresses)
    return [address for address in unique if not address.startswith("127.")]


class NetworkRelease:
    _path = DATA / "einstellungen.json"

    def __init__(self, port, handler):
        self._port = port
        self._handler = handler
        self._server = None
        self.addresses = []
        """URLs for other devices."""

    @property
    def is_on(self):
        return self._server is not None

    def was_on(self):
        """Setting from the last run."""
        try:
            return bool(read_json(self._path).get("netz"))
        except (OSError, ValueError, AttributeError):
            return False  # Never set, or a damaged file: stay closed

    def _open(self):
        try:
            self._server = http.server.ThreadingHTTPServer(("0.0.0.0", self._port), self._handler)
        except OSError as error:
            raise UserError(f"Port {self._port} ist belegt: {error}") from error
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def _close(self):
        server, self._server = self._server, None

        def shut_down():
            server.shutdown()
            server.server_close()

        # In a thread, because the request that closes it may have come through this server
        threading.Thread(target=shut_down, daemon=True).start()

    def switch(self, turn_on, *, store=True):
        if turn_on and not self.is_on:
            self._open()
        elif not turn_on and self.is_on:
            self._close()
        ips = _own_ip_addresses() if turn_on else []
        self.addresses = [f"http://{ip}:{self._port}" for ip in ips]
        if store:
            write_json(self._path, {"netz": bool(turn_on)})
