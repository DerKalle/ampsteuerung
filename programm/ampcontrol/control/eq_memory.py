# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Remembers the group EQ across restarts.

The amplifiers keep the group EQ in free bands when the program ends or crashes. Without this file
the next start would take these bands for a part of the preset, show a flat group EQ and put a new
one on top of it.

File: {"gruppen": {name: EQ fields}, "amps": {id: {"baender": {input: [band]}, "werte", "start"}}}
"werte" are the values that were sent, "start" the ones from before the group EQ.
"""

import json

from ..storage import write_json
from .groups import EQ_FIELDS


def _eq_values(values):
    return {name: value for name, value in values.items() if name.startswith("eq")}


def _describe_amp(amp):
    """None if the amplifier has no group EQ."""
    wanted = _eq_values(amp.wanted)
    if not any(value for name, value in wanted.items() if name.startswith("eqdb")):
        return None
    start = {name: value for name, value in _eq_values(amp.initial).items() if name in wanted}
    return {"baender": amp.band_map_for_file(), "werte": wanted, "start": start}


class EqMemory:
    def __init__(self, path):
        self._path = path
        self._last = self._load()
        self._groups = self._last["gruppen"]
        self._unread = dict(self._last["amps"])  # Of amplifiers that were not read yet

    def _load(self):
        try:
            with open(self._path, encoding="utf-8") as file:
                content = json.load(file)
            return {"gruppen": dict(content["gruppen"]), "amps": dict(content["amps"])}
        except (OSError, ValueError, KeyError, TypeError):
            return {"gruppen": {}, "amps": {}}  # First start or damaged file

    def recall_amp(self, id_):
        return self._unread.get(id_)

    def recall_group(self, name):
        return self._groups.get(name)

    def mark_as_read(self, id_):
        self._unread.pop(id_, None)

    def store(self, groups, amps):
        """Call often. Writes only if something changed."""
        used = {
            name: {field: group[field] for field in EQ_FIELDS}
            for name, group in groups.items()
            if group["eq_benutzt"]
        }
        if self._unread:  # Their groups are still needed when they appear
            used = {**self._groups, **used}
        entries = dict(self._unread)
        for id_, amp in amps.items():
            entry = _describe_amp(amp)
            if entry and id_ not in entries:
                entries[id_] = entry
        content = json.loads(json.dumps({"gruppen": used, "amps": entries}))
        if content != self._last:
            write_json(self._path, content)
            self._last = content
