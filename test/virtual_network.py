# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Network and clock inside one process, so that the protocol can be tested exactly and fast.

Replaces sockets and clocks. Waiting only advances the clock, and `log` keeps every packet with
its time. Threads are not supported.
"""

import contextlib
import socket
import time
from unittest import mock

_NETWORK_DELAY_S = 0.002
_LIMIT_S = 24 * 3600


class VirtualNetwork:
    def __init__(self, cvrs=None, ipds=None):
        """cvrs, ipds: {ip: simulator}"""
        self.now = 1_000_000.0
        self.log = []
        """(time, kind, address, content) with the kinds "send", "connect", "close"."""
        self.events = []
        """[(time, function)], run when the clock passes them."""
        self._cvrs = cvrs or {}
        self._ipds = ipds or {}

    # ---------- Clock ----------

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.advance_to(self.now + max(0, seconds))

    def advance_to(self, end):
        if end - 1_000_000 > _LIMIT_S:
            raise RuntimeError("the test never ends")
        while self.events and self.events[0][0] <= end:
            start, action = self.events.pop(0)
            self.now = max(self.now, start)
            action()
        self.now = max(self.now, end)

    def at(self, seconds, action):
        """Run an action so many seconds after the start."""
        self.events.append((1_000_000.0 + seconds, action))
        self.events.sort(key=lambda event: event[0])

    def record(self, kind, address, content=b""):
        self.log.append((round(self.now - 1_000_000, 4), kind, address, content))

    # ---------- Sockets ----------

    def _create_connection(self, address, timeout=None):
        ip, _ = address
        self.record("connect", ip)
        if ip not in self._ipds:
            self.sleep(timeout or 1)
            raise socket.timeout("timed out")
        return _TcpSocket(self, ip, self._ipds[ip].connect())

    def cvr_answers(self, ip, data):
        return self._cvrs[ip].handle(data) if ip in self._cvrs else []

    def cvr_addresses(self):
        return list(self._cvrs)

    @contextlib.contextmanager
    def installed(self):
        patches = [
            mock.patch.object(time, "time", self.clock),
            mock.patch.object(time, "monotonic", self.clock),
            mock.patch.object(time, "perf_counter", self.clock),
            mock.patch.object(time, "sleep", self.sleep),
            mock.patch.object(socket, "create_connection", self._create_connection),
            mock.patch.object(socket, "socket", lambda *_: _UdpSocket(self)),
        ]
        for patch in patches:
            patch.start()
        try:
            yield self
        finally:
            for patch in patches:
                patch.stop()


class _QueueSocket:
    """Received packets arrive after a short delay."""

    def __init__(self, network):
        self._network = network
        self._queue = []
        self._timeout = 1.0

    def setsockopt(self, *_):
        """Options have no meaning here."""

    def settimeout(self, seconds):
        self._timeout = seconds

    def _receive(self):
        network = self._network
        end = network.now + self._timeout
        if not self._queue or self._queue[0][0] > end:
            network.advance_to(end)
            raise socket.timeout("timed out")
        arrival, content = self._queue.pop(0)
        network.advance_to(arrival)
        return content

    def _enqueue(self, content):
        self._queue.append((self._network.now + _NETWORK_DELAY_S, content))


class _UdpSocket(_QueueSocket):
    """Socket of the program for all CVRs."""

    def bind(self, _):
        """The port has no meaning here."""

    def sendto(self, data, address):
        ip, _ = address
        self._network.record("send", ip, bytes(data))
        targets = self._network.cvr_addresses() if ip.endswith(".255") else [ip]
        for target in targets:
            for part in self._network.cvr_answers(target, bytes(data)):
                self._enqueue((part, (target, 45455)))

    def recvfrom(self, _):
        return self._receive()

    def close(self):
        self._network.record("close", "udp")


class _TcpSocket(_QueueSocket):
    """Connection to one IPD."""

    def __init__(self, network, ip, handle):
        super().__init__(network)
        self._ip = ip
        self._handle = handle

    def sendall(self, data):
        self._network.record("send", self._ip, bytes(data))
        answer = self._handle(bytes(data))
        if answer:
            self._enqueue(answer)

    def recv(self, _):
        return self._receive()

    def close(self):
        self._network.record("close", self._ip)
