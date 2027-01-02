# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Decodes the answers of the CVR that are not settings."""

import struct

_UMLAUTS = "äöüÄÖÜß".encode("latin-1")
_MIN_IDENTITY_SIZE = 71
_NAME = slice(32, 64)
MIN_READINGS_SIZE = 92
_STATES = {
    0: "normal",
    1: "Standby",
    2: "Schutz oder Fehler",
    # "Open circuit" in a description of the protocol, so perhaps "no load connected". Not tested
    # at an amplifier yet: no alarm, and never called "offen", which means "not muted" here.
    3: "Zustand 3",
    4: "Überlast",
    5: "Clip",
    6: "DC-Schutz",
    7: "Netzteilfehler",
    8: "-",
}
_FAULT_STATES = (2, 4, 6, 7)


def decode_name(data):
    """The software of the manufacturer writes names in a Chinese encoding. In it, two umlauts
    side by side would be a Chinese character, like "öß" in "Größe"."""
    data = data.split(b"\0")[0]
    if all(byte < 128 or byte in _UMLAUTS for byte in data):
        return data.decode("latin-1").strip()
    try:
        return data.decode("gb2312").strip()
    except UnicodeDecodeError:
        return data.decode("latin-1").strip()


def decode_identity(content):
    """Name of the amplifier, None if the answer is incomplete."""
    return decode_name(content[_NAME]) if len(content) >= _MIN_IDENTITY_SIZE else None


def decode_readings(content):
    """Temperatures, volts, amperes and states of the four channels, as sent to the page."""

    def floats(offset, count, digits=2):
        values = struct.unpack_from(f"<{count}f", content, offset)
        return [round(value, digits) for value in values]

    return {
        "temperatur_c": floats(0, 4),
        "netzteil_c": floats(16, 1)[0],
        "ausgang_v": floats(20, 4),
        "ausgang_a": floats(36, 4, 4),
        "zustand": [_STATES.get(state, state) for state in content[52:56]],
        "stoerung": [_STATES[s] if s in _FAULT_STATES else "" for s in content[52:56]],
        "eingang_v": floats(56, 4, 4),
        "begrenzung_db": floats(72, 4),
        "eingang_clip": ["Clip" if is_ok == 0 else "ok" for is_ok in content[88:92]],
    }
