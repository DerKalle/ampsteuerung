# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Settings of the CVR DSP-3004, as sent by the amplifier and stored in .sd files.

One table describes every setting once: its place in the data and the command that changes it.
"""

import base64
import math
import re
import struct
from typing import NamedTuple, Optional

from .common import PresetError, check_range, empty_bands, read_template, rounded

CROSSOVER_TYPES = [
    "BW12",
    "Bes12",
    "LR12",
    "BW18",
    "BW24",
    "Bes24",
    "LR24",
    "BW36",
    "BW48",
    "Bes48",
    "LR48",
]
EQ_TYPES = [
    "Glocke",
    "Low Shelf",
    "High Shelf",
    "Allpass 1",
    "Allpass",
    "GenLow",
    "GenHigh",
    "BWLowShelf",
    "BWHighShelf",
    "BesLowShelf",
    "BesHighShelf",
]
CHANNELS = 4
INPUTS = 4
EQ_BANDS = 8

# Layout of the data. Behind SYNC_SIZE an .sd file continues with FIR coefficients.
SYNC_SIZE = 2687
STANDBY_OFFSET = 32
CHANNELS_OFFSET = 36
CHANNEL_SIZE = 515
_APPENDIX_OFFSET = CHANNELS_OFFSET + CHANNELS * CHANNEL_SIZE
PRESET_NAME_OFFSET = _APPENDIX_OFFSET + 64
PRESET_NAME_SIZE = 32
_AMP_GAIN_OFFSET = _APPENDIX_OFFSET + 120

# Every side of a channel has ten filters: high pass, eight EQ bands, low pass
_FILTER_SIZE = 14
FILTERS = EQ_BANDS + 2
HIGH_PASS = 0
LOW_PASS = 9
FILTERS_SIZE = FILTERS * _FILTER_SIZE + 1
_FILTER_OFFSETS = {"in": 85, "out": 226}

# The third entry of the mixer format is the switch of the input
_MIXER_FORMAT = "<fB"
_NAME_FORMAT = "16s"
_NAME_LENGTH = 15


class Field(NamedTuple):
    """Place of a setting in the block of a channel, and the command that writes it."""

    offset: Optional[int]  # None: in the appendix, one float per channel
    format: str
    function: int
    segment: int
    direction: int  # 0: input, 1: output


def _filter_fields(side, direction):
    fields = {}
    start = _FILTER_OFFSETS[side]
    for band in range(FILTERS):
        offset = start + band * _FILTER_SIZE
        name = f"{side}{band}"
        fields[name + "_type"] = Field(offset, "b", 0x1E, band, direction)
        fields[name + "_hz"] = Field(offset + 5, "<f", 0x20, band, direction)
        if band not in (HIGH_PASS, LOW_PASS):
            fields[name + "_db"] = Field(offset + 1, "<f", 0x1F, band, direction)
            fields[name + "_q"] = Field(offset + 9, "<f", 0x22, band, direction)
    offset = start + FILTERS * _FILTER_SIZE
    fields[side + "_bypass"] = Field(offset, "B", 0x24, 0, direction)
    return fields


def _create_fields():
    fields = {
        "trim": Field(44, "<f", 0x09, 0, 1),
        "open": Field(48, "B", 0x0A, 0, 1),
        "input_delay": Field(50, "<f", 0x0E, 0, 0),
        "delay": Field(54, "<f", 0x0E, 0, 1),
        "invert": Field(58, "B", 0x12, 0, 1),
        "peak_hold": Field(72, "<h", 0x28, 0, 1),
        "peak_decay": Field(74, "<h", 0x29, 0, 1),
        "peak_v": Field(76, "<f", 0x2A, 0, 1),
        "rms_attack": Field(59, "<h", 0x25, 0, 1),
        "rms_release": Field(61, "B", 0x26, 0, 1),
        "rms_v": Field(62, "<f", 0x27, 0, 1),
        "volume": Field(369, "<f", 0x09, 0, 0),
        "gate_off": Field(373, "B", 0x45, 0, 1),
        "name": Field(394, _NAME_FORMAT, 0x4D, 0, 1),
        "gain": Field(None, "<f", 0x08, 0, 0),
    }
    for index in range(INPUTS):
        fields[f"mix{index}"] = Field(24 + 5 * index, _MIXER_FORMAT, 0x0C, index, 1)
    return {**fields, **_filter_fields("in", 0), **_filter_fields("out", 1)}


FIELDS = _create_fields()

# Settings without a known write command: only compared, differences are reported.
# German name -> (offset in the channel block, format)
READ_ONLY_FIELDS = {
    "Signalquelle": (49, "B"),
    "RMS-Limiter umgehen": (66, "B"),
    "RMS automatisch": (67, "B"),
    "Peak-Limiter umgehen": (80, "B"),
    "FIR umgehen": (368, "B"),
}


# ---------- Reading ----------


def _position(field, channel):
    offset = FIELDS[field].offset
    if offset is None:
        return _AMP_GAIN_OFFSET + 4 * channel
    return CHANNELS_OFFSET + CHANNEL_SIZE * channel + offset


def read_raw(data, field, channel):
    values = struct.unpack_from(FIELDS[field].format, data, _position(field, channel))
    return values if len(values) > 1 else values[0]


def decode_text(data):
    return data.split(b"\0")[0].decode("cp1252", "replace").strip()


def encode_name(text):
    return text.encode("cp1252", "replace")[:_NAME_LENGTH].ljust(_NAME_LENGTH + 1, b"\0")


def _type_name(code, names):
    """Switched off filters have the negative code of their type minus one."""
    index = code if code >= 0 else -code - 1
    return names[index] if index < len(names) else str(index)


def _describe_crossover(code, hz):
    return {"an": code >= 0, "typ": _type_name(code, CROSSOVER_TYPES), "hz": rounded(hz, 2)}


def _describe_band(code, hz, db, q):
    return {
        "an": code >= 0,
        "typ": _type_name(code, EQ_TYPES),
        "hz": rounded(hz, 2),
        "db": rounded(db, 2),
        "q": rounded(q),
    }


class RawFilter(NamedTuple):
    """One of the ten filters of a side as stored, without rounding."""

    code: int  # Negative: switched off
    db: float
    hz: float
    q: float
    reset: int

    @property
    def is_on(self):
        return self.code >= 0


def read_raw_filters(data, side, channel):
    """side: "in" or "out"."""
    start = CHANNELS_OFFSET + CHANNEL_SIZE * channel + _FILTER_OFFSETS[side]
    return [
        RawFilter(*struct.unpack_from("<bfffB", data, start + _FILTER_SIZE * band))
        for band in range(FILTERS)
    ]


def read_filters(data, offset):
    """The ten filters of one side with their bypass, as in .sd, .sl and .eq8 files."""
    bands = [
        struct.unpack_from("<bfff", data, offset + _FILTER_SIZE * band) for band in range(FILTERS)
    ]
    crossovers = [_describe_crossover(code, hz) for code, _, hz, _ in bands]
    return {
        "aus": bool(data[offset + FILTERS * _FILTER_SIZE]),
        "hp": crossovers[HIGH_PASS],
        "lp": crossovers[LOW_PASS],
        "eq": [_describe_band(code, hz, db, q) for code, db, hz, q in bands[1:LOW_PASS]],
    }


def _read_channel(data, channel):
    def read(field):
        return read_raw(data, field, channel)

    start = CHANNELS_OFFSET + CHANNEL_SIZE * channel
    mixer = [read(f"mix{index}") for index in range(INPUTS)]
    return {
        "name": decode_text(read("name")),
        "gain": rounded(read("gain"), 2),
        "trim": rounded(read("trim"), 2),
        "volume": rounded(read("volume"), 2),
        "offen": bool(read("open")),
        "delay": rounded(read("delay")),
        "invert": bool(read("invert")),
        "mix": [{"an": bool(is_on), "db": rounded(db, 2)} for db, is_on in mixer],
        **read_filters(data, start + _FILTER_OFFSETS["out"]),
        "ein": {
            **read_filters(data, start + _FILTER_OFFSETS["in"]),
            "delay": rounded(read("input_delay")),
        },
        "gate": not read("gate_off"),
        "schutz": {
            "peak_v": rounded(read("peak_v"), 2),
            "peak_hold": read("peak_hold"),
            "peak_decay": read("peak_decay"),
            "rms_v": rounded(read("rms_v"), 2),
            "rms_attack": read("rms_attack"),
            "rms_release": read("rms_release"),
        },
    }


def read_reported_name(data):
    """Preset name as reported, for example "(M)#07.Name": modified, slot, name."""
    return decode_text(data[PRESET_NAME_OFFSET : PRESET_NAME_OFFSET + PRESET_NAME_SIZE])


def read_preset(data, name=None):
    """Settings from the amplifier or an .sd file -> preset."""
    if len(data) < SYNC_SIZE or not data[:32].split(b"\0")[0]:
        raise PresetError(f"Keine CVR-Daten (Länge {len(data)})")
    own_name = re.sub(r"^\(M\)|#\d\d\.", "", read_reported_name(data))
    return {
        "amp": "CVR",
        "name": name or own_name or "CVR",
        "kanaele": [_read_channel(data, channel) for channel in range(CHANNELS)],
        "basis": base64.b64encode(bytes(data)).decode(),
    }


# ---------- Checking and writing ----------


def _type_code(filter_, names):
    if filter_["typ"] not in names:
        raise PresetError(f"Filtertyp {filter_['typ']} gibt es auf der CVR nicht")
    code = names.index(filter_["typ"])
    return code if filter_["an"] else -code - 1


def _level_values(channel, check):
    return {
        "trim": check("Trim", channel["trim"], -80, 18),
        "volume": check("Volume", channel["volume"], -80, 18),
        "gain": check("Gain", channel["gain"], 25, 49),
        "open": int(bool(channel["offen"])),
        "delay": check("Delay", channel["delay"], 0, 20),
        "input_delay": check("Eingangs-Delay", channel["ein"]["delay"], 0, 20),
        "invert": int(bool(channel["invert"])),
        "gate_off": int(not channel["gate"]),
    }


def _limiter_values(limiter, check):
    return {
        "peak_v": check("Peak-Limiter", limiter["peak_v"], 1, 204.2),
        "peak_hold": int(check("Peak-Hold", limiter["peak_hold"], 1, 2000)),
        "peak_decay": int(check("Peak-Decay", limiter["peak_decay"], 2, 1000)),
        "rms_v": check("RMS-Limiter", limiter["rms_v"], 1, 144.6),
        "rms_attack": int(check("RMS-Attack", limiter["rms_attack"], 1, 10000)),
        "rms_release": int(check("RMS-Release", limiter["rms_release"], 2, 64)),
    }


def _filter_values(side, filters, check):
    values = {side + "_bypass": int(bool(filters["aus"]))}
    for band, crossover in ((HIGH_PASS, filters["hp"]), (LOW_PASS, filters["lp"])):
        values[f"{side}{band}_type"] = _type_code(crossover, CROSSOVER_TYPES)
        values[f"{side}{band}_hz"] = check("Weiche", crossover["hz"], 10, 24000)
    for band, settings in enumerate(filters["eq"], 1):
        name = f"{side}{band}"
        values[name + "_type"] = _type_code(settings, EQ_TYPES)
        values[name + "_hz"] = check("EQ Frequenz", settings["hz"], 10, 24000)
        values[name + "_db"] = check("EQ Pegel", settings["db"], -40, 18)
        values[name + "_q"] = check("EQ Q", settings["q"], 0, 30)
    return values


def _is_rms_above_peak(limiter):
    return limiter["rms_v"] * math.sqrt(2) > limiter["peak_v"] * 1.02


def channel_values(channel, index=0, check_limiters=True):
    """Channel of a preset -> {field: raw value}. Ranges were determined at the amplifier."""
    label = f"Kanal {index + 1}"

    def check(name, value, low, high):
        return check_range(f"{label} {name}", value, low, high)

    values = {
        **_level_values(channel, check),
        **_limiter_values(channel["schutz"], check),
        "name": encode_name(channel["name"]),
    }
    if check_limiters and _is_rms_above_peak(channel["schutz"]):
        raise PresetError(f"{label}: RMS-Limiter liegt über dem Peak-Limiter")
    for number, source in enumerate(channel["mix"]):
        level = check("Mixer", source["db"], -80, 18)
        values[f"mix{number}"] = (level, int(bool(source["an"])))
    for side, filters in (("out", channel), ("in", channel["ein"])):
        if len(filters["eq"]) != EQ_BANDS:
            raise PresetError(f"{label}: die CVR hat 8 EQ-Bänder")
        values.update(_filter_values(side, filters, check))
    return values


def is_same_value(field, a, b):
    """Compare raw values, with the rounding of the amplifier."""
    format_ = FIELDS[field].format
    if format_ == _MIXER_FORMAT:
        return a[1] == b[1] and abs(a[0] - b[0]) < 0.011
    if format_ == "<f":
        return abs(a - b) <= max(0.0051, 1e-5 * abs(b))
    if format_ == _NAME_FORMAT:
        return a.split(b"\0")[0].strip() == b.split(b"\0")[0].strip()
    return a == b


def find_differences(data, preset):
    """Yield (channel, field, value) for all settings of the preset that differ from the data."""
    for index, channel in enumerate(preset["kanaele"]):
        for field, value in channel_values(channel, index).items():
            if not is_same_value(field, read_raw(data, field, index), value):
                yield index, field, value


def write_preset(preset):
    """Preset -> bytes of an .sd file. Only changed settings are replaced."""
    data = bytearray(base64.b64decode(preset["basis"]))
    for channel, field, value in list(find_differences(data, preset)):
        values = value if isinstance(value, tuple) else (value,)
        struct.pack_into(FIELDS[field].format, data, _position(field, channel), *values)
    name = ("(M)" + preset["name"]).encode("cp1252", "replace")[: PRESET_NAME_SIZE - 1]
    end = PRESET_NAME_OFFSET + PRESET_NAME_SIZE
    data[PRESET_NAME_OFFSET:end] = name.ljust(PRESET_NAME_SIZE, b"\0")
    # Data read from the amplifier has no FIR part, so take the neutral one of the template
    fir = data[SYNC_SIZE:] or read_template("empty.sd")[SYNC_SIZE:]
    return bytes(data[:SYNC_SIZE] + fir)


def write_filters(filters):
    """Inverse of read_filters."""
    if len(filters["eq"]) != EQ_BANDS:
        raise PresetError("Die CVR hat 8 EQ-Bänder")
    high_pass, low_pass = (
        (_type_code(filters[key], CROSSOVER_TYPES), 0, filters[key]["hz"], 0)
        for key in ("hp", "lp")
    )
    bands = [
        (_type_code(band, EQ_TYPES), band["db"], band["hz"], band["q"]) for band in filters["eq"]
    ]
    packed = (struct.pack("<bfffB", *band, 0) for band in (high_pass, *bands, low_pass))
    return b"".join(packed) + bytes([int(bool(filters["aus"]))])


# ---------- Neutral channel ----------


def _neutral_filters():
    return {
        "hp": {"an": False, "typ": "LR24", "hz": 20.0},
        "lp": {"an": False, "typ": "LR24", "hz": 19900.0},
        "eq": empty_bands(EQ_BANDS),
    }


def neutral_channel():
    channel = read_preset(read_template("empty.sd"))["kanaele"][0]
    channel.update(
        **_neutral_filters(),
        name="",
        gain=33.0,
        trim=0.0,
        volume=0.0,
        offen=True,
        delay=0.0,
        invert=False,
        gate=False,
        aus=False,
        mix=[{"an": index == 0, "db": 0.0} for index in range(INPUTS)],
        schutz={
            "peak_v": 100.0,
            "peak_hold": 20,
            "peak_decay": 320,
            "rms_v": 28.0,
            "rms_attack": 1500,
            "rms_release": 3,
        },
    )
    channel["ein"].update(**_neutral_filters(), delay=0.0)
    return channel


def neutral_preset():
    """Neutral preset with input 1 on output 1 and so on."""
    preset = read_preset(read_template("empty.sd"), "Neu")
    preset["kanaele"] = [neutral_channel() for _ in range(CHANNELS)]
    for output, channel in enumerate(preset["kanaele"]):
        channel["mix"] = [{"an": index == output, "db": 0.0} for index in range(INPUTS)]
    return preset
