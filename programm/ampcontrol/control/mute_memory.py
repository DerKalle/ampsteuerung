# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Remembers across restarts which outputs "all muted" has muted, so that "open again" still works.

File: {"zeit": time of "all muted", "amps": {id: {"preset": name, "mutes": ["mute/0"]}}}
"""

import json
import time

from ..storage import write_json

_MAX_AGE_S = 12 * 3600
"""One event. Later nobody expects that a button opens what was open some time ago."""


def _preset_name(name):
    """Without the mark that the CVR puts in front of a modified preset."""
    return name[len("(M)") :] if name.startswith("(M)") else name


class MuteMemory:
    def __init__(self, path):
        self._path = path
        self._last = self._load()
        self._unread = dict(self._last["amps"])  # Of amplifiers that were not read yet

    def _load(self):
        try:
            with open(self._path, encoding="utf-8") as file:
                content = json.load(file)
            if 0 <= time.time() - content["zeit"] < _MAX_AGE_S:
                amps = {
                    id_: {"preset": str(entry["preset"]), "mutes": [str(m) for m in entry["mutes"]]}
                    for id_, entry in content["amps"].items()
                }
                return {"zeit": content["zeit"], "amps": amps}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass  # First start or damaged file
        return {"zeit": 0, "amps": {}}

    def recall_opened(self):
        """{(amp id, name of the mute)}"""
        return {(id_, name) for id_, entry in self._unread.items() for name in entry["mutes"]}

    def take_mutes(self, id_, amp):
        """Names of the mutes that are certainly still ours. Call after the first reading."""
        entry = self._unread.pop(id_, None)
        if not entry or _preset_name(entry["preset"]) != _preset_name(amp.preset):
            return set()
        return {name for name in entry["mutes"] if amp.current.get(name) == 1}

    def store(self, opened, amps, *, is_new=False):
        """Call often. Writes only if something changed. is_new: "all muted" was pressed now."""
        entries = {}
        for id_, name in sorted(opened or ()):
            amp = amps.get(id_)
            preset = self._unread[id_]["preset"] if id_ in self._unread else amp and amp.preset
            if preset:
                entry = entries.setdefault(id_, {"preset": preset, "mutes": []})
                entry["mutes"].append(name)
        if entries == self._last["amps"] and not is_new:
            return
        start = time.time() if is_new else self._last["zeit"]
        content = {"zeit": start, "amps": entries}
        write_json(self._path, content, is_durable=False)
        self._last = content  # Not before, so that a failed write is repeated
