# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Addresses that do not belong to a preset, and commands."""

from ...formats.ipd_addresses import CHANNELS, OUTPUT, Block, Member

SLOTS = 100

SLOT_NUMBER = (Block.PRESET, Member.SLOT, 0, 0)
DEVICE_NAME = (Block.DEVICE, Member.TEXT, 0, 0)
RIGHTS = (Block.DEVICE, Member.RIGHTS, 0, 0)
STATUS = (Block.DEVICE, Member.STATUS, 0, 0)

# Commands work like buttons: write 1, wait, write 0
LOAD_SLOT = (Block.COMMAND, Member.BUTTON, 0, 1)
SAVE_SLOT = (Block.COMMAND, Member.BUTTON, 0, 2)
STANDBY = (Block.COMMAND, Member.BUTTON, 0, 4)
POWER_ON = (Block.COMMAND, Member.BUTTON, 0, 5)
BUTTONS = (LOAD_SLOT, SAVE_SLOT, STANDBY, POWER_ON)
PRESSED = b"\1"
RELEASED = b"\0"

OUTPUT_MUTES = tuple((Block.MUTE, Member.MUTED, OUTPUT + channel, 0) for channel in range(CHANNELS))
MUTED = b"\1"

# Bits in the last byte of STATUS
_STANDBY_BIT = 0x04
_PROTECTION_BIT = 0x20


def slot_name(slot):
    """Address of the name of a slot, 1 to 100. The loaded preset has the number 0."""
    return (Block.PRESET, Member.TEXT, slot, 0)


def is_standby(status):
    return bool(status[-1] & _STANDBY_BIT)


def is_protecting(status):
    return bool(status[-1] & _PROTECTION_BIT)


def decode_text(data):
    return data.split(b"\0")[0].decode("latin1").strip()
