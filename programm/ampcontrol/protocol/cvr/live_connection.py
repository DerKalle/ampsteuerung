# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Live connection of the setup page: readings, and changes that take effect at once."""

import re
import struct
import threading
import time

from ...errors import UserError
from ...formats import cvr
from ...formats.comparison import LOUDER_LIMIT_DB
from ..backups import store_preset
from ..transfer_risks import LOUDER_ERROR, describe_increase, largest_increase
from .device import CvrDevice, find_differences, preset_values
from .readings import MIN_READINGS_SIZE, decode_readings

_CHANGEABLE_FIELDS = re.compile(
    r"(in|out)[1-8]_(type|hz|db|q)|in_bypass|delay|input_delay|trim|open"
)
_LOCKED_FIELD_NAMES = (
    ("gain", "Gain"),
    ("volume", "Volume"),
    ("invert", "Polarität"),
    ("gate", "Noise Gate"),
    ("name", "Name"),
    ("mix", "Eingangswahl"),
    ("peak", "Limiter"),
    ("rms", "Limiter"),
    ("out_bypass", "EQ eingeschaltet"),
    ("in", "Weichen"),
    ("out", "Weichen"),
)
"""Start of the field -> German name. The first match counts."""

_MAX_ROUNDS = 8
_POLL_PAUSE_S = 0.12
_SILENCE_S = 3
_COMPARE_INTERVAL_S = 2
_IDLE_LIMIT_S = 120
"""If no page asks for so long, the connection is given up."""

_CHANGED_MEANWHILE = "An der Endstufe wurde inzwischen etwas geändert, ich zeige den neuen Stand"


def _describe_locked(fields):
    names = (
        next(name for start, name in _LOCKED_FIELD_NAMES if field.startswith(start))
        for field in fields
    )
    return ", ".join(dict.fromkeys(names))


def _sending_order(change, values):
    """Mute first and open last. Switch a band off before and on after changing it."""
    channel, field = change
    value = values[channel][field]
    if field == "open":
        return 9 if value else 0
    if field == "in_bypass":
        return 1 if value else 8
    if field.endswith("_type"):
        return 8 if value >= 0 else 1
    return 5 if field.endswith("_db") else 4


def _select(changes, values):
    """For each channel {field: value} of the changed fields only."""
    selected = [{} for _ in range(cvr.CHANNELS)]
    for channel, field in changes:
        selected[channel][field] = values[channel][field]
    return selected


class LiveConnection:
    def __init__(self, ip):
        self.ip = ip
        self.is_ended = False
        self._lock = threading.RLock()
        self._device = CvrDevice(ip)
        try:
            data = self._device.read_settings()
        except BaseException:
            self._device.close()
            raise
        self._preset = self._original = cvr.read_preset(data)
        self._was_modified = cvr.read_reported_name(data).startswith("(M)")
        self._backup = store_preset(ip, self._preset, "vor_Live")
        self._revision = 1
        self._preset_number = 1  # Counts how often another preset was loaded
        self._readings = None
        self._fault = ""
        self._last_answer = self._last_request = time.time()
        self._thread = threading.Thread(target=self.run, daemon=True)
        self._thread.start()

    # ---------- Observation ----------

    def _is_needed(self):
        return not self.is_ended and time.time() - self._last_request < _IDLE_LIMIT_S

    def run(self):
        last_comparison = time.time()
        while self._is_needed():
            try:
                with self._lock:
                    self._update_readings()
                    if time.time() - last_comparison > _COMPARE_INTERVAL_S:
                        self._adopt_changes(self._device.read_settings())
                        last_comparison = time.time()
            except (UserError, OSError, ValueError, struct.error) as error:
                self._fault = str(error) or type(error).__name__
                time.sleep(0.5)
            time.sleep(_POLL_PAUSE_S)
        self.is_ended = True
        with self._lock:
            self._device.close()

    def _update_readings(self):
        content = self._device.read_readings()
        if content and len(content) >= MIN_READINGS_SIZE:
            self._readings = decode_readings(content)
            self._last_answer = time.time()
            self._fault = ""
        elif time.time() - self._last_answer > _SILENCE_S:
            self._fault = "Die CVR antwortet nicht"

    def _adopt_changes(self, data):
        """Somebody else changed something? Then the state of the amplifier counts."""
        if not find_differences(data, preset_values(self._preset, check_limiters=False)):
            return
        current = cvr.read_preset(data)
        if current["name"][:20] != self._preset["name"][:20]:
            self._preset_number += 1
            self._original = current
        self._preset = current
        self._revision += 1

    # ---------- Changes ----------

    @staticmethod
    def _find_changes(before, after):
        changes = [
            (channel, field)
            for channel in range(cvr.CHANNELS)
            for field, value in after[channel].items()
            if not cvr.is_same_value(field, before[channel][field], value)
        ]
        forbidden = sorted({f for _, f in changes if not _CHANGEABLE_FIELDS.fullmatch(f)})
        if forbidden:
            names = _describe_locked(forbidden)
            raise UserError("Live gehen nur EQ, Delay, Trim und Mute, nicht: " + names)
        return changes

    @staticmethod
    def _check_loudness(before, after):
        """before, after: presets."""
        increases = [
            (channel, *largest_increase(before, after, channel)) for channel in range(cvr.CHANNELS)
        ]
        louder = [
            f"Kanal {channel + 1} {describe_increase(increase, frequency)}"
            for channel, increase, frequency in increases
            if increase > LOUDER_LIMIT_DB
        ]
        if louder:
            raise UserError(LOUDER_ERROR + "\n".join(louder))

    def write(self, preset, revision, *, is_confirmed=False):
        """Take over the changes of the page. Returns the new revision.

        Asks with LOUDER_ERROR if one step is more than 6 dB louder and not confirmed.
        """
        if self.is_ended:
            raise UserError("Live ist beendet")
        with self._lock:
            if revision != self._revision:
                raise UserError(_CHANGED_MEANWHILE)
            before = preset_values(self._preset, check_limiters=False)
            after = preset_values(preset, check_limiters=False)
            changes = self._find_changes(before, after)
            if not changes:
                return self._revision
            if not is_confirmed:
                self._check_loudness(self._preset, preset)
            data = self._device.read_settings()
            if find_differences(data, _select(changes, before)):
                self._adopt_changes(data)
                raise UserError(_CHANGED_MEANWHILE)
            self._send_changes(changes, after)
            return self._revision

    def _send_changes(self, changes, values):
        def order(change):
            return _sending_order(change, values)

        wanted = _select(changes, values)
        pending = sorted(changes, key=order)
        for attempt in range(_MAX_ROUNDS):
            for channel, field in pending:
                self._device.send_setting(channel, field, values[channel][field])
            time.sleep(0.02 + 0.05 * attempt)
            data = self._device.read_settings()
            pending = sorted(find_differences(data, wanted), key=order)
            if not pending:
                # The reported name changes with the first modification, but it is the same preset
                self._preset = {**cvr.read_preset(data), "name": self._preset["name"]}
                self._revision += 1
                return
        self._adopt_changes(data)
        raise UserError("Die CVR hat nicht alles angenommen, ich zeige den Stand in der Endstufe")

    # ---------- Answers for the page ----------

    def describe(self):
        self._last_request = time.time()
        return {
            "aktiv": not self.is_ended,
            "ip": self.ip,
            "nr": self._revision,
            "preset": self._preset_number,
            "mess": self._readings,
            "alter": round(time.time() - self._last_answer, 1),
            "fehler": self._fault,
        }

    def read_document(self):
        self._last_request = time.time()
        with self._lock:
            return {
                "nr": self._revision,
                "preset": self._preset_number,
                "doc": self._preset,
                "anfang": self._original,
                "ip": self.ip,
                "sicherung": self._backup,
                "vorher_geaendert": self._was_modified,
            }

    def stop(self):
        self.is_ended = True
        self._thread.join(6)
