# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""States of the whole rig that the user saves under a name, for example "Soundcheck"."""

import json
import os
import re
import time
from typing import NamedTuple

from ..errors import UserError
from ..protocol.mute_watch import is_mute
from ..storage import write_json
from .groups import amp_id
from .stored_values import INVALID, check_band_map, check_group, check_values
from .wording import describe_changes


def without_modified_mark(name):
    """The CVR writes "(M)" in front of the preset name once something was changed."""
    name = str(name)
    return name[3:] if name.startswith("(M)") else name


class Comparison(NamedTuple):
    lines: list  # German, for the user
    values: dict  # {(amp id, value name): saved value}
    groups: dict
    compared_ids: set  # Amplifiers that are not left out
    known_ids: set  # Amplifiers in the saved state


def _is_same_preset(amp, saved):
    return (
        without_modified_mark(amp.preset) == without_modified_mark(saved["preset"])
        and amp.band_map_for_file() == saved["physisch"]
    )


def _check(state):
    for group in state["gruppen"].values():
        check_group(group)
    for entry in state["amps"].values():
        str(entry["preset"])
        check_band_map(entry["physisch"])
        check_values(entry["werte"])


class SavedStates:
    def __init__(self, folder):
        self._folder = folder
        self._names = []
        self._read_time = None

    def names(self):
        """Asked several times per second, so the folder is only read after a change."""
        try:
            change_time = os.stat(self._folder).st_mtime_ns
            if change_time != self._read_time:
                self._names = self._read_names()
                self._read_time = change_time
        except OSError:  # Nothing was saved yet
            return []
        return self._names

    def _read_names(self):
        files = os.listdir(self._folder)
        return sorted(name[: -len(".json")] for name in files if name.endswith(".json"))

    def _path(self, name):
        return os.path.join(self._folder, name + ".json")

    def save(self, name, groups, amps):
        """Returns the name as it was stored."""
        name = re.sub(r"[^A-Za-z0-9ÄÖÜäöüß ._-]", "_", str(name)).strip(" .")[:40]
        if not name:
            raise UserError("Name fehlt")
        if os.path.exists(self._path(name)):
            raise UserError("Diesen Namen gibt es schon")
        state = {
            "zeit": time.strftime("%Y-%m-%d %H:%M"),
            "gruppen": groups,
            "amps": {
                amp_id(amp): {
                    "preset": amp.preset,
                    "werte": {name: amp.value_when_on(name) for name in list(amp.current)},
                    "physisch": amp.band_map_for_file(),
                }
                for amp in amps.values()
            },
        }
        write_json(self._path(name), state, indent=1)
        self._read_time = None  # Two changes can have the same time stamp
        return name

    def load(self, name):
        if name not in self.names():
            raise UserError("Stand nicht gefunden")
        try:
            with open(self._path(name), encoding="utf-8") as file:
                state = json.load(file)
            _check(state)
        except INVALID as error:
            raise UserError("Dieser Stand ist beschädigt und lässt sich nicht laden") from error
        return state

    def compare(self, name, amps):
        state = self.load(name)
        lines = []
        changes_by_amp = []
        values = {}
        for id_, saved in state["amps"].items():
            amp = amps.get(id_)
            if not amp:
                lines.append(f"{id_} ist nicht verbunden")
            elif not _is_same_preset(amp, saved):
                lines.append(
                    f"{amp.display_name()}: Preset war {saved['preset']}, jetzt {amp.preset}. "
                    "Wird ausgelassen"
                )
            else:
                changes = _find_changes(amp, saved["werte"])
                changes_by_amp.append((amp, changes))
                values.update({(id_, key): value for key, (_, value) in changes.items()})
                # Somebody can have opened an output a moment ago, so mutes are always sent
                mutes = [name for name, value in saved["werte"].items() if is_mute(name) and value]
                values.update({(id_, name): 1 for name in mutes if name in amp.current})
        ids = {amp_id(amp) for amp, _ in changes_by_amp}
        known_ids = set(state["amps"])
        lines = describe_changes(changes_by_amp) + lines
        return Comparison(lines, values, state["gruppen"], ids, known_ids)


def _find_changes(amp, saved):
    """{value name: (current value, saved value)}"""
    changes = {}
    for name, value in saved.items():
        # None: not known right now, for example after power-on
        current = amp.value_when_on(name) if name in amp.current else None
        if None not in (current, value) and not amp.is_same(name, current, value):
            changes[name] = (current, value)
    return changes
