# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Groups of channels. They are plain dictionaries, as sent to the page and stored in saved states:

{"kanaele": channel ids, "seite": active EQ side, "A", "B": EQ bands, "ein": EQ is on,
 "gain", "balance": dB, "basis": {channel id: level without group}, "eq_benutzt": EQ was used}

A channel id is "IPD 10.0.0.5/0": type, address, index. A channel belongs to one group at most,
because the amplifiers have only one set of bands for the group EQ.
"""

import copy

from ..limits import GROUP_EQ_BANDS

_FLAT_BAND = {"hz": 1000, "db": 0.0, "q": 1.4}
_FLAT_FREQUENCIES = (100, 400, 1600, 6400)
EQ_FIELDS = ("A", "B", "seite", "ein", "eq_benutzt")
_IPD_PEAKING_TYPE = 128
_CVR_PEAKING_TYPE = 0


def flat_eq():
    return [dict(_FLAT_BAND, hz=hz) for hz in _FLAT_FREQUENCIES]


def new_group(channels=()):
    return {
        "kanaele": list(channels),
        "seite": "A",
        "A": flat_eq(),
        "B": flat_eq(),
        "ein": True,
        "gain": 0.0,
        "balance": 0.0,
        "basis": {},
        "eq_benutzt": False,
    }


def amp_id(amp):
    return f"{amp.amp_type} {amp.ip}"


def channel_id(amp, index):
    return f"{amp_id(amp)}/{index}"


def channel_ids(amp):
    return [channel_id(amp, index) for index in range(amp.channel_count)]


def forget_base_levels(group, amp):
    prefix = amp_id(amp) + "/"
    group["basis"] = {
        channel: level
        for channel, level in group["basis"].items()
        if not channel.startswith(prefix)
    }


class Rig(dict):
    """All amplifiers by id, with lookups by channel id."""

    def channel(self, channel):
        """(amplifier or None, index of the channel)"""
        id_, index = channel.rsplit("/", 1)
        return self.get(id_), int(index)

    def all_channels(self):
        return [channel for amp in self.values() for channel in channel_ids(amp)]

    def level_offset(self, group, channel):
        """Shift of a channel by its group in dB. Balance only ever lowers the other side."""
        amp, index = self.channel(channel)
        balance = group.get("balance", 0.0)
        is_sub = amp is not None and amp.is_sub[index]
        return group["gain"] + (min(0.0, balance) if is_sub else -max(0.0, balance))

    # ---------- Group EQ ----------

    def eq_places(self, channel):
        """Where the group EQ of an output is set: [(amp id, input or channel)].

        The input EQ of the CVR sits in front of the matrix (measured, REVIEW R-76), so it goes to
        the inputs that feed the output. An IPD channel has its own EQ.
        """
        amp, index = self.channel(channel)
        if not amp:
            return []
        if amp.amp_type != "CVR":
            return [(amp_id(amp), index)]
        routing = amp.readings.get("weg") or []
        if index >= len(routing):
            return []
        return [(amp_id(amp), source[0]) for source in routing[index]["q"]]

    def group_eq_places(self, group):
        places = [place for channel in group["kanaele"] for place in self.eq_places(channel)]
        return list(dict.fromkeys(places))

    def groups_sharing_eq(self, name, groups):
        """Names of the groups that share an input with this one, also indirectly.

        They necessarily have the same EQ.
        """
        places = {other: set(self.group_eq_places(group)) for other, group in groups.items()}
        connected = {name}
        found = True
        while found:
            found = [
                other
                for other in groups
                if other not in connected
                and any(places[other] & places[member] for member in connected)
            ]
            connected.update(found)
        return [other for other in groups if other in connected]

    def align_shared_eq(self, groups):
        """Groups at the same input get the EQ of the first one that uses it."""
        done = set()
        for name in groups:
            if name in done:
                continue
            connected = self.groups_sharing_eq(name, groups)
            done.update(connected)
            source = next((groups[n] for n in connected if groups[n]["eq_benutzt"]), None)
            for other in connected if source else ():
                if groups[other] is not source:
                    copy_eq(source, groups[other])

    def note_sent_eq(self, values):
        """values: {(amp id, value name): value}. They replace what was changed by hand."""
        for id_ in {id_ for id_, name in values if name.startswith("eq")}:
            self[id_].is_eq_changed_outside = False

    def has_group_eq(self, id_, place):
        """Whether the program uses at least one band at this input."""
        wanted = self[id_].wanted
        return any(wanted.get(f"eqdb/{place}/{index}") for index in range(GROUP_EQ_BANDS))

    def wants_eq_of(self, group, id_, place):
        """Whether the wanted values of an input are the EQ of the group."""
        amp = self[id_]
        for index, band in enumerate(_active_bands(group)):
            values = _band_values(amp, band, f"{place}/{index}")
            level = f"eqdb/{place}/{index}"
            names = values if band["db"] else [level]  # A flat band can have any frequency
            for name in names if level in amp.current else ():
                if not amp.is_same(name, amp.wanted_or_current(name), values[name]):
                    return False
        return True

    def eq_values(self, group):
        """{(amp id, value name): value} for the active EQ side of a group."""
        values = {}
        for id_, place in self.group_eq_places(group):
            amp = self[id_]
            for index, band in enumerate(_active_bands(group)):
                name = f"eqdb/{place}/{index}"
                is_unused = band["db"] == 0 and name not in amp.wanted
                if name in amp.current and not is_unused:
                    band_values = _band_values(amp, band, f"{place}/{index}")
                    values.update({(id_, key): value for key, value in band_values.items()})
        return values


def _active_bands(group):
    bands = group[group["seite"]]
    if group["ein"]:
        return bands
    return [{**band, "db": 0.0} for band in bands]


def _band_values(amp, band, place):
    is_ipd = amp.amp_type == "IPD"
    values = {
        f"eqhz/{place}": band["hz"],
        f"eqq/{place}": band["q"],
        f"eqdb/{place}": band["db"],
        f"eqtyp/{place}": _IPD_PEAKING_TYPE if is_ipd else _CVR_PEAKING_TYPE,
    }
    if is_ipd:  # The CVR stores type and switch in one value
        values[f"eqein/{place}"] = 1
    return values


def copy_eq(source, target):
    for name in EQ_FIELDS:
        target[name] = copy.deepcopy(source[name])
