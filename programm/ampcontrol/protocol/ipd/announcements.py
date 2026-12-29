# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Hears the announcements that every IPD broadcasts. Only one program can open the port."""

import socket
import threading
import time
from typing import NamedTuple

from ...errors import UserError

_PORT = 50674
_MIN_SIZE = 42
_KNOWN_TYPE = (27, 0, 1)  # IPD1200 and IPD2400
_MAX_AGE_S = 15
_RETRY_S = 3
_PORT_IS_BUSY = "IntelliDrive läuft noch. Bitte schließen, sonst sehe ich die IPD nicht."


class Announcement(NamedTuple):
    is_known_type: bool
    hardware_id: int  # Needed for the first packet of a connection
    time: float


def parse_announcement(data):
    """None if it is something else."""
    if len(data) < _MIN_SIZE or data[:3] != b"DDB" or data[41:42] != b"Q":
        return None
    return Announcement(tuple(data[33:36]) == _KNOWN_TYPE, data[40], time.monotonic())


class IpdListener:
    def __init__(self):
        self.fault = ""
        self._announcements = {}  # {ip: Announcement}
        self._changed = threading.Condition()
        threading.Thread(target=self._listen, daemon=True).start()

    @property
    def has_heard_any(self):
        return bool(self._announcements)

    def _listen(self):
        while True:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as connection:
                try:
                    self._receive(connection)
                except OSError:
                    self.fault = _PORT_IS_BUSY
            time.sleep(_RETRY_S)

    def _receive(self, connection):
        # With SO_REUSEADDR Windows would let two programs share the port, each gets only a part
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            connection.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            connection.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        connection.bind(("", _PORT))
        self.fault = ""
        while True:
            data, (ip, _) = connection.recvfrom(2048)
            announcement = parse_announcement(data)
            if announcement:
                with self._changed:
                    self._announcements[ip] = announcement
                    self._changed.notify_all()

    def wait_for(self, ip, seconds):
        """Next announcement of this amplifier, None if it does not come in time."""
        if self.fault:
            raise UserError(self.fault)
        start = time.monotonic()
        with self._changed:
            while True:
                announcement = self._announcements.get(ip)
                if announcement and announcement.time > start:
                    return announcement
                remaining = start + seconds - time.monotonic()
                if remaining <= 0:
                    return None
                self._changed.wait(remaining)

    def find_ipds(self):
        """Addresses of the IPDs that announced themselves lately."""
        oldest = time.monotonic() - _MAX_AGE_S
        with self._changed:
            return [
                ip
                for ip, announcement in self._announcements.items()
                if announcement.is_known_type and announcement.time > oldest
            ]
