# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Decides which outputs may open after a job or standby.

Such a job remembers the mutes at its beginning and brings them back at its end. Somebody can press
"all muted" meanwhile, and that must always win: an output opens only if it was open before and
nobody muted it since.
"""


def is_mute(name):
    return name.startswith("mute/")


def mute_name(channel):
    return f"mute/{channel}"


class MuteWatch:
    def __init__(self):
        self._is_active = False
        self._muted = set()

    def start(self, muted=()):
        """muted: names of the outputs that somebody muted just before."""
        self._is_active = True
        self._muted = set(muted)

    def stop(self):
        self._is_active = False
        self._muted = set()

    def note(self, name, value):
        """Somebody wants this value."""
        if not self._is_active or not is_mute(name):
            return
        if value:
            self._muted.add(name)
        else:
            self._muted.discard(name)

    def apply(self, mutes):
        """mutes: {name: mute} as remembered. Returns them with everything muted since."""
        return {**mutes, **dict.fromkeys(self._muted, 1)}

    def muted_channels(self):
        """Indices of the outputs that were muted since the start."""
        return {int(name.split("/")[1]) for name in set(self._muted)}
