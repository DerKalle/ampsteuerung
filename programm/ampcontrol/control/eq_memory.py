# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Remembers the group EQ across restarts.

The amplifiers keep the group EQ in free bands when the program ends or crashes. Without this file
the next start would take these bands for a part of the preset, show a flat group EQ and put a new
one on top of it.

File: {"gruppen": {name: EQ fields},
       "amps": {id: {"baender": {input: [band]}, "werte", "start", "moeglich": {name: [value]},
                       "fehlt"}}}
"werte" are the wanted values, "start" the ones from before the group EQ. "moeglich" are values that
can still be in the amplifier, because it has not confirmed the wanted one yet.
"fehlt": the page offers to send the group EQ, because the amplifier does not have it.
"""

import json

from ..storage import write_json
from .groups import EQ_FIELDS
from .stored_values import INVALID, check_band_map, check_group_eq, check_values

_MISSING_EQ = {"baender": {}, "werte": {}, "start": {}, "moeglich": {}, "fehlt": True}
_MAX_POSSIBLE_VALUES = 50
"""Of one value, while somebody moves a slider and the amplifier does not answer."""


def _eq_values(values):
    return {name: value for name, value in values.items() if name.startswith("eq")}


def _list_possible_values(amp, wanted, earlier):
    """{name: values that can be in the amplifier now, the wanted one last}"""
    possible = {}
    for name, value in wanted.items():
        others = [other for other in earlier.get(name, ()) if other != value]
        is_confirmed = amp.confirmed.get(name) == value
        possible[name] = [value] if is_confirmed else [*others[-_MAX_POSSIBLE_VALUES:], value]
    return possible


def _check(groups, amps):
    for group in groups.values():
        check_group_eq(group)
    for entry in amps.values():
        check_band_map(entry["baender"])
        for values in (entry["werte"], entry["start"], *entry.get("moeglich", {}).values()):
            check_values(values if isinstance(values, dict) else dict(enumerate(values)))


class EqMemory:
    def __init__(self, path):
        self._path = path
        self._last = self._load()
        self._groups = self._last["gruppen"]
        self._unread = dict(self._last["amps"])  # Of amplifiers that were not read yet
        self._possible = {}  # {id: {name: values}}, see _list_possible_values()

    def _load(self):
        try:
            with open(self._path, encoding="utf-8") as file:
                content = json.load(file)
            amps = {
                id_: {**entry, **{key: dict(entry[key]) for key in ("baender", "werte", "start")}}
                for id_, entry in content["amps"].items()
            }
            groups = {
                name: {key: group[key] for key in EQ_FIELDS}
                for name, group in content["gruppen"].items()
            }
            _check(groups, amps)
            return {"gruppen": groups, "amps": amps}
        except (OSError, *INVALID):
            return {"gruppen": {}, "amps": {}}  # First start or damaged file

    def recall_amp(self, id_):
        return self._unread.get(id_)

    def recall_group(self, name):
        return self._groups.get(name)

    def forget_groups(self):
        """Returns whether one of the groups had an EQ."""
        was_used = any(group["eq_benutzt"] for group in self._groups.values())
        self._groups = {}
        return was_used

    def mark_as_read(self, id_):
        self._unread.pop(id_, None)

    def _note_values(self, id_, amp):
        earlier = self._possible.get(id_, {})
        self._possible[id_] = _list_possible_values(amp, _eq_values(amp.wanted), earlier)
        return self._possible[id_]

    def note_values(self, amps):
        """Call before an EQ change, because the values from now can still be there after it."""
        for id_, amp in amps.items():
            self._note_values(id_, amp)

    def _describe_amp(self, id_, amp):
        """None if the amplifier neither has a group EQ nor should have one."""
        wanted = _eq_values(amp.wanted)
        possible = self._note_values(id_, amp)
        if not any(any(values) for name, values in possible.items() if name.startswith("eqdb")):
            if amp.remembered_eq:  # Perhaps still there, the amplifier is not read again yet
                return {**amp.remembered_eq, "fehlt": amp.needs_group_eq}
            return dict(_MISSING_EQ) if amp.needs_group_eq else None
        start = {name: value for name, value in _eq_values(amp.initial).items() if name in wanted}
        return {
            "baender": amp.band_map_for_file(),
            "werte": wanted,
            "start": start,
            "moeglich": {name: values for name, values in possible.items() if len(values) > 1},
            "fehlt": amp.needs_group_eq,
        }

    def store(self, groups, amps):
        """Call before an EQ change is sent, and often. Writes only if something changed."""
        used = {
            name: {field: group[field] for field in EQ_FIELDS}
            for name, group in groups.items()
            if group["eq_benutzt"]
        }
        if self._unread:  # Their groups are still needed when they appear
            used = {**self._groups, **used}
        entries = dict(self._unread)
        for id_, amp in amps.items():
            entry = self._describe_amp(id_, amp)
            if entry and id_ not in entries:
                entries[id_] = entry
        content = json.loads(json.dumps({"gruppen": used, "amps": entries}))
        if content != self._last:
            # The amplifiers wait meanwhile, at every step of a slider
            write_json(self._path, content, is_durable=False)
            self._last = content
