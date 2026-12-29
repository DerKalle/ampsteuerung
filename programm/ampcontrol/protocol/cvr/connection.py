# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""UDP connection to all CVRs. They send their answers to one fixed port of the computer."""

import collections
import contextlib
import socket
import sys
import threading
import time
from dataclasses import dataclass, field

from ...errors import UserError
from .packets import (
    HEADER_SIZE,
    build_acknowledgement,
    build_query,
    parse_header,
    parse_message,
)

_MAX_PACKET_SIZE = 4096
_PART_TIMEOUT_S = 1.0
_MAX_STORED_MESSAGES = 600
_CVR_SOFTWARE_RUNS = "Die CVR-Software läuft noch. Bitte schließen, sonst sehe ich die CVR nicht."


class CvrRequests:
    """Question and answer, for every connection that has send() and receive()."""

    def request(self, ip, function, *, wait=2.0, attempts=3):
        """Ask and return the message of the answer, or None."""
        for _ in range(attempts):
            self.send(ip, build_query(function))
            answer = self.receive_answer(ip, function, time.time() + wait)
            if answer:
                return answer
        return None

    def receive_answer(self, ip, function, end, min_size=0):
        """Wait for the answer of one amplifier to one function. None if it does not come."""
        for sender, data in self.receive(end):
            if sender != ip:
                continue
            try:
                message = parse_message(data)
            except ValueError:
                continue  # Damaged on the way. Whoever needs it asks again
            if message.function == function and len(message.content) >= min_size:
                return message
        return None


@dataclass
class _PartialMessage:
    part_count: int
    time: float
    parts: dict = field(default_factory=dict)


class _Assembler:
    """Joins the parts of long messages. They can arrive twice or in a different order."""

    def __init__(self):
        self.partial = {}  # {ip: _PartialMessage}

    def add(self, ip, header, content):
        """Returns the whole message with its last part, else None."""
        now = time.time()
        message = self.partial.get(ip)
        if message and self._is_repetition(message, header, content):
            return None
        # If a part gets lost, the rest must not stay here. Otherwise no later answer of this
        # amplifier would fit and it would stay silent until the program is restarted.
        if not message or self._is_new_message(message, header, now):
            message = self.partial[ip] = _PartialMessage(header.part_count, now)
        message.parts[header.part_number] = content
        message.time = now
        numbers = range(1, header.part_count + 1)
        if not all(number in message.parts for number in numbers):
            return None
        del self.partial[ip]
        return b"".join(message.parts[number] for number in numbers)

    @staticmethod
    def _is_repetition(message, header, content):
        """The amplifier repeats a part if our acknowledgement got lost."""
        return (
            message.part_count == header.part_count
            and message.parts.get(header.part_number) == content
            and header.part_number == max(message.parts)
        )

    @staticmethod
    def _is_new_message(message, header, now):
        return (
            message.part_count != header.part_count
            or header.part_number in message.parts
            or now - message.time > _PART_TIMEOUT_S
        )


def _open_socket(port):
    connection = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    # With SO_REUSEADDR Windows would let two programs share the port, and each gets only a part
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        connection.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:
        connection.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    connection.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    try:
        connection.bind(("", port))
    except OSError as error:
        connection.close()
        raise UserError(_CVR_SOFTWARE_RUNS) from error
    return connection


class CvrConnection(CvrRequests):
    """Used by one thread at a time."""

    def __init__(self, answer_port, amp_port):
        self._amp_port = amp_port
        self._assembler = _Assembler()
        self.socket = _open_socket(answer_port)

    def send(self, ip, packet):
        try:
            self.socket.sendto(packet, (ip, self._amp_port))
        except OSError as error:
            raise UserError(
                f"Der Rechner hat gerade keine Verbindung zu {ip} ({error.strerror}). "
                "Bitte Kabel, WLAN und die eigene Adresse prüfen."
            ) from error

    def receive(self, end):
        """Yield (ip, message) for every complete message until this time."""
        while time.time() < end:
            self.socket.settimeout(max(0.05, end - time.time()))
            try:
                packet, (ip, port) = self.socket.recvfrom(_MAX_PACKET_SIZE)
            except socket.timeout:
                return
            message = self._handle_packet(packet, ip, port)
            if message:
                yield ip, message

    def _handle_packet(self, packet, ip, port):
        if len(packet) <= HEADER_SIZE:  # Shorter ones are acknowledgements without content
            return None
        header = parse_header(packet)
        if not header.is_valid or header.is_acknowledgement:
            return None
        self.socket.sendto(build_acknowledgement(packet), (ip, port))
        return self._assembler.add(ip, header, packet[HEADER_SIZE:])

    def close(self):
        self.socket.close()

    def current_position(self):
        """See SharedCvrConnection."""

    def go_back_to(self, position):
        """See SharedCvrConnection."""


def _ignore_closed_ports(connection):
    """Windows ends receiving when any device answers "port closed". Switch that off."""
    if sys.platform != "win32":
        return
    with contextlib.suppress(Exception):  # Only an improvement, it also works without
        import ctypes

        sio_udp_connreset = 0x9800000C
        off = ctypes.c_ulong(0)
        size = ctypes.c_ulong(0)
        ctypes.windll.ws2_32.WSAIoctl(
            ctypes.c_size_t(connection.fileno()),
            ctypes.c_ulong(sio_udp_connreset),
            ctypes.byref(off),
            4,
            None,
            0,
            ctypes.byref(size),
            None,
            None,
        )


class SharedCvrConnection(CvrRequests):
    """One connection for all threads. A thread of its own receives, everybody gets everything."""

    def __init__(self, answer_port, amp_port):
        self._connection = CvrConnection(answer_port, amp_port)
        _ignore_closed_ports(self._connection.socket)
        self._changed = threading.Condition()
        self._messages = collections.deque(maxlen=_MAX_STORED_MESSAGES)  # (number, ip, message)
        self._last_number = 0
        self._own = threading.local()  # .position: number of the last message a thread has seen
        self.is_closed = False
        threading.Thread(target=self._receive_all, daemon=True).start()

    def _receive_all(self):
        while not self.is_closed:
            try:
                for ip, message in self._connection.receive(time.time() + 0.5):
                    self._store(ip, message)
            except (OSError, ValueError, IndexError, KeyError):
                # Windows also reports "host unreachable" here, for any host asked before
                if not self.is_closed:
                    time.sleep(0.02)

    def _store(self, ip, message):
        with self._changed:
            self._last_number += 1
            self._messages.append((self._last_number, ip, message))
            self._changed.notify_all()

    def send(self, ip, packet):
        self._own.position = self._last_number  # The answer can arrive from now on
        self._connection.send(ip, packet)

    def current_position(self):
        """For go_back_to(), to receive answers that arrive while several packets are sent."""
        return self._last_number

    def go_back_to(self, position):
        self._own.position = position

    def _wait_for_messages(self, position, end):
        with self._changed:
            while True:
                messages = [entry for entry in self._messages if entry[0] > position]
                remaining = end - time.time()
                if messages or remaining <= 0:
                    return messages
                self._changed.wait(remaining)

    def receive(self, end):
        position = getattr(self._own, "position", self._last_number)
        while True:
            messages = self._wait_for_messages(position, end)
            if not messages:
                return
            for number, ip, message in messages:
                position = self._own.position = number
                yield ip, message
            if time.time() >= end:
                return

    def close(self):
        """Called after every job of the setup. The connection belongs to all and stays open."""

    def shut_down(self):
        self.is_closed = True
        self._connection.close()


class CvrConnector:
    """Holds the shared connection and opens it when needed."""

    def __init__(self, answer_port, amp_port):
        self._ports = (answer_port, amp_port)
        self._connection = None
        self._lock = threading.Lock()

    def __call__(self):
        with self._lock:
            if self._connection is None or self._connection.is_closed:
                self._connection = SharedCvrConnection(*self._ports)
            return self._connection

    def shut_down(self):
        with self._lock:
            if self._connection:
                self._connection.shut_down()
