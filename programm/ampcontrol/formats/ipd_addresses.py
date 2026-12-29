# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Addresses of the settings in an IPD2400: (block, member, place, number)."""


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
    COMMAND = 11
    COMPRESSOR = 12
    DEVICE = 13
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
    SLOT = 18
    ENABLED = 24
    LINKED = 25
    BUTTON = 26
    RATIO = 27
    RIGHTS = 30
    STATUS = 35


# Third number of an address: inputs A and B are 0 and 1, outputs A and B are 128 and 129
OUTPUT = 128
CHANNELS = 2
MIXER_INPUTS = 4
EQ_BANDS = 10

TEXT_FORMAT = "16s"
TEXT_SIZE = 16

VALUE_FORMATS = {
    Member.DB: (">h", 100),
    Member.HZ: (">H", 1),
    Member.Q: (">H", 10),
    Member.TYPE: ("B", 1),
    Member.THRESHOLD: (">h", 100),
    Member.ATTACK: (">h", 1),
    Member.RELEASE: (">h", 1),
    Member.HOLD: (">h", 1),
    Member.MILLISECONDS: (">L", 1000),
    Member.MUTED: ("B", 1),
    Member.INVERTED: ("B", 1),
    Member.TEXT: (TEXT_FORMAT, 1),
    Member.SLOT: (">L", 1),
    Member.ENABLED: ("B", 1),
    Member.LINKED: ("B", 1),
    Member.RATIO: (">h", 10),
    Member.STATUS: (">L", 1),
}
"""Member -> (binary format, factor between the shown and the stored value)."""

PRESET_NAME = (Block.PRESET, Member.TEXT, 0, 0)
INPUT_LINK = (Block.LINK, Member.LINKED, 0, 2)
OUTPUT_LINK = (Block.LINK, Member.LINKED, OUTPUT, 2)
LINKS = (INPUT_LINK, OUTPUT_LINK)

_PLACE_NAMES = {0: "Eingang 1", 1: "Eingang 2", 128: "Ausgang 1", 129: "Ausgang 2"}
_SIDE_SETTINGS = {
    "Name": (Block.NAME, Member.TEXT),
    "Gain dB": (Block.GAIN, Member.DB),
    "Mute": (Block.MUTE, Member.MUTED),
    "Polaritaet gedreht": (Block.POLARITY, Member.INVERTED),
    "Delay ms": (Block.DELAY, Member.MILLISECONDS),
    "Hochpass/Hz": (Block.HIGH_PASS, Member.HZ),
    "Hochpass/Typ": (Block.HIGH_PASS, Member.TYPE),
    "Hochpass/Ein": (Block.HIGH_PASS, Member.ENABLED),
    "Tiefpass/Hz": (Block.LOW_PASS, Member.HZ),
    "Tiefpass/Typ": (Block.LOW_PASS, Member.TYPE),
    "Tiefpass/Ein": (Block.LOW_PASS, Member.ENABLED),
    "Limiter/Schwelle dB": (Block.LIMITER, Member.THRESHOLD),
    "Limiter/Release": (Block.LIMITER, Member.RELEASE),
    "Kompressor/Schwelle dB": (Block.COMPRESSOR, Member.THRESHOLD),
    "Kompressor/Ratio": (Block.COMPRESSOR, Member.RATIO),
    "Kompressor/Attack": (Block.COMPRESSOR, Member.ATTACK),
    "Kompressor/Hold": (Block.COMPRESSOR, Member.HOLD),
    "Kompressor/Release": (Block.COMPRESSOR, Member.RELEASE),
    "Kompressor/Gain dB": (Block.COMPRESSOR, Member.DB),
}
_BAND_SETTINGS = {
    "Typ": Member.TYPE,
    "Hz": Member.HZ,
    "Q": Member.Q,
    "dB": Member.DB,
    "Ein": Member.ENABLED,
}


def _name_addresses():
    names = {INPUT_LINK: "Kopplung/Eingaenge", OUTPUT_LINK: "Kopplung/Ausgaenge"}
    for channel, letter in enumerate("AB"):
        for source in range(MIXER_INPUTS):
            mixer = f"Mixer {letter}{source + 1}"
            names[(Block.MIXER, Member.DB, channel, source)] = f"{mixer}/Pegel dB"
            names[(Block.MIXER, Member.ENABLED, channel, source)] = f"{mixer}/Ein"
    for place, place_name in _PLACE_NAMES.items():
        for setting, kind in _SIDE_SETTINGS.items():
            names[(*kind, place, 0)] = f"{place_name}/{setting}"
        for band in range(EQ_BANDS):
            for setting, member in _BAND_SETTINGS.items():
                address = (Block.EQ, member, place, band)
                names[address] = f"{place_name}/EQ {band + 1}/{setting}"
    return names


PRESET_ADDRESSES = _name_addresses()
"""All settings that belong to a preset: {address: German name for the user}. Read in this order."""
