# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Settings of the LAB.gruppen IPD2400, by address as used in the network protocol and in files."""

import base64
import re
import struct

import ipd_lesen

from .common import PresetError, check_range, empty_bands, read_template, rounded
from .icpreset import read_values, replace_values

CROSSOVER_TYPES = {
    0: "BW6",
    16: "Bes6",
    1: "BW12",
    17: "Bes12",
    33: "LR12",
    2: "BW18",
    18: "Bes18",
    3: "BW24",
    19: "Bes24",
    35: "LR24",
}
EQ_TYPES = {
    128: "Glocke",
    129: "Notch",
    130: "Allpass",
    131: "Low Shelf",
    132: "High Shelf",
    133: "Bandpass",
    134: "Hochpass",
    136: "Tiefpass",
}
_CROSSOVER_CODES = {name: code for code, name in CROSSOVER_TYPES.items()}
_EQ_CODES = {name: code for code, name in EQ_TYPES.items()}

CHANNELS = 2
INPUTS = 4  # Analog A and B, AES A and B
EQ_BANDS = 10
FIXED_GAIN = 32.6
"""Gain of the output stage in dB, measured."""


class Block:
    """First number of an address."""

    GAIN = 0
    MIXER = 1
    DELAY = 2
    LOW_PASS = 3
    HIGH_PASS = 4
    EQ = 5
    LIMITER = 6
    MUTE = 7
    POLARITY = 8
    PRESET = 9
    LINK = 10
    COMPRESSOR = 12
    NAME = 14


class Member:
    """Second number of an address. It also defines the binary format."""

    DB = 0
    HZ = 1
    Q = 2
    TYPE = 3
    THRESHOLD = 4
    ATTACK = 5
    RELEASE = 6
    HOLD = 7
    MILLISECONDS = 8
    MUTED = 14
    INVERTED = 15
    TEXT = 16
    ENABLED = 24
    LINKED = 25
    RATIO = 27


# Third number of an address: inputs A and B are 0 and 1, outputs A and B are 128 and 129
OUTPUT = 128
PRESET_NAME_ADDRESS = (Block.PRESET, Member.TEXT, 0, 0)
LINK_ADDRESSES = ((Block.LINK, Member.LINKED, 0, 2), (Block.LINK, Member.LINKED, OUTPUT, 2))

ADDRESS_BY_NAME = ipd_lesen.parameterliste(False)
NAME_BY_ADDRESS = {address: name for name, address in ADDRESS_BY_NAME.items()}
PRESET_ADDRESSES = {
    address
    for name, address in ADDRESS_BY_NAME.items()
    if not name.startswith(("Geraet/", "Preset/"))
}

_RANGES = {
    (Block.GAIN, Member.DB): (-48, 12),
    (Block.DELAY, Member.MILLISECONDS): (0, 2000),
    (Block.HIGH_PASS, Member.HZ): (19, 20001),
    (Block.LOW_PASS, Member.HZ): (19, 20001),
    (Block.LIMITER, Member.THRESHOLD): (-60, 36.82),
    (Block.LIMITER, Member.RELEASE): (10, 100),
    (Block.COMPRESSOR, Member.THRESHOLD): (-60, 39.78),
    (Block.COMPRESSOR, Member.RATIO): (1.2, 25.1),
    (Block.COMPRESSOR, Member.ATTACK): (0, 10000),
    (Block.COMPRESSOR, Member.RELEASE): (0, 10000),
    (Block.COMPRESSOR, Member.HOLD): (0, 10000),
    (Block.EQ, Member.DB): (-12, 12),
    (Block.EQ, Member.HZ): (20, 20000),
    (Block.EQ, Member.Q): (0.1, 25),
    (Block.MIXER, Member.DB): (-48, 12),
    (Block.COMPRESSOR, Member.DB): (-48, 24),
}
# Measured at the amplifier. Old files partly hold higher values, so these are limited.
_INPUT_THRESHOLD_MAX = {
    (Block.LIMITER, Member.THRESHOLD): 24,
    (Block.COMPRESSOR, Member.THRESHOLD): 37.82,
}
_INPUT_THRESHOLD_MIN = -48

_TEXT_FORMAT = "16s"
_TEXT_SIZE = 16


# ---------- Values as bytes ----------


def _encode_unchecked(address, value):
    format_, factor = ipd_lesen.FORMATE[address[1]]
    if format_ == _TEXT_FORMAT:
        return str(value).encode("latin1", "replace")[:_TEXT_SIZE].ljust(_TEXT_SIZE)
    return struct.pack(format_, int(round(float(value) * factor)))


def _check_value(address, value):
    kind = address[:2]
    if kind not in _RANGES:
        return value
    low, high = _RANGES[kind]
    if address[2] < OUTPUT and kind in _INPUT_THRESHOLD_MAX:
        high = _INPUT_THRESHOLD_MAX[kind]
        value = max(_INPUT_THRESHOLD_MIN, min(high, float(value)))
    return check_range(f"IPD {NAME_BY_ADDRESS.get(address, address)}", value, low, high)


def encode_value(address, value):
    return _encode_unchecked(address, _check_value(address, value))


def decode_value(address, data):
    format_, factor = ipd_lesen.FORMATE[address[1]]
    value = struct.unpack(format_, data)[0]
    if format_ == _TEXT_FORMAT:
        return value.split(b"\0")[0].decode("latin1").strip()
    return value / factor


# ---------- Values -> preset ----------


def _describe_crossover(read, block):
    code = int(read(block, Member.TYPE))
    return {
        "an": bool(read(block, Member.ENABLED)),
        "typ": CROSSOVER_TYPES.get(code, str(code)),
        "hz": rounded(read(block, Member.HZ), 1),
    }


def _describe_band(read, band):
    code = int(read(Block.EQ, Member.TYPE, band))
    return {
        "an": bool(read(Block.EQ, Member.ENABLED, band)),
        "typ": EQ_TYPES.get(code, str(code)),
        "hz": rounded(read(Block.EQ, Member.HZ, band), 1),
        "db": rounded(read(Block.EQ, Member.DB, band), 2),
        "q": rounded(read(Block.EQ, Member.Q, band), 2),
    }


def _describe_limiter(read):
    return {
        "limit_dbv": rounded(read(Block.LIMITER, Member.THRESHOLD), 2),
        "limit_release": rounded(read(Block.LIMITER, Member.RELEASE), 0),
        "komp_dbv": rounded(read(Block.COMPRESSOR, Member.THRESHOLD), 2),
        "komp_ratio": rounded(read(Block.COMPRESSOR, Member.RATIO), 1),
        "komp_attack": rounded(read(Block.COMPRESSOR, Member.ATTACK), 0),
        "komp_hold": rounded(read(Block.COMPRESSOR, Member.HOLD), 0),
        "komp_release": rounded(read(Block.COMPRESSOR, Member.RELEASE), 0),
        "komp_gain": rounded(read(Block.COMPRESSOR, Member.DB), 2),
    }


def _describe_side(values, place):
    """Settings of one input or output. Both have the same structure."""

    def read(block, member, number=0):
        return values[(block, member, place, number)]

    name = read(Block.NAME, Member.TEXT)
    return {
        "name": name.strip() if isinstance(name, str) else "",
        "gain": rounded(read(Block.GAIN, Member.DB), 2),
        "offen": not read(Block.MUTE, Member.MUTED),
        "delay": rounded(read(Block.DELAY, Member.MILLISECONDS)),
        "invert": bool(read(Block.POLARITY, Member.INVERTED)),
        "aus": False,
        "hp": _describe_crossover(read, Block.HIGH_PASS),
        "lp": _describe_crossover(read, Block.LOW_PASS),
        "eq": [_describe_band(read, band) for band in range(EQ_BANDS)],
        "schutz": _describe_limiter(read),
    }


def _describe_mixer(values, channel):
    return [
        {
            "an": bool(values[(Block.MIXER, Member.ENABLED, channel, source)]),
            "db": rounded(values[(Block.MIXER, Member.DB, channel, source)], 2),
        }
        for source in range(INPUTS)
    ]


def _add_missing_input_limiters(values):
    """Older files do not know the input limiter. Use the defaults of the amplifier."""
    for place in range(CHANNELS):
        for member, default in ((Member.THRESHOLD, 24.0), (Member.RELEASE, 50.0)):
            address = (Block.LIMITER, member, place, 0)
            if values.get(address) is None:
                values[address] = default


def create_preset(values, name, basis):
    """{address: number or text} -> preset."""
    values = dict(values)
    _add_missing_input_limiters(values)
    missing = [address for address in PRESET_ADDRESSES if values.get(address) is None]
    if missing:
        raise PresetError(f"Im IPD-Preset fehlen {len(missing)} Werte")
    channels = [
        {
            **_describe_side(values, OUTPUT + channel),
            "ein": _describe_side(values, channel),
            "mix": _describe_mixer(values, channel),
        }
        for channel in range(CHANNELS)
    ]
    return {
        "amp": "IPD",
        "name": name,
        "kanaele": channels,
        "kopplung": [bool(values[address]) for address in LINK_ADDRESSES],
        "basis": basis,
    }


# ---------- Preset -> values ----------


def _crossover_values(side, place):
    values = {}
    for block, crossover in ((Block.HIGH_PASS, side["hp"]), (Block.LOW_PASS, side["lp"])):
        if crossover["typ"] not in _CROSSOVER_CODES:
            raise PresetError(f"Weiche {crossover['typ']} gibt es auf dem IPD nicht")
        values[(block, Member.HZ, place, 0)] = crossover["hz"]
        values[(block, Member.TYPE, place, 0)] = _CROSSOVER_CODES[crossover["typ"]]
        values[(block, Member.ENABLED, place, 0)] = int(crossover["an"])
    return values


def _band_values(band, place, number):
    if band["typ"] not in _EQ_CODES:
        raise PresetError(f"Filtertyp {band['typ']} gibt es auf dem IPD nicht")
    return {
        (Block.EQ, Member.DB, place, number): band["db"],
        (Block.EQ, Member.HZ, place, number): band["hz"],
        (Block.EQ, Member.Q, place, number): band["q"],
        (Block.EQ, Member.TYPE, place, number): _EQ_CODES[band["typ"]],
        (Block.EQ, Member.ENABLED, place, number): int(band["an"]),
    }


def _side_values(side, place):
    if len(side["eq"]) != EQ_BANDS:
        raise PresetError("Der IPD hat 10 EQ-Bänder")
    values = _crossover_values(side, place)
    for number, band in enumerate(side["eq"]):
        values.update(_band_values(band, place, number))
    limiter = side["schutz"]
    settings = {
        (Block.GAIN, Member.DB): side["gain"],
        (Block.MUTE, Member.MUTED): int(not side["offen"]),
        (Block.DELAY, Member.MILLISECONDS): side["delay"],
        (Block.POLARITY, Member.INVERTED): int(side["invert"]),
        (Block.NAME, Member.TEXT): side["name"],
        (Block.LIMITER, Member.THRESHOLD): limiter["limit_dbv"],
        (Block.LIMITER, Member.RELEASE): limiter["limit_release"],
        (Block.COMPRESSOR, Member.THRESHOLD): limiter["komp_dbv"],
        (Block.COMPRESSOR, Member.RATIO): limiter["komp_ratio"],
        (Block.COMPRESSOR, Member.ATTACK): limiter["komp_attack"],
        (Block.COMPRESSOR, Member.HOLD): limiter["komp_hold"],
        (Block.COMPRESSOR, Member.RELEASE): limiter["komp_release"],
        (Block.COMPRESSOR, Member.DB): limiter["komp_gain"],
    }
    values.update({(*kind, place, 0): value for kind, value in settings.items()})
    return values


def preset_values(preset):
    """Preset -> {address: number or text} for all addresses that can be written."""
    if len(preset["kanaele"]) != CHANNELS:
        raise PresetError("Der IPD hat 2 Kanäle")
    values = {}
    for index, channel in enumerate(preset["kanaele"]):
        values.update(_side_values(channel, OUTPUT + index))
        values.update(_side_values(channel["ein"], index))
        for number, source in enumerate(channel["mix"]):
            values[(Block.MIXER, Member.DB, index, number)] = source["db"]
            values[(Block.MIXER, Member.ENABLED, index, number)] = int(source["an"])
    for address, is_linked in zip(LINK_ADDRESSES, preset["kopplung"]):
        values[address] = int(is_linked)
    return values


def encode_preset(preset):
    """Preset -> {address: bytes}, as the amplifier sends them."""
    return {
        address: encode_value(address, value) for address, value in preset_values(preset).items()
    }


def without_link(preset):
    """Preset with both links off.

    The link only copies settings from A to B once and couples nothing during operation (measured
    24.12.2026). The program writes both channels itself, so the link always stays off.
    """
    return {**preset, "kopplung": [False, False]}


# ---------- Files ----------


def read_file(data, name=None):
    """.icpreset file -> preset."""
    try:
        values = {tuple(address): value for address, value in read_values(data).items()}
    except Exception:  # noqa: BLE001  damaged files raise many kinds of errors
        raise PresetError("Keine lesbare .icpreset-Datei") from None
    own_name = str(values.get(PRESET_NAME_ADDRESS) or "").strip()
    basis = base64.b64encode(data).decode()
    return create_preset(values, name or own_name or "IPD", basis)


def _is_unknown_input_limiter(address, stored):
    return address not in stored and address[0] == Block.LIMITER and address[2] < OUTPUT


def write_file(preset):
    """Preset -> .icpreset file. Only changed values are replaced."""
    has_basis = preset.get("basis")
    template = base64.b64decode(has_basis) if has_basis else read_template("empty.icpreset")
    stored = {tuple(address): value for address, value in read_values(template).items()}
    changed = {}
    for address, value in preset_values(preset).items():
        if _is_unknown_input_limiter(address, stored):
            continue
        if _encode_unchecked(address, value) != _encode_unchecked(address, stored[address]):
            _check_value(address, value)
            changed[address] = value
    name = preset["name"][:_TEXT_SIZE]
    if str(stored.get(PRESET_NAME_ADDRESS) or "").strip() != name:
        changed[PRESET_NAME_ADDRESS] = name
    file_name = re.sub(r"[^\w .+-]", "_", preset["name"])[:40] or "Preset"
    return replace_values(template, changed, file_name)


# ---------- Neutral channel ----------


def _neutral_channel():
    return {
        "name": "",
        "gain": 0.0,
        "offen": True,
        "delay": 0.0,
        "invert": False,
        "aus": False,
        "hp": {"an": False, "typ": "BW24", "hz": 20.0},
        "lp": {"an": False, "typ": "BW24", "hz": 20000.0},
        "eq": empty_bands(EQ_BANDS),
    }


def neutral_preset():
    preset = read_file(read_template("empty.icpreset"), "Neu")
    for channel in preset["kanaele"]:
        channel.update(_neutral_channel())
    return preset
