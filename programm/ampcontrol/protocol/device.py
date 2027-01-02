# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""What the devices of both amplifier types have in common."""

import contextlib
import struct

from ..errors import UserError

FAULTS = (UserError, OSError, ValueError, struct.error, KeyError)
"""Everything that can go wrong during a job: no connection, wrong or missing answers."""


def ignore_report(text, progress=0):
    """Default for `report`."""


def encode_device_name(name, size, padding):
    name = name.strip()
    is_printable = all(32 <= ord(character) < 127 for character in name)
    if not 1 <= len(name) <= size or not is_printable:
        raise UserError(f"Gerätename: 1 bis {size} Zeichen, ohne Umlaute")
    return name.encode("ascii").ljust(size, padding)


class Device:
    """Does one job at an amplifier. `report` takes a German text and the progress 0 to 1."""

    amp_type = None

    def __init__(self, ip, report=ignore_report):
        self.ip = ip
        self.report = report
        self.muted_channels = frozenset
        """Returns the outputs that somebody muted since the job began. They must not open."""
        self.may_be_open = False
        """A job failed and the outputs could not be muted afterwards."""

    def _read_mutes(self):
        """For each output whether it is open."""
        raise NotImplementedError

    def find_open_outputs(self):
        """Numbers of the outputs that are open, as read just now. None: no answer."""
        try:
            opened = self._read_mutes()
        except FAULTS:
            return None  # The caller tells the user that nobody knows
        return [number for number, is_open in enumerate(opened, 1) if is_open]

    def _allowed_to_open(self, opened):
        """opened: for each output whether it shall open."""
        muted = self.muted_channels()
        return [int(bool(is_open)) if i not in muted else 0 for i, is_open in enumerate(opened)]

    def _check_may_open(self):
        """Saving a slot opens the outputs for a moment, because it stores the mutes, too."""
        if self.muted_channels():
            raise UserError("Inzwischen wurde stummgeschaltet: nichts gespeichert, bleibt stumm")

    @contextlib.contextmanager
    def silent_reports(self):
        """While a job consists of many smaller ones that would report themselves."""
        report = self.report
        self.report = ignore_report
        try:
            yield
        finally:
            self.report = report


def check_slot_is_free(names, slot, replaced_name):
    """The user confirmed to replace a certain preset. Anything else must not be overwritten."""
    current = names[slot - 1]
    if current and current != replaced_name:
        raise UserError(f"Platz {slot} ist belegt: „{current}“")


def check_saved(old_names, new_names, slot, name):
    """After saving, the slot has the new name and all others have their old one."""
    others = [
        number
        for number, (old, new) in enumerate(zip(old_names, new_names), 1)
        if number != slot and old != new
    ]
    if new_names[slot - 1] != name or others:
        changed = f", verändert auch {others}" if others else ""
        raise UserError(
            f"Speichern nicht bestätigt: Platz {slot} heißt „{new_names[slot - 1]}“{changed}"
        )
