# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Checks what was read from files. A wrong value must not reach an amplifier or stop a thread.

The functions raise ValueError, KeyError, TypeError or AttributeError, see INVALID.
"""

import math
import re

from ..limits import GROUP_EQ_BANDS

INVALID = (ValueError, KeyError, TypeError, AttributeError)
_CHANNEL = re.compile(r"(CVR|IPD) [\d.]+/\d")


def _require(is_valid, text):
    if not is_valid:
        raise ValueError(text)


def is_number(value):
    return type(value) in (int, float) and math.isfinite(value) and abs(value) < 1e6


def is_channel(channel):
    return isinstance(channel, str) and bool(_CHANNEL.fullmatch(channel))


def check_values(values):
    """{value name: number}. None means that the value was not known."""
    for name, value in values.items():
        _require(value is None or is_number(value), f"{name} is no number")


def check_band_map(bands_by_input):
    """{input: numbers of the bands}"""
    for place, bands in bands_by_input.items():
        int(place)
        _require(all(type(band) is int and 0 <= band < 20 for band in bands), "wrong band")


def check_group_eq(group):
    _require(group["seite"] in ("A", "B"), "wrong side")
    for side in ("A", "B"):
        _require(len(group[side]) == GROUP_EQ_BANDS, "wrong number of bands")
        for band in group[side]:
            _require(all(is_number(band[key]) for key in ("hz", "db", "q")), "wrong band")


def check_group(group):
    """Of a saved state. Version 2 had no balance yet."""
    check_group_eq(group)
    _require(type(group["ein"]) is bool, "wrong switch")
    _require(type(group["eq_benutzt"]) is bool, "wrong switch")
    _require(all(map(is_channel, group["kanaele"])), "wrong channel")
    _require(is_number(group["gain"]) and is_number(group.get("balance", 0.0)), "wrong level")
    _require(all(map(is_channel, group["basis"])), "wrong channel")
    _require(all(map(is_number, group["basis"].values())), "wrong level")
