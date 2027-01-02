# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Jobs of the setup page at one CVR."""

import base64
import re
import struct
import time

from ...errors import UserError
from ...formats import cvr
from ..backups import store_preset
from ..device import Device, check_saved, check_slot_is_free, encode_device_name, ignore_report
from ..environment import environment
from ..transfer_risks import find_risks, require_agreement
from . import packets
from .loudness import largest_increase
from .packets import SLOT_NAME_FIELD_SIZE, SLOTS, Function
from .readings import decode_identity, decode_name

_MAX_ROUNDS = 8
_ATTEMPTS = 4
_PACKET_PAUSE_S = 0.004
_PACKETS_PER_BURST = 12
_BURST_PAUSE_S = 0.02
_BUSY_START_S = 0.3
_MAX_SLOT_NAME_LENGTH = 24
_DEVICE_NAME_SIZE = 32
_ALL_MUTED = [{"open": 0}] * cvr.CHANNELS
_EMPTY_SLOT = "leer"


def _encode_slot_name(name):
    """Only what reads back the same, otherwise nobody can tell whether it was saved."""
    encoded = name.encode("cp1252", "replace")
    is_readable = decode_name(encoded) == name and name.lower() != _EMPTY_SLOT
    if not 1 <= len(encoded) <= _MAX_SLOT_NAME_LENGTH or not is_readable:
        raise UserError("Name: 1 bis 24 Zeichen, ohne Emoji und Sonderzeichen, nicht „leer“")
    return encoded


def find_differences(data, wanted):
    """[(channel, field)] where the settings differ. wanted: for each channel {field: value}."""
    return [
        (channel, field)
        for channel, values in enumerate(wanted)
        for field, value in values.items()
        if not cvr.is_same_value(field, cvr.read_raw(data, field, channel), value)
    ]


def _name_differences(differences, limit):
    return ", ".join(f"Kanal {channel + 1} {field}" for channel, field in differences[:limit])


def preset_values(preset, check_limiters=True):
    return [
        cvr.channel_values(channel, index, check_limiters)
        for index, channel in enumerate(preset["kanaele"])
    ]


def _with_total_level(channels):
    """Gain and volume moved into the trim: largest_increase is made for what can be changed
    live, and that is only the trim."""
    return [
        {
            **values,
            "trim": values["trim"] + values["gain"] + values["volume"],
            "gain": 0,
            "volume": 0,
        }
        for values in channels
    ]


def _is_empty(channels):
    """Nobody has set anything yet, apart from names and mutes."""
    neutral = preset_values(cvr.neutral_preset())
    return all(
        cvr.is_same_value(field, values[field], value)
        for values, neutral_values in zip(channels, neutral)
        for field, value in neutral_values.items()
        if field not in ("name", "open")
    )


def _find_risks(data, preset, opened):
    """data: settings of the amplifier before the transfer."""
    wanted = preset_values(preset)
    current = [
        {field: cvr.read_raw(data, field, channel) for field in cvr.FIELDS}
        for channel in range(cvr.CHANNELS)
    ]
    before, after = _with_total_level(current), _with_total_level(wanted)
    return find_risks(
        cvr.read_preset(data),
        preset,
        opened,
        largest_increase=lambda output: largest_increase(before, after, output),
        is_empty=_is_empty(wanted),
    )


class CvrDevice(Device):
    amp_type = "CVR"

    def __init__(self, ip, report=ignore_report):
        super().__init__(ip, report)
        self._connection = environment.connect_cvr()

    def close(self):
        self._connection.close()

    # ---------- Reading ----------

    def read_settings(self):
        for _ in range(_ATTEMPTS):
            answer = self._connection.request(self.ip, Function.ALL_SETTINGS, wait=1.5, attempts=2)
            if answer and len(answer.content) == cvr.SYNC_SIZE:
                return answer.content
        raise UserError(f"CVR {self.ip} antwortet nicht. Eingeschaltet? CVR-Software geschlossen?")

    def _describe(self, data):
        preset = cvr.read_preset(data)
        preset["aus_amp"] = self.ip
        return preset

    def read_preset(self):
        return self._describe(self.read_settings())

    def read_readings(self):
        """Content of one answer, or None. Used by the live connection."""
        answer = self._connection.request(self.ip, Function.READINGS, wait=0.4, attempts=1)
        return answer.content if answer else None

    def _query(self, function, min_size=1):
        for _ in range(_ATTEMPTS):
            self._connection.send(self.ip, packets.build_query(function))
            end = time.time() + 1
            answer = self._connection.receive_answer(self.ip, function, end, min_size)
            if answer:
                return answer.content
        raise UserError(f"Die CVR antwortet nicht auf die Abfrage 0x{function:02X}")

    def _read_mutes(self):
        data = self.read_settings()
        return [cvr.read_raw(data, "open", channel) for channel in range(cvr.CHANNELS)]

    # ---------- Writing settings ----------

    def send_setting(self, channel, field, value):
        self._connection.send(self.ip, packets.build_setting(field, channel, value))
        time.sleep(_PACKET_PAUSE_S)

    def _write(self, wanted, text):
        """Send the differences and read everything back, until it is right.

        Returns (settings, number of differences at the beginning).
        """
        data = self.read_settings()
        first_count = None
        for attempt in range(_MAX_ROUNDS):
            differences = find_differences(data, wanted)
            if first_count is None:
                first_count = len(differences)
            if not differences:
                return data, first_count
            progress = 1 - len(differences) / max(1, first_count)
            self.report(f"{text}: noch {len(differences)} Werte", progress)
            # The highest RMS limit depends on the peak limiter, so the peak limiter comes first
            differences.sort(key=lambda difference: difference[1].startswith("rms"))
            for number, (channel, field) in enumerate(differences, 1):
                self.send_setting(channel, field, wanted[channel][field])
                if number % _PACKETS_PER_BURST == 0:
                    time.sleep(_BURST_PAUSE_S)
            time.sleep(0.05 + 0.1 * attempt)
            data = self.read_settings()
        names = _name_differences(find_differences(data, wanted), 8)
        raise UserError("Diese Werte nimmt die CVR nicht an: " + names)

    def _mute(self):
        self._write(_ALL_MUTED, "Stumm schalten")

    @staticmethod
    def _find_unwritable_differences(preset, data):
        """Differences in settings without a proven write command."""
        basis = base64.b64decode(preset["basis"])
        names = []
        for channel in range(cvr.CHANNELS):
            start = cvr.CHANNELS_OFFSET + cvr.CHANNEL_SIZE * channel
            for name, (offset, format_) in cvr.READ_ONLY_FIELDS.items():
                wanted = struct.unpack_from(format_, basis, start + offset)
                if wanted != struct.unpack_from(format_, data, start + offset):
                    names.append(f"Kanal {channel + 1} {name}")
        return names

    def send_preset(self, preset, *, mute="vorher", agreed_risks=()):
        """mute: "vorher" as before, "stumm" all muted, "preset" as in the preset.

        Asks with LOUDER_ERROR, before anything is changed, if there are other risks than agreed.
        """
        wanted = preset_values(preset)
        before = self.read_settings()
        opened = {
            "vorher": [cvr.read_raw(before, "open", channel) for channel in range(cvr.CHANNELS)],
            "stumm": [0] * cvr.CHANNELS,
            "preset": [values["open"] for values in wanted],
        }[mute]
        require_agreement(_find_risks(before, preset, opened), agreed_risks)
        unwritable = self._find_unwritable_differences(preset, before)
        backup = store_preset(self.ip, cvr.read_preset(before), "vor_Uebertragung")
        for values in wanted:
            values["open"] = 0
        self.report("Ausgänge stumm", 0)
        self._mute()
        _, written = self._write(wanted, "Schreiben")
        opened = self._allowed_to_open(opened)
        self._write([{"open": is_open} for is_open in opened], "Mute")
        for values, is_open in zip(wanted, opened):
            values["open"] = is_open
        differences = find_differences(self.read_settings(), wanted)
        if differences:
            raise UserError(
                f"Nach dem Schreiben weichen {len(differences)} Werte ab. "
                f"Der Stand von vorher liegt in sicherung/{backup}"
            )
        return {
            "geschrieben": written,
            "geprueft": sum(len(values) for values in wanted),
            "sicherung": backup,
            "offen": [bool(is_open) for is_open in opened],
            "warnungen": [f"{name} konnte ich nicht übertragen" for name in unwritable],
        }

    # ---------- Name, lock, standby ----------

    def _is_on(self):
        return self._query(Function.POWER)[-1] == 0

    def change_device(self, *, name=None, lock=None):
        """Name of the amplifier and lock of its front panel. None: only read."""
        encoded = None
        if name is not None:
            encoded = encode_device_name(name, _DEVICE_NAME_SIZE, b"\0")
        for _ in range(_ATTEMPTS):
            current_name = decode_identity(self._query(Function.IDENTITY, min_size=64))
            is_locked = self._query(Function.PANEL_LOCK)[0] != 0
            wrong = []
            if encoded and current_name != name.strip():
                wrong.append("den Namen")
                self._send_command(Function.DEVICE_NAME, encoded)
            if lock is not None and is_locked != lock:
                wrong.append("die Sperre")
                self._send_command(Function.PANEL_LOCK, bytes([int(lock)]))
            if not wrong:
                return {"name": current_name, "sperre": is_locked, "an": self._is_on()}
            time.sleep(environment.cvr_pause_s / 10)
        raise UserError(f"Die CVR hat {' und '.join(wrong)} nicht übernommen")

    def _send_command(self, function, content):
        self._connection.send(self.ip, packets.build_command(function, content))

    def switch_power(self, *, turn_on=None):
        """On or standby; the network stays on. Muted afterwards. None: only read."""
        if turn_on is not None and turn_on != self._is_on():
            self._mute()
            self._send_power_command(turn_on)
            self._mute()
        return {"an": self._is_on()}

    def _send_power_command(self, turn_on):
        # After waking up the CVR reports faults for about 4 s
        pause = environment.cvr_pause_s * (1 if turn_on else 0.3)
        for _ in range(_ATTEMPTS):  # A packet can get lost, and the command may come twice
            self._send_command(Function.POWER, bytes([int(not turn_on)]))
            time.sleep(pause)
            if self._is_on() == turn_on:
                return
        raise UserError("Die CVR hat nicht geschaltet")

    # ---------- Preset slots ----------

    def read_active_slot(self):
        match = re.search(r"#(\d\d)\.", cvr.read_reported_name(self.read_settings()))
        slot = int(match[1]) if match else 0
        return slot if 1 <= slot <= SLOTS else None

    def read_slot_names(self):
        """40 names, '' for empty slots."""
        size = SLOTS * SLOT_NAME_FIELD_SIZE
        for _ in range(_ATTEMPTS):  # The long answer comes in many parts, any can get lost
            self._connection.send(self.ip, packets.build_slot_list_query())
            end = time.time() + 2
            answer = self._connection.receive_answer(self.ip, Function.SLOTS, end, size)
            if answer:
                content = answer.content[-size:]
                starts = range(0, size, SLOT_NAME_FIELD_SIZE)
                names = [decode_name(content[i : i + SLOT_NAME_FIELD_SIZE]) for i in starts]
                return ["" if name.lower() == _EMPTY_SLOT else name for name in names]
        raise UserError("Die CVR liefert ihre Platznamen nicht")

    def _wait_until_idle(self):
        """The CVR answers questions only after it has loaded (1.2 s) or saved (0.9 s, both
        measured, REVIEW R-113). So the first answer tells that it has finished."""
        pause = min(_BUSY_START_S, environment.cvr_pause_s)
        for _ in self._connection.receive(time.time() + pause):
            pass
        wait = environment.cvr_pause_s
        self._connection.request(self.ip, Function.ALL_SETTINGS, wait=wait, attempts=1)

    def _load(self, slot):
        for _ in range(3):
            self.report(f"Platz {slot} laden", 0.3)
            self._connection.send(self.ip, packets.build_load_slot(slot))
            self._wait_until_idle()
            data = self.read_settings()
            if cvr.read_reported_name(data).startswith(f"#{slot:02d}."):
                return data
        raise UserError(f"Platz {slot} wurde nicht geladen")

    def load_slot(self, slot, *, mute="vorher"):
        """CAUTION: the CVR opens its outputs as stored in the slot until they are muted again."""
        opened = self._read_mutes()
        try:
            preset = self._describe(self._load(slot))
        except (UserError, OSError):
            self._mute()  # Nobody knows what is loaded now
            raise
        if mute != "preset":
            wanted = self._allowed_to_open(opened) if mute == "vorher" else [0] * cvr.CHANNELS
            self._write([{"open": is_open} for is_open in wanted], "Mute")
        return preset

    def save_slot(self, preset, slot, name, *, replaced_name=None):
        """Send a preset and save it. replaced_name: what the user agreed to overwrite."""
        name = name.strip()
        encoded_name = _encode_slot_name(name)
        old_names = self.read_slot_names()
        check_slot_is_free(old_names, slot, replaced_name)
        backup = None
        old_name = old_names[slot - 1]
        if old_name:
            old_preset = self.load_slot(slot, mute="stumm")
            backup = store_preset(self.ip, old_preset, f"Platz{slot:02d}_{old_name}")
        result = self.send_preset(preset, mute="stumm")
        # The slot stores the mutes, too. So they have to be right for a moment
        opened = [{"open": int(bool(channel["offen"]))} for channel in preset["kanaele"]]
        self.report(f"Speichern auf Platz {slot}", 0.9)
        self._check_may_open()
        try:
            self._write(opened, "Mute fürs Speichern")
            new_names = self._save(slot, encoded_name)
        finally:
            self._mute()
        check_saved(old_names, new_names, slot, name)
        self._check_slot(preset, slot)
        return {
            **result,
            "platz": slot,
            "name": name,
            "alt": backup,
            "offen": [False] * cvr.CHANNELS,
        }

    def _save(self, slot, encoded_name):
        """Returns the names of all slots afterwards. The command can get lost."""
        for _ in range(3):
            self._connection.send(self.ip, packets.build_save_slot(slot, encoded_name))
            self._wait_until_idle()
            names = self.read_slot_names()
            if names[slot - 1] == decode_name(encoded_name):
                break
        return names

    def _check_slot(self, preset, slot):
        """Load the slot again and compare everything."""
        try:
            loaded = self.load_slot(slot, mute="preset")
        finally:
            self._mute()
        data = base64.b64decode(loaded["basis"])
        differences = find_differences(data, preset_values(preset))
        if differences:
            names = _name_differences(differences, 6)
            raise UserError("Der Platz enthält andere Werte als das Preset: " + names)
