# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Helpers shared by the preset formats."""

import math
from pathlib import Path

from ..errors import UserError

CHANNEL_LABELS = {"CVR": "1234", "IPD": "AB"}
"""Names of the outputs as printed on the amplifiers."""
_TEMPLATES = Path(__file__).parent / "templates"


class PresetError(UserError, ValueError):
    """Unusable data or a value out of range. The German text is shown to the user."""


def read_template(name):
    """Bytes of an empty preset: empty.sd, empty.sl or empty.icpreset."""
    return (_TEMPLATES / name).read_bytes()


def rounded(value, digits=3):
    return round(float(value), digits)


def rounded_down(value, digits=2):
    """For levels and limiters: rounding must never make anything louder."""
    factor = 10**digits
    tolerance = 1e-6  # Otherwise 0.29 * 100 would become 28
    return round(math.floor(value * factor + tolerance) / factor, digits)


def clamp(value, low, high):
    return min(high, max(low, value))


def check_range(name, value, low, high):
    """Return the value as float or raise a PresetError that names the allowed range."""
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise PresetError(f"{name}: keine Zahl") from None
    tolerance = 1e-9
    if not math.isfinite(value) or not low - tolerance <= value <= high + tolerance:
        raise PresetError(f"{name}: {value:g} liegt außerhalb von {low:g} bis {high:g}")
    return value


def empty_band():
    return {"an": False, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}


def empty_bands(count):
    return [empty_band() for _ in range(count)]
