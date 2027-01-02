# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Frames of the IPD: masked content with checksums.

The amplifier answers every packet with a frame. "DDA": accepted, "DDN": refused, mostly because
the packet came too soon after the last one. A frame holds levels and values, often of an earlier
question.
"""

import struct
from typing import NamedTuple

from ...formats.ipd_addresses import PRESET_ADDRESSES, PRESET_NAME, TEXT_SIZE, VALUE_FORMATS
from .addresses import BUTTONS, DEVICE_NAME, PRESSED, RELEASED, SLOT_NUMBER, SLOTS

_MASK = bytes.fromhex("e92d62d77b2a6317b284c89664324d2b365a1f2b7bead3b1418503401753fb01")
_PACKET_START = b"\x05DDJ"
_PACKET_CHECKSUM_START = 170
_FRAME_CHECKSUM_START = 213
MIN_FRAME_SIZE = 42
_MAX_FRAME_SIZE = 1500

_OPERATION_END = 0
_OPERATION_READ = 3
_OPERATION_WRITE = 4
_OPERATION_VALUE = 5
_OPERATION_CHECKSUM = 9


class Levels:
    """Operations that carry one level in dB for each channel."""

    INPUT = 1
    OUTPUT = 2
    INPUT_REDUCTION = 7
    REDUCTION = 8
    RAW = 11

    ALL = (INPUT, OUTPUT, INPUT_REDUCTION, REDUCTION, RAW)


def _mask(data):
    return bytes(byte ^ _MASK[i % len(_MASK)] for i, byte in enumerate(data))


def _checksum(data, start):
    for byte in data:
        start ^= byte
    return start


# ---------- Building ----------


def _build(content, hardware_id, packet_id):
    packet = _PACKET_START + _mask(content) + bytes([253, hardware_id, 255, packet_id])
    return packet + bytes([_checksum(packet, _PACKET_CHECKSUM_START)])


def read_packet(address):
    """Returns a function that builds the packet with the numbers of the connection."""
    content = bytes([_OPERATION_READ, 7, *address]) + b"j"
    return lambda hardware_id, packet_id: _build(content, hardware_id, packet_id)


def _has_right_size(address, value):
    """value: of a setting in PRESET_ADDRESSES"""
    format_, _ = VALUE_FORMATS[address[1]]
    return len(value) == struct.calcsize(format_)


def _is_allowed(address, value):
    if address in PRESET_ADDRESSES:
        return _has_right_size(address, value)
    if address in BUTTONS:
        return value in (PRESSED, RELEASED)
    if address in (PRESET_NAME, DEVICE_NAME):
        return len(value) == TEXT_SIZE
    return address == SLOT_NUMBER and 1 <= struct.unpack(">L", value)[0] <= SLOTS


def write_packet(address, value):
    """Like read_packet(). Refuses everything that is not needed, for example passwords,
    network settings, firmware and factory reset."""
    if not _is_allowed(address, value):
        raise ValueError(f"writing {address} is not allowed")
    content = bytes([_OPERATION_WRITE, 6 + len(value), *address]) + value
    return lambda hardware_id, packet_id: _build(content, hardware_id, packet_id)


# ---------- Parsing ----------


class Frame(NamedTuple):
    is_accepted: bool
    packet_id: int  # Of the packet it answers
    hardware_id: int  # For the next packet
    values: dict  # {address: bytes}, and {(operation of Levels,): bytes}


class _FrameError(ValueError):
    pass


def _restore_first_operation(content):
    """The amplifier sometimes sends the first byte as 0. The rest shows what it was."""
    if content[0] != _MASK[0]:
        return content
    size = content[1]
    if size == _FRAME_CHECKSUM_START:
        operation = _OPERATION_CHECKSUM
    else:
        next_operation = content[size] if size < len(content) else None
        operation = {Levels.OUTPUT: Levels.INPUT, Levels.REDUCTION: Levels.INPUT_REDUCTION}.get(
            next_operation, _OPERATION_VALUE
        )
    return bytes([operation]) + content[1:]


def _parse_content(masked):
    if masked[:2] == b"\0\0":
        return {}
    content = _restore_first_operation(_mask(masked))
    values = {}
    position = 0
    while position + 1 < len(content):
        operation, size = content[position], content[position + 1]
        if operation == _OPERATION_CHECKSUM:
            if _checksum(content[:position], _FRAME_CHECKSUM_START) != size:
                raise _FrameError("wrong checksum")
            return values
        is_known = operation == _OPERATION_VALUE or operation in Levels.ALL
        if not is_known or size < 3 or position + size > len(content):
            break
        entry = content[position + 2 : position + size]
        if operation in Levels.ALL:
            values[(operation,)] = entry
        elif size > 6:
            address, value = tuple(entry[:4]), entry[4:]
            # A wrong size cannot be decoded. Without this value the question is asked again
            if address not in PRESET_ADDRESSES or _has_right_size(address, value):
                values[address] = value
        position += size
    raise _FrameError("incomplete frame")


class FrameBuffer:
    """Cuts the TCP stream into frames."""

    def __init__(self):
        self._data = b""

    def add(self, data):
        """Yield all frames that are complete now."""
        self._data += data
        while True:
            frame = self._next_frame()
            if not frame:
                return
            yield frame

    def _next_frame(self):
        while True:
            start = self._data.find(b"DD")
            if start < 0:
                self._data = self._data[-1:]
                return None
            self._data = self._data[start:]
            if len(self._data) < MIN_FRAME_SIZE:
                return None
            frame = self._take_refusal() or self._take_accepted()
            if frame:
                return frame
            if self._may_become_complete():
                return None
            self._data = self._data[2:]  # Not a frame, look for the next start

    def _may_become_complete(self):
        return (
            self._data[2:3] == b"A"
            and len(self._data) < _MAX_FRAME_SIZE
            and self._data.find(b"DD", MIN_FRAME_SIZE) < 0
        )

    def _take_refusal(self):
        frame = self._data[:MIN_FRAME_SIZE]
        if frame[2:3] != b"N" or frame[-1:] != b"Q":
            return None
        self._data = self._data[MIN_FRAME_SIZE:]
        return Frame(False, frame[-3], frame[-2], {})

    def _take_accepted(self):
        """Longer frames are possible, so try every "Q" as the end until the checksum fits."""
        if self._data[2:3] != b"A":
            return None
        for size in range(MIN_FRAME_SIZE, len(self._data) + 1):
            if self._data[size - 1 : size] != b"Q":
                continue
            frame = self._data[:size]
            try:
                values = _parse_content(frame[3:-3])
            except _FrameError:
                continue
            self._data = self._data[size:]
            return Frame(True, frame[-3], frame[-2], values)
        return None
