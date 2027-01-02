# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Converts EQ bands between CVR and IPD. Returns (result, notes for the user)."""

import math

from . import cvr, ipd
from .common import clamp, empty_bands
from .response import band_response, decibels, notch_as_peaking

_EQ_BANDS = {"CVR": cvr.EQ_BANDS, "IPD": ipd.EQ_BANDS}
_MAX_BAND_DB = {"CVR": 40, "IPD": 12}
"""More is spread over several equal bands."""
_FREQUENCY_RANGE = {"CVR": (10, 24000), "IPD": (20, 20000)}
_MAX_CVR_QUALITY = 29
_IPD_QUALITY_RANGE = (0.1, 25)
_IPD_SHELF_RANGE = (8.4, 25)
"""In dB per octave."""

_SHELVES = ("Low Shelf", "High Shelf")
_PASS_FILTERS = ("Hochpass", "Tiefpass", "Bandpass")
_TYPES_WITHOUT_LEVEL = ("Allpass", "Allpass 1", "Notch", *_PASS_FILTERS)
_KNOWN_TYPES = {
    "CVR": ("Glocke", *_SHELVES, "Allpass", "Allpass 1"),
    "IPD": ("Glocke", *_SHELVES, "Allpass", "Notch", *_PASS_FILTERS),
}

_SAME_CURVE_BELOW_HZ = 5000
"""Above, the curves of CVR and IPD differ because of their sample rates of 48 and 96 kHz."""
_COST_OF_A_CUT = 3
"""A missing cut makes the output louder, so rather leave out a boost up to three times as large."""
_COST_OF_AN_ALL_PASS = 12


def describe_number(value, digits=1):
    return f"{round(value, digits):g}".replace(".", ",")


def describe_band(band):
    return f"{band['typ']} {describe_number(band['hz'])} Hz"


class _Plan:
    """A band for the other amplifier, spread over `count` equal bands."""

    def __init__(self, band, target):
        self.band = band
        self._max_db = _MAX_BAND_DB[target]
        self.count = max(1, math.ceil(abs(band["db"]) / self._max_db))

    def level(self, count=None):
        """Possible level in dB of all bands together."""
        limit = self._max_db * (self.count if count is None else count)
        return clamp(self.band["db"], -limit, limit)

    @property
    def cost(self):
        """How much it matters to have one band less."""
        if self.band["typ"] == "Allpass":
            return _COST_OF_AN_ALL_PASS
        loss = abs(self.level() - self.level(self.count - 1))
        return loss * _COST_OF_A_CUT if self.band["db"] < 0 else loss


# ---------- Quality ----------


def _shelf_slope_for_ipd(s):
    """The CVR stores the slope of a shelf as S, the IPD in dB per octave."""
    return 6 + 9.6 * s


def _shelf_slope_for_cvr(decibels_per_octave):
    return max(0.25, (clamp(decibels_per_octave, 3, 25) - 6) * 5 / 48)


def _direct_quality(band, target):
    if band["typ"] in _SHELVES:
        convert = _shelf_slope_for_ipd if target == "IPD" else _shelf_slope_for_cvr
        return convert(band["q"])
    if band["typ"] == "Allpass":
        return band["q"] * 2 if target == "IPD" else band["q"] / 2
    return band["q"]


def _possible_quality(quality, type_, target):
    if target == "CVR":
        return round(clamp(quality, 0, _MAX_CVR_QUALITY), 3)
    return round(
        clamp(quality, *(_IPD_SHELF_RANGE if type_ in _SHELVES else _IPD_QUALITY_RANGE)), 1
    )


def _frequencies_around(band):
    """Dense in the band itself, and coarse far away from it."""
    width = 4 / max(0.3, band["q"]) if band["typ"] == "Glocke" else 3
    octaves = {width * i / 20 for i in range(-20, 21)} | {i / 4 for i in range(-16, 17)}
    frequencies = (band["hz"] * 2**octave for octave in octaves)
    return [f for f in frequencies if 15 <= f <= 20000]


def _fit_quality(plan, part, source, target):
    """Quality with which `count` times `part` comes closest to the curve of the other amplifier."""
    wanted = band_response({**plan.band, "db": plan.level()}, source)
    goals = [(f, decibels(wanted(f))) for f in _frequencies_around(plan.band)]

    def largest_error(quality):
        respond = band_response({**part, "q": quality}, target)
        return max(abs(plan.count * decibels(respond(f)) - goal) for f, goal in goals)

    def best(qualities):
        possible = {_possible_quality(q, part["typ"], target) for q in qualities}
        return min(sorted(possible), key=largest_error)

    coarse = best(part["q"] * (4 + step) / 10 for step in range(17))
    return best([part["q"], *(coarse * (1 + step / 50) for step in range(-5, 6))])


def _needs_fit(plan):
    if plan.count > 1:
        return True
    return plan.band["typ"] == "Glocke" and plan.band["hz"] >= _SAME_CURVE_BELOW_HZ


# ---------- Bands ----------


def _plan_band(band, source, target):
    """Returns (list of plans, notes)."""
    if band["typ"] not in _KNOWN_TYPES[source]:
        return [], [f"{describe_band(band)} fehlt, die Kurve ist nicht bekannt"]
    if band["typ"] == "Notch" and target == "CVR":
        note = f"{describe_band(band)} ist jetzt eine Glocke mit -24 dB"
        return [_Plan(notch_as_peaking(band), target)], [note]
    if band["typ"] not in _KNOWN_TYPES[target]:
        is_phase_only = band["typ"] == "Allpass 1"
        effect = ", die Phase ändert sich" if is_phase_only else ""
        return [], [f"{describe_band(band)} im EQ fehlt{effect}"]
    return [_Plan(band, target)], []


def _make_room(plans, limit):
    """Leave out what matters least. Returns notes."""
    surplus = sum(plan.count for plan in plans) - limit
    reduced = []
    for _ in range(surplus):
        plan = min((plan for plan in plans if plan.count), key=lambda plan: plan.cost)
        plan.count -= 1
        if plan not in reduced:
            reduced.append(plan)
    if not reduced:
        return []
    effects = []
    for plan in reduced:
        level = f"nur {describe_number(plan.level())} dB" if plan.count else "fehlt"
        effects.append(f"{describe_number(plan.band['hz'])} Hz {level}")
    return ["Zu viele EQ-Bänder: " + ", ".join(effects)]


def _build_bands(plan, source, target):
    """Returns (bands, notes)."""
    band = plan.band
    quality = _direct_quality(band, target)
    low, high = _FREQUENCY_RANGE[target]
    hz = clamp(band["hz"], low, high)
    part = {
        **band,
        "hz": float(round(hz)) if target == "IPD" else hz,
        "db": round(plan.level() / max(1, plan.count), 2),
        "q": _possible_quality(quality, band["typ"], target),
    }
    notes = []
    is_shelf = band["typ"] in _SHELVES
    if is_shelf and target == "IPD" and abs(quality - part["q"]) > 0.1:
        slope = describe_number(part["q"])
        notes.append(
            f"{describe_band(band)}: S {describe_number(band['q'], 2)} geht nicht, "
            f"jetzt {slope} dB/Okt"
        )
    if _needs_fit(plan):
        part["q"] = _fit_quality(plan, part, source, target)
    return [dict(part) for _ in range(plan.count)], notes


def _has_effect(band):
    return abs(band["db"]) > 0.01 or band["typ"] in _TYPES_WITHOUT_LEVEL


def convert_eq(bands, source, target):
    if source == target:
        return bands, []
    plans = []
    notes = []
    for band in bands:
        if band["an"] and _has_effect(band):
            new_plans, new_notes = _plan_band(band, source, target)
            plans += new_plans
            notes += new_notes
    limit = _EQ_BANDS[target]
    notes += _make_room(plans, limit)
    converted = []
    for plan in plans:
        new_bands, new_notes = _build_bands(plan, source, target)
        converted += new_bands
        notes += new_notes
    return converted + empty_bands(limit - len(converted)), notes
