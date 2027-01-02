# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""How much louder an IPD gets by another preset. Same filter formulas as in ui/setup/filters.js.

Crossovers, and the types band pass, high pass and low pass of the EQ are left out.
"""

import math

_SAMPLE_RATE = 96000
_LOWEST_HZ = 20
_HIGHEST_HZ = 20000
_POINTS_PER_OCTAVE = 12
_GRID = [
    _LOWEST_HZ * 2 ** (i / _POINTS_PER_OCTAVE)
    for i in range(math.ceil(math.log2(_HIGHEST_HZ / _LOWEST_HZ) * _POINTS_PER_OCTAVE))
]
_FLAT_DB = 0.1
"""Below this difference the change is the same at all frequencies."""
_SILENT_DB = -48
"""Lowest level of the mixer. Notches and inputs that are switched off count as this."""


def _shelf_damping(amplitude, decibels_per_octave):
    slope = max(0.25, (min(25, max(3, decibels_per_octave)) - 6) * 5 / 48)
    return math.sqrt(max(0, (amplitude + 1 / amplitude) * (1 / slope - 1) + 2))


def _response(type_, s, amplitude, q):
    """Analog prototype of a band at s, which is 1j at its center. Returns (above, below)."""
    if type_ == "Glocke":
        return s * s + s * amplitude / q + 1, s * s + s / (amplitude * q) + 1
    if type_ == "Notch":
        return s * s + 1, s * s + s / q + 1
    if type_ == "High Shelf":
        s = 1 / s
    elif type_ != "Low Shelf":
        return 1, 1
    middle = s * math.sqrt(amplitude) * _shelf_damping(amplitude, q)
    return amplitude * (s * s + middle + amplitude), amplitude * s * s + middle + 1


def _band_level(band, frequency):
    """Effect of an EQ band in dB."""
    if not band["an"]:
        return 0

    def warped(hz):
        """The bilinear transform of the digital filter."""
        return math.tan(math.pi * hz / _SAMPLE_RATE)

    s = 1j * warped(frequency) / warped(band["hz"])
    above, below = _response(band["typ"], s, 10 ** (band["db"] / 40), max(0.05, band["q"]))
    return max(_SILENT_DB, 20 * math.log10(max(1e-9, abs(above)) / abs(below)))


def _mixer_level(mixer):
    """In dB, if all inputs carry the same signal. Analog and AES are the same input twice."""
    factors = [10 ** (source["db"] / 20) if source["an"] else 0 for source in mixer]
    total = sum(max(factors[i], factors[i + 2]) for i in range(2))
    return max(_SILENT_DB, 20 * math.log10(max(1e-9, total)))


def _fixed_level(channel):
    return (
        channel["gain"]
        + channel["ein"]["gain"]
        + channel["schutz"]["komp_gain"]
        + _mixer_level(channel["mix"])
    )


def _bands(channel):
    return channel["eq"] + channel["ein"]["eq"]


def _level(channel, frequency):
    return _fixed_level(channel) + sum(_band_level(band, frequency) for band in _bands(channel))


def largest_increase(before, after, output):
    """Like the function for the CVR, but before and after are presets."""
    channels = before["kanaele"][output], after["kanaele"][output]
    centers = {band["hz"] for channel in channels for band in _bands(channel)}
    frequencies = [*_GRID, *(hz for hz in centers if _LOWEST_HZ <= hz <= _HIGHEST_HZ)]
    changes = [(_level(channels[1], f) - _level(channels[0], f), f) for f in frequencies]
    largest, frequency = max(changes)
    is_flat = largest - min(changes)[0] <= _FLAT_DB
    return largest, 0 if is_flat else frequency
