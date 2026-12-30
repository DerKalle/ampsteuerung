# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""How much louder a CVR gets by a change. Same filter formulas as measured at the amplifier."""

import cmath
import math

from ...formats import cvr

_SAMPLE_RATE = 48000
_LOWEST_HZ = 20
_HIGHEST_HZ = 20000
_POINTS_PER_OCTAVE = 12
_BANDS = range(1, cvr.EQ_BANDS + 1)
_LOW_SHELVES = ("Low Shelf", "GenLow", "BWLowShelf", "BesLowShelf")
"""The last three have slightly different curves, close enough for this question."""
_FLAT_DB = 0.1
"""Below this difference the change is the same at all frequencies."""


def _peaking(amplitude, w, q):
    alpha = math.sin(w) / 2 / max(0.05, q)
    cos = -2 * math.cos(w)
    numerator = (1 + alpha * amplitude, cos, 1 - alpha * amplitude)
    return numerator, (1 + alpha / amplitude, cos, 1 - alpha / amplitude)


def _shelf(amplitude, w, slope, side):
    """side: 1 for a low shelf, -1 for a high shelf."""
    A = amplitude  # noqa: N806  name in all books
    cos = side * math.cos(w)
    slope_term = (A + 1 / A) * (1 / max(0.05, slope) - 1) + 2
    root = math.sqrt(A) * math.sin(w) * math.sqrt(max(0, slope_term))
    numerator = (
        A * (A + 1 - (A - 1) * cos + root),
        side * 2 * A * (A - 1 - (A + 1) * cos),
        A * (A + 1 - (A - 1) * cos - root),
    )
    denominator = (
        A + 1 + (A - 1) * cos + root,
        -side * 2 * (A - 1 + (A + 1) * cos),
        A + 1 + (A - 1) * cos - root,
    )
    return numerator, denominator


def _band_level(code, frequency, hz, db, q):
    """Effect of an EQ band in dB."""
    type_ = cvr.EQ_TYPES[code] if code >= 0 else None
    if type_ is None or type_.startswith("Allpass"):
        return 0.0
    amplitude = 10 ** (db / 40)
    w = 2 * math.pi * hz / _SAMPLE_RATE
    if type_ == "Glocke":
        numerator, denominator = _peaking(amplitude, w, q)
    else:
        side = 1 if type_ in _LOW_SHELVES else -1
        numerator, denominator = _shelf(amplitude, w, q, side)
    z = cmath.rect(1, -2 * math.pi * frequency / _SAMPLE_RATE)

    def level(b):
        return abs(b[0] + b[1] * z + b[2] * z * z)

    return 20 * math.log10(max(1e-6, level(numerator)) / max(1e-9, level(denominator)))


def _eq_level(values, side, frequency):
    if values[side + "_bypass"]:
        return 0
    return sum(
        _band_level(
            values[f"{side}{band}_type"],
            frequency,
            values[f"{side}{band}_hz"],
            values[f"{side}{band}_db"],
            values[f"{side}{band}_q"],
        )
        for band in _BANDS
    )


def _output_level(channels, output, frequency):
    """Level of an output if all inputs carry the same signal. The input EQ is before the mixer."""
    values = channels[output]
    sources = [i for i in range(cvr.INPUTS) if values[f"mix{i}"][1]] or [output]
    total = sum(
        10 ** ((values[f"mix{i}"][0] + _eq_level(channels[i], "in", frequency)) / 20)
        for i in sources
    )
    return values["trim"] + _eq_level(values, "out", frequency) + 20 * math.log10(total)


def _test_frequencies(*states):
    """A fine grid and the centers of all bands, so that narrow bands are not missed."""
    octaves = math.log2(_HIGHEST_HZ / _LOWEST_HZ)
    steps = math.ceil(octaves * _POINTS_PER_OCTAVE)
    grid = {_LOWEST_HZ * 2 ** (i / _POINTS_PER_OCTAVE) for i in range(steps)}
    centers = {
        values[f"{side}{band}_hz"]
        for channels in states
        for values in channels
        for side in ("in", "out")
        for band in _BANDS
    }
    return grid | {hz for hz in centers if _LOWEST_HZ <= hz <= _HIGHEST_HZ}


def largest_increase(before, after, output):
    """Largest increase at an output between 20 Hz and 20 kHz: (dB, Hz).

    Hz is 0 if the change is the same everywhere. before, after: for each channel {field: value}.
    Also finds cuts that were switched off or moved.
    """
    changes = [
        (_output_level(after, output, f) - _output_level(before, output, f), f)
        for f in _test_frequencies(before, after)
    ]
    largest, frequency = max(changes)
    is_flat = largest - min(changes)[0] <= _FLAT_DB
    return largest, 0 if is_flat else frequency
