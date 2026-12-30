# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Reliable connection to one IPD.

Learned at the amplifier: only "accepted" counts. After a refusal wait a moment and send again.
Collect the values of every frame, because the answer often comes one frame later. Always read
back after writing.
"""

import socket
import time

from ..environment import environment
from .frames import FrameBuffer, read_packet

_CONNECT_ATTEMPTS = 4
_CONNECT_TIMEOUT_S = 3
_ANNOUNCEMENT_WAIT_S = 4
_ANSWER_WAIT_S = 0.4
_MAX_PACKET_ID = 254
_PACKET_ID_STEP = 60
"""Every attempt starts with another number, so that the amplifier does not take the first packet
for a repetition."""

NOT_CONNECTED = "keine Verbindung"


class IpdLink:
    def __init__(self, ip, pause_s):
        self._ip = ip
        self._pause_s = pause_s
        self._socket = None
        self._hardware_id = 0
        self._packet_id = 1
        self._buffer = FrameBuffer()
        self._next_packet_time = 0.0

    def close(self):
        if self._socket:
            self._socket.close()
        self._socket = None

    def _update_hardware_id(self):
        """The amplifier expects the number of its last announcement."""
        if not environment.ipd_listener:
            return
        announcement = environment.ipd_listener.wait_for(self._ip, _ANNOUNCEMENT_WAIT_S)
        if announcement:
            self._hardware_id = announcement.hardware_id

    def _connect(self):
        fault = None
        for attempt in range(_CONNECT_ATTEMPTS):
            self._update_hardware_id()
            try:
                address = (self._ip, environment.ipd_port)
                self._socket = socket.create_connection(address, timeout=_CONNECT_TIMEOUT_S)
                self._socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            except OSError as error:
                fault = error
                self.close()
                time.sleep(1.5)
                continue
            self._buffer = FrameBuffer()
            self._packet_id = 1 + _PACKET_ID_STEP * attempt
            return
        raise ConnectionError(f"{NOT_CONNECTED}: {fault}")

    def _receive_frames(self, end):
        """Yield frames until this time."""
        while time.perf_counter() < end:
            self._socket.settimeout(max(0.001, end - time.perf_counter()))
            try:
                data = self._socket.recv(4096)
            except socket.timeout:
                return
            if not data:
                raise ConnectionError("Endstufe hat die Verbindung geschlossen")
            yield list(self._buffer.add(data))

    def send_once(self, build_packet):
        """Send a packet exactly once. Returns (was it accepted, values that came along)."""
        if self._socket is None:
            self._connect()
        remaining = self._next_packet_time - time.perf_counter()
        if remaining > 0:
            time.sleep(remaining)
        self._socket.sendall(build_packet(self._hardware_id, self._packet_id))
        values = {}
        answer = None
        for frames in self._receive_frames(time.perf_counter() + _ANSWER_WAIT_S):
            for frame in frames:
                self._hardware_id = frame.hardware_id
                values.update(frame.values)
                if frame.packet_id == self._packet_id:
                    answer = frame
            if answer:
                break
        self._packet_id = self._packet_id % _MAX_PACKET_ID + 1
        self._next_packet_time = time.perf_counter() + self._pause_s
        return bool(answer and answer.is_accepted), values

    def send(self, build_packet, attempts=20):
        """Repeat until the amplifier accepts. Returns the values that came along."""
        values = {}
        for attempt in range(attempts):
            is_accepted, new_values = self.send_once(build_packet)
            values.update(new_values)
            if is_accepted:
                return values
            pause = self._pause_s * (1 + min(attempt, 4))
            self._next_packet_time = time.perf_counter() + pause
        raise ConnectionError("Endstufe nimmt das Paket nicht an")

    def read(self, addresses, rounds):
        """{address: bytes}. Raises ConnectionError if a value does not come."""
        values = {}
        missing = list(dict.fromkeys(addresses))
        for _ in range(rounds):
            for address in missing:
                values.update(self.send(read_packet(address)))
            missing = [address for address in missing if address not in values]
            if not missing:
                return {address: values[address] for address in addresses}
        raise ConnectionError(f"{len(missing)} Werte ohne Antwort")
