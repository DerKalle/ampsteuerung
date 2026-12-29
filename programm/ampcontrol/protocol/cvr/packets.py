# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Packets of the CVR.

A packet has a header of 10 bytes and one message, or a part of a long message. Received parts
have to be acknowledged. Only the functions listed here can be sent. Firmware, network settings and
"delete all" are left out on purpose.
"""

import struct
from typing import NamedTuple

from ...formats import cvr

_MAGIC = 0xD903
_HEADER_FORMAT = "<HhBhBBB"  # Magic, model, parts, size of last part, number, state, unused
HEADER_SIZE = 10
_ACKNOWLEDGED = 1

_START = 0x55
_WRITE = 1
_QUERY = 2
_MESSAGE_HEAD_SIZE = 10
_MESSAGE_TAIL_SIZE = 3  # Length and checksum

SLOTS = 40
_SLOT_LIST, _SLOT_SAVE, _SLOT_LOAD = 0, 1, 2  # 3 deletes all slots and is never sent
_MAX_SLOT_NAME_SIZE = 28
SLOT_NAME_FIELD_SIZE = 32


class Function:
    IDENTITY = 0x00
    READINGS = 0x06
    POWER = 0x0F
    PANEL_LOCK = 0x11
    ALL_SETTINGS = 0x1B
    SLOTS = 0x3B
    DEVICE_NAME = 0x3C


_QUERIES = (
    Function.IDENTITY,
    Function.READINGS,
    Function.POWER,
    Function.PANEL_LOCK,
    Function.ALL_SETTINGS,
)
_COMMANDS = (Function.POWER, Function.PANEL_LOCK, Function.DEVICE_NAME)


# ---------- Building ----------


def _build(function, control, content=b"", *, channel=0, segment=0, direction=0):
    message = bytes([_START, function, control, channel, segment, 0, 0, 0, 0, direction]) + content
    message += struct.pack(">H", len(message) + _MESSAGE_TAIL_SIZE)
    message += bytes([sum(message) & 0xFF])
    # A part count of 0 would make the amplifier hang (measured), so it is always 1 here
    header = struct.pack(_HEADER_FORMAT, _MAGIC, 0, 1, len(message), 1, 0, 0)
    return header + message


def build_query(function):
    if function not in _QUERIES:
        raise ValueError(f"function {function:#x} is not allowed")
    return _build(function, _QUERY)


def build_command(function, content):
    """Standby, lock of the front panel, or name of the amplifier."""
    if function not in _COMMANDS:
        raise ValueError(f"function {function:#x} is not allowed")
    return _build(function, _WRITE, content)


def build_setting(field, channel, value):
    """Packet that writes one of cvr.FIELDS."""
    _, format_, function, segment, direction = cvr.FIELDS[field]
    content = struct.pack(format_, *(value if isinstance(value, tuple) else (value,)))
    return _build(function, _WRITE, content, channel=channel, segment=segment, direction=direction)


def build_slot_list_query():
    content = bytes([_SLOT_LIST, 0]).ljust(2 + SLOT_NAME_FIELD_SIZE, b"\0")
    return _build(Function.SLOTS, _QUERY, content)


def _build_slot_command(mode, slot, name=b""):
    if type(slot) is not int or not 1 <= slot <= SLOTS:
        raise ValueError(f"slot {slot} does not exist")
    content = bytes([mode, slot - 1]) + name.ljust(SLOT_NAME_FIELD_SIZE, b"\0")
    return _build(Function.SLOTS, _WRITE, content)


def build_load_slot(slot):
    return _build_slot_command(_SLOT_LOAD, slot)


def build_save_slot(slot, name):
    if not 1 <= len(name) <= _MAX_SLOT_NAME_SIZE:
        raise ValueError("invalid slot name")
    return _build_slot_command(_SLOT_SAVE, slot, name)


# ---------- Parsing ----------


class Header(NamedTuple):
    magic: int
    model: int
    part_count: int
    last_part_size: int
    part_number: int
    state: int
    unused: int

    @property
    def is_valid(self):
        return self.magic == _MAGIC

    @property
    def is_acknowledgement(self):
        return self.state == _ACKNOWLEDGED


def parse_header(packet):
    return Header(*struct.unpack(_HEADER_FORMAT, packet[:HEADER_SIZE]))


def build_acknowledgement(packet):
    header = parse_header(packet)
    return struct.pack(_HEADER_FORMAT, *header._replace(state=_ACKNOWLEDGED))


class Message(NamedTuple):
    function: int
    content: bytes


def parse_message(data):
    """Raises ValueError if the message is damaged."""
    if len(data) < _MESSAGE_HEAD_SIZE + _MESSAGE_TAIL_SIZE or data[0] != _START:
        raise ValueError("not a message")
    if sum(data[:-1]) & 0xFF != data[-1]:
        raise ValueError("wrong checksum")
    length = struct.unpack(">H", data[-_MESSAGE_TAIL_SIZE:-1])[0]
    if length != len(data):
        raise ValueError(f"length is {len(data)} instead of {length}")
    return Message(data[1], data[_MESSAGE_HEAD_SIZE:-_MESSAGE_TAIL_SIZE])
