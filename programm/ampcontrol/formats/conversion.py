# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Converts a channel between CVR and IPD. Every function returns (result, notes for the user)."""

import cmath
import math
import re

from . import cvr, ipd
from .common import clamp, empty_bands

_SAMPLE_RATES = {"CVR": 48000, "IPD": 96000}
_EQ_BANDS = {"CVR": cvr.EQ_BANDS, "IPD": ipd.EQ_BANDS}
_CROSSOVER_TYPES = {"CVR": cvr.CROSSOVER_TYPES, "IPD": list(ipd.CROSSOVER_TYPES.values())}
_OFF_FREQUENCIES = {
    ("CVR", "Hochpass"): 20.0,
    ("CVR", "Tiefpass"): 19900.0,
    ("IPD", "Hochpass"): 20.0,
    ("IPD", "Tiefpass"): 20000.0,
}
_TYPES_WITHOUT_LEVEL = ("Allpass", "Allpass 1", "Notch")
_SHELVES = ("Low Shelf", "High Shelf")

_IPD_MAX_BAND_DB = 12
_IPD_MAX_PEAK_DBV = 36.82
_IPD_MAX_RMS_DBV = 39.78
_CVR_MAX_DELAY_MS = 20
_CVR_GAIN = 33.0
_CVR_MAX_TRIM = 18
_RELEASE_PRODUCT = 16000
"""Decay in ms times release in dB/s, so that both limiters recover equally fast."""
_DEFAULT_LOWEST_HZ = 30.0


# ---------- EQ ----------


def _shelf_slope_for_ipd(s):
    """The CVR stores the slope of a shelf as S, the IPD in dB per octave."""
    return round(clamp(6 + 9.6 * s, 8.4, 25.0), 1)


def _shelf_slope_for_cvr(decibels_per_octave):
    return round(max(0.25, (clamp(decibels_per_octave, 3.0, 25.0) - 6) * 5 / 48), 3)


def _peaking_level(frequency, band, sample_rate):
    """Level of a peaking filter in dB."""
    center = 2 * math.pi * band["hz"] / sample_rate
    amplitude = 10 ** (band["db"] / 40)
    alpha = math.sin(center) / 2 / band["q"]
    z = cmath.rect(1, 2 * math.pi * frequency / sample_rate)

    def part(x):
        return abs((1 + x) - 2 * math.cos(center) / z + (1 - x) / z / z)

    return 20 * math.log10(part(alpha * amplitude) / part(alpha / amplitude))


def _split_band(band):
    """Replace a band above 12 dB by two equal ones. Returns (bands, largest error in dB)."""
    around = [band["hz"] * 2 ** (i / 6) for i in range(-18, 19)]
    frequencies = [f for f in around if 15 < f < 20000]
    wanted = [_peaking_level(f, band, _SAMPLE_RATES["CVR"]) for f in frequencies]
    half = {**band, "db": band["db"] / 2}

    def largest_error(q):
        levels = (_peaking_level(f, {**half, "q": q}, _SAMPLE_RATES["IPD"]) for f in frequencies)
        return max(abs(2 * level - goal) for level, goal in zip(levels, wanted))

    candidates = [band["q"] * step / 50 for step in range(20, 101)]
    error, q = min((largest_error(q), q) for q in candidates)
    part = {**band, "db": round(band["db"] / 2, 2), "q": round(clamp(q, 0.1, 25), 1)}
    return [part, dict(part)], error


def _with_ipd_quality(band):
    return {**band, "q": round(clamp(band["q"], 0.1, 25), 1)}


def _convert_shelf(band, target):
    type_, hz = band["typ"], band["hz"]
    if type_ not in _SHELVES:
        return [], [f"{type_} bei {hz:g} Hz geht nicht, weggelassen"]
    if target == "CVR":
        return [{**band, "q": _shelf_slope_for_cvr(band["q"])}], []
    result = _with_ipd_quality({**band, "q": _shelf_slope_for_ipd(band["q"])})
    if abs(band["db"]) <= _IPD_MAX_BAND_DB:
        return [result], []
    result["db"] = math.copysign(_IPD_MAX_BAND_DB, band["db"])
    return [result], [f"{type_} {hz:g} Hz: der IPD kann nur 12 dB"]


def _convert_all_pass(band, target):
    if target == "CVR":
        return [{**band, "q": round(band["q"] / 2, 2)}], []
    return [_with_ipd_quality({**band, "q": round(band["q"] * 2, 2)})], []


def _convert_peaking(band, target):
    hz, db = band["hz"], band["db"]
    if target == "CVR":
        return [dict(band)], []
    if abs(db) > 2 * _IPD_MAX_BAND_DB:
        limited = {**band, "db": math.copysign(2 * _IPD_MAX_BAND_DB, db)}
        note = f"{hz:g} Hz: {db:.1f} dB gehen auf dem IPD nicht, auf 24 dB begrenzt"
        return _split_band(limited)[0], [note]
    if abs(db) > _IPD_MAX_BAND_DB:
        bands, error = _split_band(band)
        deviation = f"(Abweichung höchstens {error:.1f} dB)"
        return bands, [f"{hz:g} Hz: {db:.1f} dB auf zwei Bänder geteilt {deviation}"]
    return [_with_ipd_quality(band)], []


def _convert_band(band, target):
    if "Shelf" in band["typ"]:
        return _convert_shelf(band, target)
    if band["typ"] == "Allpass":
        return _convert_all_pass(band, target)
    if band["typ"] == "Glocke":
        return _convert_peaking(band, target)
    text = "gibt es dort nicht, weggelassen (Phase ändert sich)"
    return [], [f"{band['typ']} bei {band['hz']:g} Hz {text}"]


def _drop_surplus_bands(bands, limit):
    """Leave out the bands with the smallest effect."""
    if len(bands) <= limit:
        return bands, []
    by_effect = sorted(
        (band for band in bands if band["typ"] in ("Glocke", *_SHELVES)),
        key=lambda band: abs(band["db"]),
    )
    dropped = by_effect[: len(bands) - limit]
    kept = [band for band in bands if not any(band is other for other in dropped)]
    names = ", ".join(f"{band['hz']:g} Hz {band['db']:+.1f} dB" for band in dropped)
    return kept, ["Zu viele Bänder: weggelassen wurde " + names]


def _has_effect(band):
    return abs(band["db"]) > 0.01 or band["typ"] in _TYPES_WITHOUT_LEVEL


def convert_eq(bands, source, target):
    if source == target:
        return bands, []
    converted = []
    notes = []
    for band in bands:
        if band["an"] and _has_effect(band):
            new_bands, new_notes = _convert_band(band, target)
            converted += new_bands
            notes += new_notes
    limit = _EQ_BANDS[target]
    kept, drop_notes = _drop_surplus_bands(converted, limit)
    return kept + empty_bands(limit - len(kept)), notes + drop_notes


# ---------- Crossovers ----------


def _slope(type_):
    return int(re.sub(r"\D", "", type_))


def _nearest_type(type_, target):
    """Closest slope, preferably of the same family."""

    def distance(other):
        return abs(_slope(other) - _slope(type_)), other[:2] != type_[:2]

    return min(_CROSSOVER_TYPES[target], key=distance)


def convert_crossover(crossover, source, target, name):
    """name: "Hochpass" or "Tiefpass"."""
    result = dict(crossover)
    notes = []
    type_, is_on = crossover["typ"], crossover["an"]
    if source != target and type_ == "Bes24" and is_on:
        notes.append(f"{name} Bessel 24 klingt auf CVR und IPD nicht gleich")
    if type_ not in _CROSSOVER_TYPES[target]:
        result["typ"] = _nearest_type(type_, target)
        if is_on:
            notes.append(f"{name} {type_} gibt es dort nicht, ersetzt durch {result['typ']}")
    if not is_on:
        result["hz"] = _OFF_FREQUENCIES[(target, name)]
    return result, notes


# ---------- Limiter ----------


def _to_ipd_limiter(limiter, lowest_hz):
    peak = 20 * math.log10(limiter["peak_v"] / math.sqrt(2))
    rms = 20 * math.log10(limiter["rms_v"])
    attack = min(3000, round(100000 / lowest_hz))
    notes = []
    if peak > _IPD_MAX_PEAK_DBV:
        notes.append(f"Peak {limiter['peak_v']:.0f} V: der IPD kann höchstens 98 V")
    return {
        "limit_dbv": round(min(_IPD_MAX_PEAK_DBV, peak), 2),
        "limit_release": float(clamp(round(_RELEASE_PRODUCT / limiter["peak_decay"]), 10, 100)),
        "komp_dbv": round(min(_IPD_MAX_RMS_DBV, rms), 2),
        "komp_ratio": 25.0,
        "komp_attack": float(attack),
        "komp_hold": float(round(attack / 2)),
        "komp_release": float(round(attack * 2.5)),
        "komp_gain": 0.0,
    }, notes


def _to_cvr_limiter(limiter, lowest_hz):
    peak = 10 ** (limiter["limit_dbv"] / 20)
    rms = 10 ** (limiter["komp_dbv"] / 20)
    decay = round(_RELEASE_PRODUCT / max(10, limiter["limit_release"]))
    return {
        "peak_v": round(peak * math.sqrt(2), 1),
        "peak_hold": max(1, round(1000 / lowest_hz)),
        "peak_decay": clamp(decay, 20, 1000),
        "rms_v": round(min(rms, peak), 1),
        "rms_attack": int(clamp(limiter["komp_attack"], 1, 2000)),
        "rms_release": 3,
    }, []


def convert_limiter(limiter, source, target, high_pass):
    if source == target:
        return dict(limiter), []
    lowest_hz = high_pass["hz"] if high_pass["an"] else _DEFAULT_LOWEST_HZ
    convert = _to_ipd_limiter if target == "IPD" else _to_cvr_limiter
    return convert(limiter, lowest_hz)


# ---------- Channel ----------


def _convert_level(channel, target):
    if "gain" not in channel:
        return {}, []
    if target == "CVR":
        # The CVR has no input level and no make-up gain, so they go into the trim
        input_gain = channel.get("ein", {}).get("gain", 0)
        total = (
            ipd.FIXED_GAIN + channel["gain"] + input_gain + channel["schutz"].get("komp_gain", 0)
        )
        wanted = total - _CVR_GAIN
        trim = round(clamp(wanted, -80, _CVR_MAX_TRIM), 1)
        is_limited = abs(wanted - trim) > 0.05
        notes = [f"Trim {wanted:+.1f} dB geht auf der CVR nicht"] if is_limited else []
        return {"gain": _CVR_GAIN, "trim": trim}, notes
    if "trim" not in channel:
        return {}, []
    total = channel["gain"] + channel["trim"] + channel.get("volume", 0)
    wanted = total - ipd.FIXED_GAIN
    gain = round(clamp(wanted, -48, 12), 1)
    is_limited = abs(wanted - gain) > 0.05
    return {"gain": gain}, [f"Gain {wanted:+.1f} dB geht auf dem IPD nicht"] if is_limited else []


def _remove_bypass(channel):
    """The IPD cannot bypass its EQ, so switch off the bands instead."""
    if not channel["aus"]:
        return []
    channel["aus"] = False
    channel["eq"] = [{**band, "an": False} for band in channel["eq"]]
    return ["Der EQ war umgangen; der IPD kennt das nicht, die Bänder sind jetzt aus"]


def _limit_delay(channel):
    if channel["delay"] <= _CVR_MAX_DELAY_MS:
        return []
    note = f"Delay {channel['delay']:.1f} ms: die CVR kann höchstens 20 ms"
    channel["delay"] = float(_CVR_MAX_DELAY_MS)
    return [note]


def _describe_lost_input(channel):
    """The input of a channel does not come along, only its level does."""
    input_ = channel.get("ein", {})
    notes = []
    if input_.get("offen") is False:
        notes.append("Der Eingang war stumm, deshalb ist jetzt der Ausgang stumm")
    if input_.get("delay"):
        notes.append(f"Eingangs-Delay {input_['delay']:g} ms kommt nicht mit")
    return notes


def convert_channel(channel, source, target):
    """Convert a channel without its input."""
    high_pass = channel["hp"]
    eq, eq_notes = convert_eq(channel["eq"], source, target)
    hp, hp_notes = convert_crossover(high_pass, source, target, "Hochpass")
    lp, lp_notes = convert_crossover(channel["lp"], source, target, "Tiefpass")
    limiter, limiter_notes = convert_limiter(channel["schutz"], source, target, high_pass)
    result = {
        "name": channel["name"],
        "delay": channel["delay"],
        "invert": channel["invert"],
        "aus": channel["aus"],
        "hp": hp,
        "lp": lp,
        "eq": eq,
        "schutz": limiter,
    }
    notes = eq_notes + hp_notes + lp_notes + limiter_notes
    if target == "IPD":
        notes += _remove_bypass(result)
    level, level_notes = _convert_level(channel, target)
    result.update(level)
    notes += level_notes + _describe_lost_input(channel)
    if target == "CVR":
        notes += _limit_delay(result)
    return result, notes
