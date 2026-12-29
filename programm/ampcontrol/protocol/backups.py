# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Backups: automatic ones before every change, and whole amplifiers with all slots."""

import json
import os
import re
import struct
import time

from ..errors import UserError
from ..formats.library import BACKUP_FORMAT, write_own_format

_MAX_FAILURES_IN_A_ROW = 3
_FAILURES = (UserError, OSError, ValueError, struct.error, KeyError)
_MAX_SLOT_NAME_LENGTH = {"CVR": 24, "IPD": 16}


class AutomaticBackups:
    folder = None
    """Set by the server."""


def store_preset(ip, preset, reason):
    """Keep what was in the amplifier. Returns the file name."""
    os.makedirs(AutomaticBackups.folder, exist_ok=True)
    timestamp = time.strftime("%y%m%d_%H%M%S")
    clean_reason = re.sub(r"[^\w-]", "_", reason)[:40]
    name = f"{timestamp}_{preset['amp']}_{ip.replace('.', '-')}_{clean_reason}.json"
    with open(os.path.join(AutomaticBackups.folder, name), "wb") as file:
        file.write(write_own_format(preset))
    return name


def _read_slots(device, slots, names, report):
    """Returns ({slot: preset}, German fault texts)."""
    presets = {}
    faults = []
    failures_in_a_row = 0
    for position, slot in enumerate(slots):
        name = names[slot - 1]
        progress = position / len(slots)
        report(f"Platz {slot} {name} ({position + 1} von {len(slots)})", progress)
        try:
            preset = device.load_slot(slot, mute="stumm")
            preset["name"] = name
            presets[str(slot)] = preset
            failures_in_a_row = 0
        except _FAILURES as error:
            faults.append(f"Platz {slot}: {error}")
            failures_in_a_row += 1
        if failures_in_a_row == _MAX_FAILURES_IN_A_ROW:
            faults.append("Nach drei Fehlern hintereinander abgebrochen")
            break
    return presets, faults


def back_up_amp(device, *, folder):
    """Write all used slots into one file.

    The amplifier loads every slot for that and is muted afterwards.
    """
    report = device.report
    names = device.read_slot_names()
    slots = [number for number, name in enumerate(names, 1) if name]
    previous = device.read_preset()
    active_slot = device.read_active_slot()
    with device.silent_reports():
        presets, faults = _read_slots(device, slots, names, report)
    report("Vorherigen Stand zurück", 0.99)
    try:
        if active_slot:  # Otherwise the amplifier would show the slot that was read last
            device.load_slot(active_slot, mute="stumm")
        device.send_preset(previous, mute="stumm")
    except UserError as error:
        faults.append(f"Vorheriger Stand: {error}")
    content = {
        "format": BACKUP_FORMAT,
        "amp": device.amp_type,
        "ip": device.ip,
        "zeit": time.strftime("%Y-%m-%d %H:%M"),
        "plaetze": presets,
    }
    timestamp = time.strftime("%y%m%d_%H%M%S")
    name = f"{device.amp_type}_{device.ip.replace('.', '-')}_{timestamp}.json"
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, name), "w", encoding="utf-8") as file:
        json.dump(content, file, ensure_ascii=False)
    return {"datei": name, "anzahl": len(presets), "fehler": faults}


def restore_amp(device, *, backup, slots):
    """Write the chosen slots of a backup. What was in them is stored before."""
    if backup["amp"] != device.amp_type:
        raise UserError(f"Die Sicherung stammt von einem {backup['amp']}")
    report = device.report
    written = []
    faults = []
    for position, slot in enumerate(slots):
        preset = backup["plaetze"][str(slot)]
        name = preset["name"]
        report(f"Platz {slot} {name} ({position + 1} von {len(slots)})", position / len(slots))
        try:
            with device.silent_reports():
                replaced_name = device.read_slot_names()[slot - 1] or None
                short_name = name[: _MAX_SLOT_NAME_LENGTH[device.amp_type]]
                device.save_slot(preset, slot, short_name, replaced_name=replaced_name)
            written.append(slot)
        except (UserError, OSError) as error:
            faults.append(f"Platz {slot}: {error}")
    return {"gut": written, "fehler": faults}
