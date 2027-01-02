# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Opens the page to phones and other computers, switchable at any time."""

import contextlib
import http.server
import socket
import sys
import threading

from ..errors import UserError
from ..storage import write_json
from .paths import DATA, read_json

# Connecting a UDP socket sends nothing but shows the own address in that direction
_PROBE_ADDRESSES = ("10.255.255.255", "192.168.255.255", "169.254.255.255")
_MAX_CONNECTIONS = 96
_MAX_PER_DEVICE = 32
"""A browser opens up to 6, and several phones can share one address behind a router."""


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


class _NetworkServer(http.server.ThreadingHTTPServer):
    """Every connection costs a thread and a file handle, and the computer has only some hundred of
    them. Without a limit one device in the WLAN could take them all, and then the page would not
    answer any more, not even at the computer itself."""

    daemon_threads = True
    request_queue_size = 64  # Several browsers can open all their connections at the same moment

    def __init__(self, *arguments):
        self._connections = {}  # {socket: address of the device}
        self._lock = threading.Lock()
        super().__init__(*arguments)

    def verify_request(self, request, client_address):
        device = client_address[0]
        with self._lock:
            from_device = sum(other == device for other in self._connections.values())
            if from_device >= _MAX_PER_DEVICE or len(self._connections) >= _MAX_CONNECTIONS:
                return False
            self._connections[request] = device
        return True

    def shutdown_request(self, request):
        """Called at the end of every connection, also of a refused one."""
        with self._lock:
            self._connections.pop(request, None)
        super().shutdown_request(request)

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], OSError):  # A phone that leaves the WLAN is no fault
            super().handle_error(request, client_address)

    def end_connections(self):
        """A browser keeps its connection. It can still get the answer to its last request."""
        with self._lock:
            for connection in self._connections:
                with contextlib.suppress(OSError):  # Already closed by the other side
                    connection.shutdown(socket.SHUT_RD)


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
            self._server = _NetworkServer(("0.0.0.0", self._port), self._handler)
        except OSError as error:
            raise UserError(f"Port {self._port} ist belegt: {error}") from error
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def _close(self):
        server, self._server = self._server, None

        def shut_down():
            server.shutdown()
            server.server_close()
            server.end_connections()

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
