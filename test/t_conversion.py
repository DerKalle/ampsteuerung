# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Conversion between CVR and IPD: nothing gets louder without a warning, no limiter gets higher.

The curves are calculated here in another way than in the program: analog filters with the
frequency scale of the bilinear transform. So a wrong formula in the program is noticed.
"""

import math
import random
import re

from checks import check, finish

from ampcontrol.formats import conversion, cvr, ipd

IPD_FIXED_GAIN = 32.6
SAMPLE_RATES = {"CVR": 48000, "IPD": 96000}
OTHER = {"CVR": "IPD", "IPD": "CVR"}
BESSEL = {
    "Bes6": [1, 1],
    "Bes12": [1, 3**0.5, 1],
    "Bes18": [1, 2.4329, 2.4662, 1],
    "Bes24": [1, 3.1239, 4.3916, 3.2011, 1],
}
AUDIBLE_RANGE_DB = 40
MENTIONED_DB = 1.0
MUTED_ABOVE_DB = 6.01
TOLERANCE_DB = 0.1
PRESETS_PER_DIRECTION = 350
FREQUENCIES = [5 * 2 ** (i / 24) for i in range(288)]


# ---------- Independent calculation ----------


def polynomial(coefficients, s):
    return sum(c * s**power for power, c in enumerate(reversed(coefficients)))


def crossover_factor(crossover, frequency, amp, is_high_pass):
    if not crossover["an"]:
        return 1
    ratio = frequency / crossover["hz"]
    x = 1 / ratio if is_high_pass else ratio
    type_ = crossover["typ"]
    order = int(re.sub(r"\D", "", type_)) // 6
    if type_.startswith("BW"):
        return (1 + x ** (2 * order)) ** -0.5
    if type_.startswith("LR"):
        return 1 / (1 + x**order)
    if amp == "CVR":
        return abs(polynomial(BESSEL["Bes12"], 1j * x)) ** -(order // 2)
    return 1 / abs(polynomial(BESSEL[type_], 1j * x))


def band_factor(band, frequency, amp):
    """Level only. Bands that exist just in the source are covered by own tests."""
    type_ = band["typ"]
    if not band["an"] or type_.startswith("Allpass"):
        return 1
    rate = SAMPLE_RATES[amp]
    s = 1j * math.tan(math.pi * frequency / rate) / math.tan(math.pi * band["hz"] / rate)
    a = 10 ** (band["db"] / 40)
    if type_ == "Glocke":
        q = max(0.05, band["q"])
        return abs((s * s + s * a / q + 1) / (s * s + s / a / q + 1))
    steepness = band["q"] if amp == "CVR" else max(0.25, (band["q"] - 6) / 9.6)
    root = math.sqrt(a * max(0, (a + 1 / a) * (1 / max(0.05, steepness) - 1) + 2))
    if type_ == "High Shelf":
        s = 1 / s
    return abs(a * (s * s + root * s + a) / (a * s * s + root * s + 1))


def side_factor(side, frequency, amp):
    factor = crossover_factor(side["hp"], frequency, amp, True)
    factor *= crossover_factor(side["lp"], frequency, amp, False)
    if not side["aus"]:
        for band in side["eq"]:
            factor *= band_factor(band, frequency, amp)
    return factor


def input_levels(preset, index, frequency):
    """{input: level in dB at the output if only this input has a signal}"""
    amp = preset["amp"]
    channel = preset["kanaele"][index]
    own = side_factor(channel, frequency, amp)
    gain = channel["gain"]
    if amp == "CVR":
        gain += channel["trim"] + channel["volume"]
    else:
        own *= side_factor(channel["ein"], frequency, amp)
        gain += IPD_FIXED_GAIN + channel["ein"]["gain"] + channel["schutz"]["komp_gain"]
    levels = {}
    for number, source in enumerate(channel["mix"]):
        if source["an"] and source["db"] > (-79.9 if amp == "CVR" else -47.9):
            factor = own
            if amp == "CVR":
                factor *= side_factor(preset["kanaele"][number]["ein"], frequency, amp)
            # Analog and AES inputs of the IPD carry the same signal
            way = number if amp == "CVR" else number % 2
            level = gain + source["db"] + 20 * math.log10(max(1e-12, factor))
            levels[way] = max(level, levels.get(way, level))
    return levels


def real_increase(before, after, index):
    """Largest increase in dB of any input."""
    rows = {}
    centers = [band["hz"] for band in after["kanaele"][0]["eq"] if band["an"]]
    for frequency in FREQUENCIES + centers:
        old = input_levels(before, index, frequency)
        new = input_levels(after, 0, frequency)
        if before["amp"] == "CVR" and after["amp"] == "IPD" and min(old, default=0) > 1:
            old = {number - 2: level for number, level in old.items()}
        for number, level in new.items():
            rows.setdefault(number, []).append((old[number], level))
    largest = 0
    for levels in rows.values():
        floor = max(new for _, new in levels) - AUDIBLE_RANGE_DB
        largest = max(largest, *(max(floor, new) - max(floor, old) for old, new in levels))
    return largest


# ---------- Random presets ----------


def random_band(rng, amp):
    shelves = ["Low Shelf", "High Shelf"]
    type_ = rng.choice(["Glocke"] * 5 + shelves + ["Allpass"])
    is_shelf = type_ in shelves
    low, high = (-30, 18) if amp == "CVR" else (-12, 12)
    if not is_shelf:
        q = round(0.3 * 50 ** rng.random(), 2)
    else:
        q = round(rng.uniform(0.3, 3), 2) if amp == "CVR" else round(rng.uniform(8.4, 25), 1)
    return {
        "an": rng.random() < 0.8,
        "typ": type_,
        "hz": round(25 * 700 ** rng.random(), 1),
        "db": round(rng.triangular(low, high, 0), 1),
        "q": q,
    }


def random_side(rng, amp, chance):
    types = cvr.CROSSOVER_TYPES if amp == "CVR" else list(ipd.CROSSOVER_TYPES.values())
    bands = cvr.EQ_BANDS if amp == "CVR" else ipd.EQ_BANDS
    used = rng.randint(0, bands) if rng.random() < chance else 0
    empty = {"an": False, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}
    return {
        "aus": amp == "CVR" and rng.random() < 0.1,
        "hp": {
            "an": rng.random() < chance,
            "typ": rng.choice(types),
            "hz": round(rng.uniform(20, 300), 1),
        },
        "lp": {
            "an": rng.random() < chance,
            "typ": rng.choice(types),
            "hz": round(rng.uniform(80, 15000), 1),
        },
        "eq": [random_band(rng, amp) for _ in range(used)]
        + [dict(empty) for _ in range(bands - used)],
    }


def random_limiter(rng, amp):
    peak = rng.uniform(10, 204)
    rms = rng.uniform(1, peak / math.sqrt(2))
    if amp == "CVR":
        return {
            "peak_v": round(peak, 2),
            "peak_hold": rng.randint(1, 100),
            "peak_decay": rng.randint(2, 1000),
            "rms_v": max(1, round(rms, 2)),
            "rms_attack": rng.randint(1, 10000),
            "rms_release": rng.randint(2, 64),
        }
    return {
        "limit_dbv": round(min(36.82, 20 * math.log10(peak / math.sqrt(2))), 2),
        "limit_release": float(rng.randint(10, 100)),
        "komp_dbv": round(rng.uniform(-5, 39), 2),
        "komp_ratio": 25.0,
        "komp_attack": float(rng.randint(0, 10000)),
        "komp_hold": 100.0,
        "komp_release": 1000.0,
        "komp_gain": rng.choice([0.0, 0.0, round(rng.uniform(-12, 12), 2)]),
    }


def random_preset(rng, amp):
    preset = (cvr if amp == "CVR" else ipd).neutral_preset()
    for channel in preset["kanaele"]:
        channel.update(random_side(rng, amp, 0.6), schutz=random_limiter(rng, amp))
        channel["ein"].update(random_side(rng, amp, 0.15))
        channel["gain"] = round(rng.uniform(25, 49) if amp == "CVR" else rng.uniform(-48, 12), 2)
        channel["offen"] = rng.random() < 0.8
        channel["delay"] = round(rng.uniform(0, 30 if amp == "IPD" else 20), 3)
        for source in channel["mix"]:
            source.update(an=rng.random() < 0.4, db=round(rng.uniform(-60, 12), 1))
            source["db"] = source["db"] if amp == "CVR" else max(-48.0, source["db"])
        if amp == "CVR":
            channel["trim"] = round(rng.uniform(-40, 18), 2)
            channel["volume"] = round(rng.uniform(-20, 0), 2)
        else:
            channel["ein"]["gain"] = round(rng.uniform(-12, 6), 2)
    return preset


# ---------- Random tests ----------


def limits_in_volts(limiter):
    """(lowest possible peak, lowest possible RMS). Nobody knows yet if make-up gain counts."""
    if "peak_v" in limiter:
        return limiter["peak_v"], limiter["rms_v"]
    shift = min(0, limiter["komp_gain"])
    peak = 10 ** (limiter["limit_dbv"] / 20) * math.sqrt(2)
    return peak, 10 ** ((limiter["komp_dbv"] + shift) / 20)


def find_fault(before, index):
    """Convert a channel. Returns a text if something is wrong."""
    target = OTHER[before["amp"]]
    after, notes = conversion.convert_preset(before, target, [index])
    (cvr.write_preset if target == "CVR" else ipd.encode_preset)(after)
    source, result = before["kanaele"][index], after["kanaele"][0]
    increase = real_increase(before, after, index)
    text = " ".join(notes)
    announced = re.search(r"Bis zu ([\d,]+) dB lauter", text)
    limit = float(announced[1].replace(",", ".")) if announced else MENTIONED_DB
    if increase > limit + TOLERANCE_DB:
        return f"{increase:.2f} dB louder: {notes}"
    if increase > MUTED_ABOVE_DB + TOLERANCE_DB and result["offen"]:
        return f"{increase:.2f} dB louder and open"
    if result["offen"] and not (source["offen"] and source["ein"].get("offen", True)):
        return "opened"
    pairs = zip(limits_in_volts(result["schutz"]), limits_in_volts(source["schutz"]))
    is_higher = any(new > old * 1.000001 for new, old in pairs)
    if is_higher and (result["offen"] or "Limiter" not in text):
        return f"limiter higher: {source['schutz']} {result['schutz']}"
    return ""


def test_random_presets():
    for amp in ("CVR", "IPD"):
        rng = random.Random(2027)
        faults = []
        for _ in range(PRESETS_PER_DIRECTION):
            preset = random_preset(rng, amp)
            fault = find_fault(preset, rng.randrange(len(preset["kanaele"])))
            faults += [fault] if fault else []
        check(
            f"{PRESETS_PER_DIRECTION} presets from {amp}: never louder than announced",
            not faults,
            (len(faults), faults[:3]),
        )


# ---------- Single findings ----------


def band(type_, hz, db, q):
    return {"an": True, "typ": type_, "hz": float(hz), "db": float(db), "q": float(q)}


def convert(amp, bands=(), **changes):
    """Convert a neutral channel with these changes. Returns (channel, notes, increase in dB)."""
    preset = (cvr if amp == "CVR" else ipd).neutral_preset()
    channel = preset["kanaele"][0]
    if amp == "CVR":
        channel["schutz"]["peak_v"] = 90.0
    channel["eq"][: len(bands)] = bands
    for key, value in changes.items():
        if isinstance(value, dict):
            channel[key].update(value)
        else:
            channel[key] = value
    after, notes = conversion.convert_preset(preset, OTHER[amp], [0])
    channel_after = after["kanaele"][0]
    return channel_after, " ".join(notes), real_increase(preset, after, 0)


def active_bands(channel):
    return [band for band in channel["eq"] if band["an"]]


def test_nothing_to_say():
    for amp in ("CVR", "IPD"):
        bands = [band("Glocke", 100, -4, 2), band("Glocke", 12500, 6, 1)]
        channel, notes, increase = convert(amp, bands, hp={"an": True, "typ": "LR24", "hz": 80.0})
        check(f"{amp}: no hints if nothing matters", channel["offen"] and not notes, notes)
        check(f"{amp}: high frequencies fit", increase < 1, increase)


def test_pass_filters_in_eq():
    channel, notes, _ = convert("IPD", [band("Hochpass", 80, 0, 0.7)])
    is_moved = channel["hp"] == {"an": True, "typ": "BW12", "hz": 80.0}
    check("high pass in the EQ becomes the crossover", is_moved and "Weiche" in notes, notes)
    busy = {"an": True, "typ": "BW24", "hz": 30.0}
    channel, notes, _ = convert("IPD", [band("Hochpass", 80, 0, 0.7)], hp=busy)
    is_reported = "Hochpass 80 Hz im EQ fehlt" in notes and not channel["offen"]
    check("without room it is reported and muted", is_reported, notes)
    channel, notes, _ = convert("IPD", [band("Notch", 1000, 0, 5)])
    levels = [band["db"] for band in active_bands(channel)]
    check("notch becomes a deep cut", levels == [-24] and channel["offen"], notes)


def mixer(*levels):
    return [{"an": level is not None, "db": float(level or 0)} for level in levels]


def test_mixer():
    channel, notes, increase = convert("CVR", mix=mixer(-20, -26, None, None))
    check("own mix is kept", channel["mix"][:2] == mixer(-20, -26) and not notes, notes)
    check("and not louder", increase < 0.01, increase)
    channel, notes, _ = convert("CVR", mix=mixer(-10, None, -10, None))
    is_kept = channel["mix"] == mixer(-10, None, None, None)
    check("a missing input is reported", is_kept and "Eingang 3 fehlt" in notes, notes)
    channel, notes, _ = convert("CVR", mix=mixer(None, None, -3, 0))
    check("3 and 4 become 1 and 2", channel["mix"][:2] == mixer(-3, 0), notes)
    channel, notes, _ = convert("IPD", mix=mixer(None, None, -6, None))
    check("AES becomes analog", channel["mix"][0]["db"] == -6 and "AES" in notes, notes)


def test_too_many_bands():
    cuts = [band("Glocke", 50 * 2**i, -13, 2) for i in range(8)]
    channel, notes, increase = convert("CVR", cuts)
    check("all cuts survive", len({b["hz"] for b in active_bands(channel)}) == 8, channel["eq"])
    check("hardly louder, and the user is told", increase < 2.1 and "Zu viele" in notes, increase)
    bands = [band("Glocke", 50 * 2**i, 4 if i < 2 else -3, 2) for i in range(10)]
    channel, notes, increase = convert("IPD", bands)
    check("boosts go first", all(b["db"] < 0 for b in active_bands(channel)), notes)
    all_passes = [band("Allpass", 100 * i, 0, 2) for i in range(1, 11)]
    channel, _, _ = convert("IPD", all_passes)
    check("ten all passes: eight remain", len(channel["eq"]) == 8, len(channel["eq"]))


def test_deep_cuts():
    for type_, db, count in (("Low Shelf", -18, 2), ("Glocke", -30, 3)):
        channel, notes, increase = convert("CVR", [band(type_, 200, db, 1)])
        levels = [band["db"] for band in active_bands(channel)]
        check(f"{type_} {db} dB is kept", levels == [db / count] * count, levels)
        check("and not much louder", increase < 4 and channel["offen"], (increase, notes))
    channel, _, _ = convert("CVR", [band("Glocke", 100, 15, 0)])
    check("Q 0 does not fail", len(active_bands(channel)) == 2, channel["eq"])
    _, notes, increase = convert("CVR", [band("Glocke", 1990, 24, 9.61)])
    check("a narrow split band is rated correctly", increase > 1 and "Bis zu 2 dB" in notes, notes)
    _, notes, _ = convert("CVR", [band("Low Shelf", 200, 6, 5)])
    check("a steep shelf is reported", "25 dB/Okt" in notes, notes)


def test_lost_protection():
    for type_ in ("BW36", "LR48", "BW48", "Bes48"):
        high_pass = {"an": True, "typ": type_, "hz": 80.0}
        channel, notes, _ = convert("CVR", hp=high_pass)
        is_told = "schützt weniger" in notes and not channel["offen"]
        check(f"{type_}: less protection is muted and told", is_told, notes)
    high_pass = {"an": True, "typ": "BW24", "hz": 80.0}
    channel, notes, _ = convert("IPD", ein={"invert": True, "hp": high_pass})
    check("polarity of the input is kept", channel["invert"] is True)
    is_told = "Hochpass 80 Hz" in notes and not channel["offen"]
    check("lost high pass of the input", is_told, notes)
    channel, _, _ = convert("IPD", invert=True, ein={"invert": True})
    check("inverted twice is not inverted", channel["invert"] is False)


def test_limiters():
    channel, _, _ = convert("CVR", schutz={"rms_attack": 300})
    check("RMS attack is kept", channel["schutz"]["komp_attack"] == 300, channel["schutz"])
    settings = {"komp_dbv": 29.03, "limit_dbv": 36.0, "komp_gain": -12.0}
    channel, _, increase = convert("IPD", schutz=settings)
    volts = channel["schutz"]["rms_v"]
    check("a negative make-up gain lowers the limit", 7 < volts <= 7.11, volts)
    check("and the level stays", abs(increase) < 0.02, increase)
    channel, notes, _ = convert("IPD", schutz={"komp_dbv": -10.0})
    check("below 1 V: muted", not channel["offen"] and "Limiter" in notes, notes)


def test_parts():
    """Parts that the user copies are converted without the rest of the channel."""
    part, notes = conversion.convert_channel({"eq": [band("Hochpass", 80, 0, 0.7)]}, "IPD", "CVR")
    is_reported = "fehlt" in " ".join(notes) and part["offen"] is False
    check("EQ only: there is no crossover to use", is_reported and "hp" not in part, notes)
    part, notes = conversion.convert_channel({"trim": -4.0, "eq": []}, "CVR", "IPD")
    check("box file without gain: trim is mentioned", "Trim -4 dB" in " ".join(notes), notes)


def main():
    test_nothing_to_say()
    test_pass_filters_in_eq()
    test_mixer()
    test_too_many_bands()
    test_deep_cuts()
    test_lost_protection()
    test_limiters()
    test_parts()
    test_random_presets()
    finish()


if __name__ == "__main__":
    main()
