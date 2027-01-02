# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Frequency response of the filters of both amplifiers, as complex factors.

Same formulas as programm/ui/setup/filters.js, as measured at the amplifiers. Not measured and only
assumed are the types Hochpass, Tiefpass and Bandpass in the EQ of the IPD.
"""

import cmath
import math

from .common import clamp

SAMPLE_RATES = {"CVR": 48000, "IPD": 96000}
LOW_SHELVES = ("Low Shelf", "GenLow", "BWLowShelf", "BesLowShelf")
"""The last three have slightly different curves, close enough to compare levels."""
_MIN_QUALITY = 0.05
_NOTCH_DEPTH_DB = -24.0

_BUTTERWORTH_SECTIONS = {
    1: [(1, 1)],
    2: [(1, math.sqrt(2), 1)],
    3: [(1, 1), (1, 1, 1)],
    4: [(1, 0.76536686, 1), (1, 1.84775907, 1)],
    6: [(1, 0.51763809, 1), (1, 1.41421356, 1), (1, 1.93185165, 1)],
    8: [(1, 0.39018064, 1), (1, 1.11114047, 1), (1, 1.66293922, 1), (1, 1.96157056, 1)],
}
_BESSEL_SECTION = (1, math.sqrt(3), 1)
_IPD_BESSEL_SECTIONS = {
    1: [(1, 1)],
    2: [_BESSEL_SECTION],
    3: [(1, 2.4329, 2.4662, 1)],
    4: [(1, 3.1239, 4.3916, 3.2011, 1)],
}


def decibels(factor):
    return 20 * math.log10(max(1e-15, abs(factor)))


# ---------- Crossovers ----------


def slope_of(type_):
    """Slope of a crossover in dB per octave: 24 for LR24."""
    return int("".join(character for character in type_ if character.isdigit()))


def _crossover_sections(type_, amp):
    order = slope_of(type_) // 6
    if type_.startswith("BW"):
        return _BUTTERWORTH_SECTIONS[order]
    if type_.startswith("LR"):
        return 2 * _BUTTERWORTH_SECTIONS[order // 2]
    if amp == "CVR":
        # The CVR builds higher orders from identical second-order sections
        return order // 2 * [_BESSEL_SECTION]
    return _IPD_BESSEL_SECTIONS[order]


def _polynomial(coefficients, point):
    result = 0
    for coefficient in coefficients:
        result = result * point + coefficient
    return result


def _crossover(crossover, amp, is_high_pass):
    sections = _crossover_sections(crossover["typ"], amp)
    hz = crossover["hz"]

    def respond(frequency):
        point = complex(0, -hz / frequency if is_high_pass else frequency / hz)
        result = 1
        for section in sections:
            result /= _polynomial(section, point)
        return result

    return respond


# ---------- EQ bands ----------
# Each function returns the coefficients (numerator, denominator) of a second-order filter.


def _peaking(cos, sin, band, _):
    amplitude = 10 ** (band["db"] / 40)
    alpha = sin / 2 / max(_MIN_QUALITY, band["q"])
    boost, cut = alpha * amplitude, alpha / amplitude
    return (1 + boost, -2 * cos, 1 - boost), (1 + cut, -2 * cos, 1 - cut)


def _shelf_slope(band, amp):
    """The CVR stores the slope as S, the IPD in dB per octave."""
    if amp == "CVR":
        return max(_MIN_QUALITY, band["q"])
    return max(0.25, (clamp(band["q"], 3, 25) - 6) * 5 / 48)


def _shelf(cos, sin, band, amp):
    side = 1 if band["typ"] in LOW_SHELVES else -1
    cos *= side
    A = 10 ** (band["db"] / 40)  # noqa: N806  name in all books
    slope_term = (A + 1 / A) * (1 / _shelf_slope(band, amp) - 1) + 2
    root = math.sqrt(A) * sin * math.sqrt(max(0, slope_term))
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


def _all_pass(cos, sin, band, amp):
    quality = band["q"] / 2 if amp == "IPD" else band["q"]
    alpha = sin / 2 / max(_MIN_QUALITY, quality)
    return (1 - alpha, -2 * cos, 1 + alpha), (1 + alpha, -2 * cos, 1 - alpha)


def notch_as_peaking(band):
    """Peaking filter that is as wide as the notch and -24 dB deep.

    The center of a notch is infinitely deep but has no width, so it would spoil every comparison.
    """
    quality = band["q"] / 10 ** (_NOTCH_DEPTH_DB / 40)
    return {**band, "typ": "Glocke", "db": _NOTCH_DEPTH_DB, "q": round(quality, 3)}


def _notch(cos, sin, band, amp):
    return _peaking(cos, sin, notch_as_peaking(band), amp)


def _pass_filter(numerator, cos, sin, band):
    alpha = sin / 2 / max(_MIN_QUALITY, band["q"])
    return numerator, (1 + alpha, -2 * cos, 1 - alpha)


def _high_pass(cos, sin, band, _):
    half = (1 + cos) / 2
    return _pass_filter((half, -2 * half, half), cos, sin, band)


def _low_pass(cos, sin, band, _):
    half = (1 - cos) / 2
    return _pass_filter((half, 2 * half, half), cos, sin, band)


def _band_pass(cos, sin, band, _):
    alpha = sin / 2 / max(_MIN_QUALITY, band["q"])
    return _pass_filter((alpha, 0, -alpha), cos, sin, band)


_COEFFICIENTS = {
    "Glocke": _peaking,
    "Notch": _notch,
    "Allpass": _all_pass,
    "Hochpass": _high_pass,
    "Tiefpass": _low_pass,
    "Bandpass": _band_pass,
}


def _first_order_all_pass(hz):
    def respond(frequency):
        ratio = frequency / hz
        return complex(1, -ratio) / complex(1, ratio)

    return respond


def band_response(band, amp):
    """Function of the frequency for one EQ band, switched on or not."""
    if band["typ"] == "Allpass 1":
        return _first_order_all_pass(band["hz"])
    sample_rate = SAMPLE_RATES[amp]
    w = 2 * math.pi * band["hz"] / sample_rate
    calculate = _COEFFICIENTS.get(band["typ"], _shelf)
    b, a = calculate(math.cos(w), math.sin(w), band, amp)

    def respond(frequency):
        z = cmath.rect(1, -2 * math.pi * frequency / sample_rate)
        return (b[0] + z * (b[1] + z * b[2])) / (a[0] + z * (a[1] + z * a[2]))

    return respond


def filter_response(part, amp):
    """Function of the frequency for crossovers and EQ of a channel or its input.

    `part` can be incomplete, like a part that the user copied.
    """
    factors = [
        _crossover(part[key], amp, key == "hp")
        for key in ("hp", "lp")
        if key in part and part[key]["an"]
    ]
    if not part.get("aus"):
        factors += [band_response(band, amp) for band in part.get("eq", ()) if band["an"]]

    def respond(frequency):
        result = 1
        for factor in factors:
            result *= factor(frequency)
        return result

    return respond


def filter_frequencies(part):
    """Where narrow filters have their peak."""
    return {band["hz"] for band in part.get("eq", ()) if band["an"]}
