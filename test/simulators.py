# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Simulated CVR and IPD with packet loss, refused packets and preset slots.

Written independently of programm/ampcontrol on purpose, so that a wrong offset or checksum there
is noticed. `violations` collects everything a real amplifier must never get.
"""

import math
import random
import socket
import struct
import threading
import time

# ---------- CVR ----------

_CVR_MAGIC = 0xD903
_CVR_MODEL = 0x194
_CVR_PART_SIZE = 450
_CVR_LAST_HEADER_BYTE = 0x39
_CVR_RECEIVED = struct.pack("<HhBhBBB", _CVR_MAGIC, _CVR_MODEL, 0, 450, 1, 1, 0x39)
"""Sent back at once for every packet except the question for the identity."""
_CVR_SYNC_SIZE = 2687
_CVR_NAME = slice(2160, 2192)
_CVR_SLOTS = 40
_WRITE = 1

_IDENTITY, _READINGS, _GAIN, _MIXER, _POWER, _PANEL_LOCK, _SYNC = 0, 6, 8, 0x0C, 0x0F, 0x11, 0x1B
_FILTER_OFFSETS = {0x1E: 0, 0x1F: 1, 0x20: 5, 0x22: 9}
_RMS_LIMIT, _SLOTS, _DEVICE_NAME = 0x27, 0x3B, 0x3C
_SLOT_SAVE, _SLOT_LOAD = 1, 2

# (function, 0 for input or 1 for output): offset in the block of the channel
_CVR_OFFSETS = {
    (0x09, 0): 369,
    (0x09, 1): 44,
    (0x0A, 1): 48,
    (0x0E, 0): 50,
    (0x0E, 1): 54,
    (0x12, 1): 58,
    (0x25, 1): 59,
    (0x26, 1): 61,
    (0x27, 1): 62,
    (0x28, 1): 72,
    (0x29, 1): 74,
    (0x2A, 1): 76,
    (0x45, 1): 373,
    (0x4D, 1): 394,
    (0x24, 0): 225,
    (0x24, 1): 366,
}


def _channel_offset(channel):
    return 36 + 515 * channel


class CvrSimulator:
    def __init__(self, settings, loss=0.03, name="Test"):
        self.settings = bytearray(settings[:_CVR_SYNC_SIZE])
        self.device_name = name.encode()
        self.violations = []
        self.is_standby = 0
        self.is_panel_locked = 0
        self.states = [0, 0, 1, 8]
        self._loss = loss
        self._random = random.Random(1)
        self._slots = [None] * _CVR_SLOTS
        self._slot_names = ["leer"] * _CVR_SLOTS
        self._slots[4] = bytes(self.settings)
        self._slot_names[4] = "Alt5"

    def handle(self, data):
        """Packet from the program -> packets of the answer."""
        if len(data) == 10:  # Acknowledgement of a part we sent
            return []
        if data[4] < 1:
            self.violations.append("packet count 0")
        if self._random.random() < self._loss:
            return []
        message = data[10:]
        length = struct.unpack(">H", message[-3:-1])[0]
        if message[0] != 0x55 or length != len(message) or sum(message[:-1]) & 255 != message[-1]:
            self.violations.append(f"damaged message {message.hex()}")
            return []
        function, control, channel, segment = message[1:5]
        content = message[10:-3]
        if function == _IDENTITY:
            return self._answer(function, self._read(function))
        if function == _SLOTS:
            return [_CVR_RECEIVED, *self._use_slot(control, content)]
        if control == _WRITE:
            self._write(function, channel, segment, message[9], content)
            return [_CVR_RECEIVED]
        return [_CVR_RECEIVED, *self._answer(function, self._read(function))]

    def _use_slot(self, control, content):
        if control != _WRITE:
            names = (name.encode("cp1252").ljust(32, b"\0") for name in self._slot_names)
            return self._answer(_SLOTS, b"".join(names))
        mode, slot = content[:2]
        if mode == _SLOT_SAVE:
            self._slots[slot] = bytes(self.settings)
            self._slot_names[slot] = content[2:34].split(b"\0")[0].decode("cp1252")
        elif mode == _SLOT_LOAD:
            self.settings = bytearray(self._slots[slot] or self.settings)
            name = f"#{slot + 1:02d}.{self._slot_names[slot]}"
            self.settings[_CVR_NAME] = name.encode("cp1252").ljust(32, b"\0")
        else:
            self.violations.append("delete all")
        return []

    def _write(self, function, channel, segment, direction, content):
        if function == _POWER:
            self.is_standby = self.settings[32] = content[0]
        elif function == _PANEL_LOCK:
            self.is_panel_locked = content[0]
        elif function == _DEVICE_NAME:
            self.device_name = bytes(content)
        else:
            self._write_setting(function, channel, segment, direction, content)

    def _write_setting(self, function, channel, segment, direction, content):
        start = _channel_offset(channel)
        if function == _GAIN:
            position = _channel_offset(4) + 120 + 4 * channel
        elif function == _MIXER:
            position = start + 24 + 5 * segment
        elif function in _FILTER_OFFSETS:
            side = 226 if direction else 85
            position = start + side + 14 * segment + _FILTER_OFFSETS[function]
        elif (function, direction) in _CVR_OFFSETS:
            position = start + _CVR_OFFSETS[(function, direction)]
        else:
            self.violations.append((function, direction))
            return
        if function == _RMS_LIMIT and self._is_above_peak(start, content):
            return  # The amplifier silently ignores it
        self.settings[position : position + len(content)] = content
        name = bytes(self.settings[_CVR_NAME])
        if not name.startswith(b"(M)"):
            self.settings[_CVR_NAME] = (b"(M)" + name)[:32]

    def _is_above_peak(self, start, content):
        peak = struct.unpack_from("<f", self.settings, start + 76)[0]
        return struct.unpack("<f", content)[0] > peak / math.sqrt(2) + 0.1

    def _read(self, function):
        if function == _IDENTITY:
            firmware = b"00000000-106119-DSP-3004".ljust(32, b"\0")
            return firmware + self.device_name.ljust(32, b"\0") + bytes(15)
        if function == _READINGS:
            return self._create_readings()
        if function == _SYNC:
            return bytes(self.settings)
        if function == _POWER:
            return bytes([self.is_standby])
        if function == _PANEL_LOCK:
            return bytes([self.is_panel_locked])
        self.violations.append(function)
        return b""

    def _create_readings(self):
        now = time.time()
        level = abs(math.sin(now * 5)) * (1 if now % 60 < 40 else 0.3)
        volts = (8 + 14 * level, 12 + 50 * level, 9 + 13 * level, 11 + 48 * level)
        for_channels = enumerate(volts)
        output = [0 if self._is_silent(channel) else value for channel, value in for_channels]
        return b"".join(
            (
                struct.pack("<5f", 41, 40, 42, 41, 38),  # Temperatures
                struct.pack("<4f", *output),
                bytes(16),  # Amperes
                bytes(self.states),
                struct.pack("<4f", 0.6 + 0.9 * level, 0.5 + 0.8 * level, 0.1, 0),  # Input
                struct.pack("<4f", 0, max(0, level * 4 - 3), 0, 0),  # Limiter
                bytes([1, 1, 1, 0]),  # Clip
            )
        )

    def _is_silent(self, channel):
        return self.is_standby or not self.settings[_channel_offset(channel) + 48]

    @staticmethod
    def _answer(function, content):
        origin = 3 if function == _IDENTITY else 0x20
        message = bytes([0x55, function, 1, origin, 0x0A, 0, 0, 0, 0, 0]) + content
        message += struct.pack(">H", len(message) + 3)
        message += bytes([sum(message) & 255])
        starts = range(0, len(message), _CVR_PART_SIZE)
        parts = [message[start : start + _CVR_PART_SIZE] for start in starts]
        size = len(parts[-1])
        return [
            struct.pack(
                "<HhBhBBB",
                _CVR_MAGIC,
                _CVR_MODEL,
                len(parts),
                size,
                number,
                0,
                _CVR_LAST_HEADER_BYTE,
            )
            + part
            for number, part in enumerate(parts, 1)
        ]


# ---------- IPD ----------

_IPD_MASK = bytes.fromhex("e92d62d77b2a6317b284c89664324d2b365a1f2b7bead3b1418503401753fb01")
_READ, _VALUE, _CHECKSUM = 3, 5, 9
_IPD_SLOTS = 100
_EMPTY_NAME = b"Empty".ljust(16)

_SLOT_NUMBER = (9, 18, 0, 0)
_PRESET_NAME = (9, 16, 0, 0)
_IPD_DEVICE_NAME = (13, 16, 0, 0)
_RIGHTS = (13, 30, 0, 0)
_STATUS = (13, 35, 0, 0)
_LOAD, _SAVE, _STANDBY, _ON = ((11, 26, 0, number) for number in (1, 2, 4, 5))
_OUTPUT_LINK = (10, 25, 128, 2)
_NOT_LINKED_BLOCKS = (1, 7, 8, 10, 14)
_MAY_CHANGE = 2
_ALL_RIGHTS = 0x0F
_IPD_MUTES = ((7, 14, 128, 0), (7, 14, 129, 0))
# Measured at the amplifier, see ampcontrol/protocol/observed_amp.py and ipd/observer.py
_IGNORES_MUTES_S = 7
_STORES_MUTES_AFTER_S = 9


def _mask(data):
    return bytes(byte ^ _IPD_MASK[i % 32] for i, byte in enumerate(data))


def _xor(data, start):
    for byte in data:
        start ^= byte
    return start


class IpdSimulator:
    def __init__(
        self,
        settings,
        refusals=0.1,
        name="IPD",
        *,
        late=0,
        starts_slowly=False,
        slot_rights=None,
        ignored=(),
    ):
        """late: an answer carries the value that was asked so many packets before.
        starts_slowly: after power-on it ignores mutes for 7 s. It starts with the settings that it
        had after the last 9 s without packets.
        slot_rights: {slot: rights} of locked presets. ignored: addresses that it does not take.
        """
        self.late = late
        self.ignored = set(ignored)
        self.cuts = []
        """[(address, value, is it taken)]: the connection tears once at each of these packets."""
        self.is_offline = False
        self.open_seconds = 0.0
        """So long an output was open, up to the last packet."""
        self._starts_slowly = starts_slowly
        self._slot_rights = slot_rights or {}
        self._stored_settings = dict(settings)
        self._last_packet_time = time.monotonic()
        self._power_on_time = None
        self.settings = dict(settings)
        self.device_name = name.encode().ljust(16)
        self.violations = []
        self.rights = _ALL_RIGHTS
        self.is_standby = False
        self.preset_name = b"CA1215_Top80".ljust(16)
        self._refusals = refusals
        self._factory_settings = dict(settings)
        self._slot = 6
        self._slots = {self._slot: dict(settings)}
        self._slot_names = {self._slot: self.preset_name}

    def connect(self):
        """New connection. Returns the function that answers its packets."""
        if self.is_offline:
            raise ConnectionRefusedError("offline")
        connection = _IpdConnection(self, self._refusals)
        return connection.handle

    def store_slot(self, slot, name, settings):
        self._slots[slot] = dict(settings)
        self._slot_names[slot] = name.encode().ljust(16)

    def slot_content(self, slot):
        """(name, settings)"""
        return self._slot_names[slot].decode().strip(), self._slots[slot]

    def open_outputs(self):
        return [not self.is_standby and self.settings[address] == b"\0" for address in _IPD_MUTES]

    def note_packet(self):
        now = time.monotonic()
        pause = now - self._last_packet_time
        if any(self.open_outputs()):
            self.open_seconds += pause
        if pause >= _STORES_MUTES_AFTER_S:
            self._stored_settings = dict(self.settings)
        self._last_packet_time = now

    def switch_power(self, *, turn_on):
        """Also for the button at the amplifier."""
        if turn_on and self.is_standby and self._starts_slowly:
            self.settings = dict(self._stored_settings)
            self._power_on_time = time.monotonic()
        self.is_standby = not turn_on

    def _ignores(self, address):
        is_starting = (
            self._power_on_time is not None
            and time.monotonic() - self._power_on_time < _IGNORES_MUTES_S
        )
        return address in self.ignored or (is_starting and address in _IPD_MUTES)

    def read(self, address):
        if address[:2] == (9, 16) and address[2]:
            return self._slot_names.get(address[2], _EMPTY_NAME)
        special = {
            _STATUS: struct.pack(">L", 1 | (4 if self.is_standby else 0)),
            _RIGHTS: bytes([self.rights]),
            _IPD_DEVICE_NAME: self.device_name,
            _SLOT_NUMBER: struct.pack(">L", self._slot),
            _PRESET_NAME: self.preset_name,
        }
        return special.get(address) or self.settings[address]

    def write(self, address, value):
        if self._ignores(address):
            return
        is_pressed = value == b"\1"  # Commands are sent like a button: 1, then 0
        if address == _SLOT_NUMBER:
            self._slot = struct.unpack(">L", value)[0]
        elif address == _PRESET_NAME:
            self.preset_name = value
        elif address == _IPD_DEVICE_NAME:
            self.device_name = value
        elif address in (_LOAD, _SAVE, _STANDBY, _ON):
            if is_pressed:
                self._run_command(address)
        elif address not in self.settings:
            self.violations.append(address)
        elif self.rights & _MAY_CHANGE:
            self._write_setting(address, value)

    def _run_command(self, address):
        if address == _LOAD:
            self.settings = dict(self._slots.get(self._slot, self._factory_settings))
            factory_name = b"Factory Default".ljust(16)
            self.preset_name = self._slot_names.get(self._slot, factory_name)
            self.rights = self._slot_rights.get(self._slot, _ALL_RIGHTS)
        elif address == _SAVE:
            self._slots[self._slot] = dict(self.settings)
            self._slot_names[self._slot] = self.preset_name
        else:
            self.switch_power(turn_on=address == _ON)

    def _write_setting(self, address, value):
        self.settings[address] = value
        block, member, place, number = address
        if block == 10 and value == b"\1":  # Linking copies A to B once
            for other in list(self.settings):
                if other[2] == place and other[0] not in _NOT_LINKED_BLOCKS:
                    copy = (other[0], other[1], place + 1, other[3])
                    self.settings[copy] = self.settings[other]
        is_linked = self.settings[_OUTPUT_LINK] == b"\1" and place in (128, 129)
        if is_linked and block not in _NOT_LINKED_BLOCKS:
            self.settings[(block, member, 257 - place, number)] = value


class _IpdConnection:
    def __init__(self, amp, refusals):
        self._amp = amp
        self._refusals = refusals
        self._random = random.Random(3)
        self._counter = 7
        self._is_cut = False
        self._questions = []
        """[(address, value)] that were not answered yet."""

    def handle(self, data):
        if self._is_cut:
            raise ConnectionResetError("cut")
        self._amp.note_packet()
        if data[:4] != b"\5DDJ" or _xor(data[:-1], 170) != data[-1]:
            self._amp.violations.append(data.hex())
            return b""
        operation, _, *address = _mask(data[4:-5])[:6]
        value = _mask(data[4:-5])[6:]
        self._counter = self._counter % 255 + 1
        ending = bytes([data[-2], self._counter]) + b"Q"
        if self._random.random() < self._refusals:
            return b"DDN" + bytes(36) + ending
        address = tuple(address)
        content = self._create_levels()
        if operation == _READ:
            self._questions.append((address, self._amp.read(address)))
        else:
            self._write(address, value)
        if len(self._questions) > self._amp.late:
            answered, old_value = self._questions.pop(0)
            content += self._pack(_VALUE, bytes(answered) + old_value)
        content += bytes([_CHECKSUM, _xor(content, 213)])
        return b"DDA" + _mask(content.ljust(36, b"\0")) + ending

    def _write(self, address, value):
        cut = next((cut for cut in self._amp.cuts if cut[:2] == (address, value)), None)
        if not cut or cut[2]:
            self._amp.write(address, value)
        if cut:
            self._amp.cuts.remove(cut)
            self._is_cut = True
            raise ConnectionResetError("cut")

    @staticmethod
    def _pack(operation, content):
        return bytes([operation, len(content) + 2]) + content

    def _create_levels(self):
        now = time.time()
        levels = bytes(int(8 + 9 * math.sin(now * speed)) & 255 for speed in (3, 2.6))
        return self._pack(1, levels) + self._pack(2, levels) + self._pack(8, b"\0\2")


# ---------- Servers ----------


def serve_cvr(simulator, ip, port, answer_port):
    """Answer UDP packets in a thread. The real amplifier always answers to a fixed port."""
    server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    server.bind((ip, port))

    def run():
        while True:
            data, (sender, _) = server.recvfrom(4096)
            for part in simulator.handle(data):
                server.sendto(part, (sender, answer_port))

    threading.Thread(target=run, daemon=True).start()


def serve_ipd(simulator, ip, port):
    """Answer TCP connections in threads."""
    server = socket.create_server((ip, port))

    def answer(connection):
        handle = simulator.connect()
        while True:
            try:
                data = connection.recv(4096)
            except OSError:
                return
            if not data:
                return
            connection.sendall(handle(data))

    def accept():
        while True:
            connection, _ = server.accept()
            threading.Thread(target=answer, args=(connection,), daemon=True).start()

    threading.Thread(target=accept, daemon=True).start()
