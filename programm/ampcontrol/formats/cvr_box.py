# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Files of the CVR software for a single box (.sl) and for filters only (.eq8)."""

import struct

from . import cvr
from .common import PresetError, read_template, rounded

_HEADER_SIZE = 254
_WAY_SIZE = 2415  # Size of one way (channel) of the box
_WAY_NAME_IN_HEADER = slice(120, 170)

# Offsets in the block of a way. The first bytes hold names and FIR coefficients.
_FILTERS = 32 + 32 + 2048 + 1
_TRIM = _FILTERS + 141
_DELAY = _FILTERS + 145
_INVERT = _FILTERS + 149
_RMS = _FILTERS + 150
_PEAK = _FILTERS + 163
_OPEN = _FILTERS + 176
_NAME = _FILTERS + 181
_NAME_SIZE = 16

_RMS_FORMAT = "<hBf"  # Attack, release, volts
_PEAK_FORMAT = "<hhf"  # Hold, decay, volts
_BOX_FIELDS = ("name", "trim", "delay", "invert", "hp", "lp", "eq", "aus", "schutz")


def _read_way(data, start):
    attack, release, rms_volts = struct.unpack_from(_RMS_FORMAT, data, start + _RMS)
    hold, decay, peak_volts = struct.unpack_from(_PEAK_FORMAT, data, start + _PEAK)
    trim, delay = struct.unpack_from("<ff", data, start + _TRIM)
    return {
        "name": cvr.decode_text(data[start + _NAME : start + _NAME + _NAME_SIZE]),
        "trim": rounded(trim, 2),
        "delay": rounded(delay),
        "invert": bool(data[start + _INVERT]),
        **cvr.read_filters(data, start + _FILTERS),
        "schutz": {
            "peak_v": rounded(peak_volts, 2),
            "peak_hold": hold,
            "peak_decay": decay,
            "rms_v": rounded(rms_volts, 2),
            "rms_attack": attack,
            "rms_release": release,
        },
    }


def read_box(data):
    """.sl file -> list of channels. Input, mixer, volume and gain are not in the file."""
    size = len(data) - _HEADER_SIZE
    if size <= 0 or size % _WAY_SIZE:
        raise PresetError(f"Keine .sl-Datei (Länge {len(data)})")
    return [_read_way(data, start) for start in range(_HEADER_SIZE, len(data), _WAY_SIZE)]


def write_box(channel):
    box = {field: channel[field] for field in _BOX_FIELDS}
    cvr.channel_values({**cvr.neutral_channel(), **box})  # Checks the ranges
    data = bytearray(read_template("empty.sl"))
    start = _HEADER_SIZE
    limiter = channel["schutz"]
    data[start + _FILTERS : start + _FILTERS + cvr.FILTERS_SIZE] = cvr.write_filters(channel)
    level = (channel["trim"], channel["delay"], int(bool(channel["invert"])))
    struct.pack_into("<ffB", data, start + _TRIM, *level)
    rms = (int(limiter["rms_attack"]), int(limiter["rms_release"]), limiter["rms_v"])
    struct.pack_into(_RMS_FORMAT, data, start + _RMS, *rms)
    peak = (int(limiter["peak_hold"]), int(limiter["peak_decay"]), limiter["peak_v"])
    struct.pack_into(_PEAK_FORMAT, data, start + _PEAK, *peak)
    data[start + _OPEN] = 1
    name = cvr.encode_name(channel["name"])
    data[start + _NAME : start + _NAME + _NAME_SIZE] = name
    data[_WAY_NAME_IN_HEADER] = name.ljust(50, b"\0")
    return bytes(data)


def read_filter_file(data):
    if len(data) != cvr.FILTERS_SIZE:
        raise PresetError("Keine .eq8-Datei")
    return cvr.read_filters(data, 0)
