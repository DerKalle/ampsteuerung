# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Converts channels and whole presets between CVR and IPD. Returns (result, notes for the user).

After every conversion the curves of both amplifiers are compared, with level, mixer and filters.
What gets more than 6 dB louder is muted in the result.
"""

import math

from . import cvr, ipd
from .common import clamp, rounded_down
from .comparison import (
    LOUDER_LIMIT_DB,
    Input,
    Output,
    describe_frequency,
    find_largest_increase,
)
from .eq_conversion import convert_eq, describe_band, describe_number
from .response import filter_frequencies, filter_response, slope_of

_CROSSOVER_TYPES = {"CVR": cvr.CROSSOVER_TYPES, "IPD": list(ipd.CROSSOVER_TYPES.values())}
_CROSSOVER_NAMES = {"hp": "Hochpass", "lp": "Tiefpass"}
_CROSSOVER_RANGE = {"CVR": (10, 24000), "IPD": (19, 20001)}
_OFF_FREQUENCIES = {
    ("CVR", "hp"): 20.0,
    ("CVR", "lp"): 19900.0,
    ("IPD", "hp"): 20.0,
    ("IPD", "lp"): 20000.0,
}

_IPD_MAX_PEAK_DBV = 36.82
_IPD_MAX_RMS_DBV = 39.78
_IPD_INPUT_LIMIT_OFF_DBV = 24
"""Highest and usual value of the limiters at the input."""
_IPD_MAX_TIME_MS = 10000
_CVR_MIN_RMS_V = 1.0
_CVR_MIN_PEAK_V = 1.5
_CVR_MAX_DELAY_MS = 20
_CVR_GAIN = 33.0
_CVR_TRIM_RANGE = (-80, 18)
_IPD_GAIN_RANGE = (-48, 12)
_RELEASE_PRODUCT = 16000
"""Decay in ms times release in dB/s, so that both limiters recover equally fast."""
_DEFAULT_LOWEST_HZ = 30.0

_IPD_ANALOG_INPUTS = 2
_MIXER_OFF_DB = {"CVR": -79.9, "IPD": -47.9}
"""Below this the amplifiers mean "off"."""
_IPD_MIXER_RANGE = (-47, 12)

_MENTIONED_DIFFERENCE_DB = 1.0
_AUDIBLE_RANGE_DB = 40
_CHANNEL_LABELS = {"CVR": "1234", "IPD": "AB"}


# ---------- Crossovers ----------


def _nearest_type(type_, target):
    """Closest slope, preferably of the same family."""

    def distance(other):
        return abs(slope_of(other) - slope_of(type_)), other[:2] != type_[:2]

    return min(_CROSSOVER_TYPES[target], key=distance)


def _describe_replacement(key, old, new):
    text = f"{_CROSSOVER_NAMES[key]} {old} gibt es dort nicht, jetzt {new}"
    if slope_of(new) >= slope_of(old):
        return text
    return text + (": schützt weniger, Hub prüfen" if key == "hp" else ": weniger steil")


def _convert_crossover(crossover, source, target, key):
    """key: "hp" or "lp"."""
    type_, is_on = crossover["typ"], crossover["an"]
    low, high = _CROSSOVER_RANGE[target]
    result = {**crossover, "hz": clamp(crossover["hz"], low, high)}
    notes = []
    if type_ == "Bes24" and is_on:
        notes.append(f"{_CROSSOVER_NAMES[key]} Bessel 24 klingt auf CVR und IPD nicht gleich")
    if type_ not in _CROSSOVER_TYPES[target]:
        result["typ"] = _nearest_type(type_, target)
        if is_on:
            notes.append(_describe_replacement(key, type_, result["typ"]))
    if not is_on:
        result["hz"] = _OFF_FREQUENCIES[(target, key)]
    return result, notes


def _crossover_type_for(quality):
    """Crossover of 12 dB per octave that is not louder than a filter with this quality."""
    if quality >= 0.7:
        return "BW12"
    return "Bes12" if quality >= 1 / math.sqrt(3) else "LR12"


def _move_pass_filters(channel):
    """The CVR has no high and low pass in the EQ. They protect, so use a free crossover.

    Returns (channel, notes). What does not fit stays in the EQ, whose conversion reports it.
    """
    result = dict(channel, eq=[])
    notes = []
    for band in channel["eq"]:
        key = {"Hochpass": "hp", "Tiefpass": "lp"}.get(band["typ"])
        if not band["an"] or key not in result or result[key]["an"]:
            result["eq"].append(band)
            continue
        type_ = _crossover_type_for(band["q"])
        result[key] = {"an": True, "typ": type_, "hz": band["hz"]}
        notes.append(f"{describe_band(band)} aus dem EQ ist jetzt Weiche {type_}, bitte prüfen")
    return result, notes


# ---------- Limiter ----------


def _to_ipd_limiter(limiter, _):
    peak = 20 * math.log10(limiter["peak_v"] / math.sqrt(2))
    rms = 20 * math.log10(limiter["rms_v"])
    attack = limiter["rms_attack"]
    notes = []
    if peak > _IPD_MAX_PEAK_DBV + _MENTIONED_DIFFERENCE_DB:
        notes.append(f"Peak {limiter['peak_v']:.0f} V: die IPD kann höchstens 98 V")
    return {
        "limit_dbv": rounded_down(min(_IPD_MAX_PEAK_DBV, peak)),
        "limit_release": float(clamp(round(_RELEASE_PRODUCT / limiter["peak_decay"]), 10, 100)),
        "komp_dbv": rounded_down(min(_IPD_MAX_RMS_DBV, rms)),
        "komp_ratio": 25.0,
        "komp_attack": float(attack),
        "komp_hold": float(round(attack / 2)),
        "komp_release": float(min(_IPD_MAX_TIME_MS, round(attack * 2.5))),
        "komp_gain": 0.0,
    }, notes


def _to_cvr_limiter(limiter, lowest_hz):
    # Not measured: does the make-up gain shift the limit? If it does, a cut lowers it
    make_up_cut = min(0, limiter.get("komp_gain", 0))
    peak = 10 ** (limiter["limit_dbv"] / 20)
    rms = min(peak, 10 ** ((limiter["komp_dbv"] + make_up_cut) / 20))
    decay = round(_RELEASE_PRODUCT / max(10, limiter["limit_release"]))
    return {
        "peak_v": max(_CVR_MIN_PEAK_V, rounded_down(peak * math.sqrt(2))),
        "peak_hold": max(1, round(1000 / lowest_hz)),
        "peak_decay": clamp(decay, 20, 1000),
        "rms_v": max(_CVR_MIN_RMS_V, rounded_down(rms)),
        "rms_attack": int(clamp(limiter["komp_attack"], 1, 2000)),
        "rms_release": 3,
    }, []


def _convert_limiter(limiter, target, high_pass):
    is_on = high_pass and high_pass["an"]
    lowest_hz = high_pass["hz"] if is_on else _DEFAULT_LOWEST_HZ
    convert = _to_ipd_limiter if target == "IPD" else _to_cvr_limiter
    return convert(limiter, lowest_hz)


def _is_limit_too_high(limiter, converted):
    """The CVR cannot limit below 1 V."""
    if "peak_v" not in converted:
        return False
    peak = 10 ** (limiter["limit_dbv"] / 20) * math.sqrt(2)
    rms = 10 ** ((limiter["komp_dbv"] + min(0, limiter.get("komp_gain", 0))) / 20)
    return converted["peak_v"] > peak + 1e-6 or converted["rms_v"] > rms + 1e-6


# ---------- Level ----------


def _total_level(channel, amp):
    """Gain from input to output in dB. Parts without a level get the usual one of the CVR."""
    if amp == "CVR":
        return channel.get("gain", _CVR_GAIN) + channel.get("trim", 0) + channel.get("volume", 0)
    if "gain" not in channel:
        return _CVR_GAIN
    input_ = channel.get("ein", {})
    make_up_gains = (side.get("schutz", {}).get("komp_gain", 0) for side in (channel, input_))
    return ipd.FIXED_GAIN + channel["gain"] + input_.get("gain", 0) + sum(make_up_gains)


def _convert_level(channel, target):
    if "gain" not in channel:
        if target == "IPD" and channel.get("trim"):
            return {}, [
                f"Trim {describe_number(channel['trim'])} dB fehlt, bitte am Gain einstellen"
            ]
        return {}, []
    if target == "CVR":
        # The CVR has no input level and no make-up gain, so they go into the trim
        name, limits, offset = "Trim", _CVR_TRIM_RANGE, _CVR_GAIN
    else:
        name, limits, offset = "Gain", _IPD_GAIN_RANGE, ipd.FIXED_GAIN
    wanted = _total_level(channel, "IPD" if target == "CVR" else "CVR") - offset
    level = rounded_down(clamp(wanted, *limits))
    notes = []
    if abs(wanted - level) > 0.05:
        notes.append(f"{name} {describe_number(wanted)} dB geht auf der {target} nicht")
    return {"gain": _CVR_GAIN, "trim": level} if target == "CVR" else {"gain": level}, notes


# ---------- Comparison ----------


def _describe_output(channel, amp, inputs=None):
    """inputs: {number: (level in dB, settings of this input)}. They are not in a single channel."""
    own = filter_response(channel, amp)
    frequencies = filter_frequencies(channel)
    respond = own
    inputs = inputs or {0: (0, channel.get("ein", {}) if amp == "CVR" else {})}
    if amp == "IPD" and "ein" in channel:
        # The EQ of an input belongs to the channel. It is behind the mixer
        at_input = filter_response(channel["ein"], amp)
        frequencies |= filter_frequencies(channel["ein"])

        def respond(frequency):
            return own(frequency) * at_input(frequency)

    ways = {}
    for number, (level, settings) in inputs.items():
        frequencies |= filter_frequencies(settings)
        ways[number] = Input(level, filter_response(settings, amp), settings.get("delay", 0))
    return Output(_total_level(channel, amp), respond, ways, frequencies)


def _describe_increase(increase, frequency, is_muted):
    if increase <= _MENTIONED_DIFFERENCE_DB:
        return []
    # Rounded up, so that it is never more than announced
    decibels = describe_number(math.ceil(increase * 2) / 2)
    place = f" bei {describe_frequency(frequency)}" if frequency else ""
    return [f"Bis zu {decibels} dB lauter{place}" + (", deshalb stumm" if is_muted else "")]


def _mute_if_louder(result, before, after):
    """before, after: Output. Returns notes."""
    increase, frequency = find_largest_increase(before, after, _AUDIBLE_RANGE_DB)
    is_muted = increase > LOUDER_LIMIT_DB
    if is_muted:
        result["offen"] = False
    return _describe_increase(increase, frequency, is_muted)


def _mute_if_unprotected(result, limiter):
    """Returns notes."""
    if not limiter or not _is_limit_too_high(limiter, result["schutz"]):
        return []
    result["offen"] = False
    return ["Die CVR kann den Limiter nicht so tief einstellen, deshalb stumm"]


# ---------- Channel ----------


def _remove_bypass(channel):
    """The IPD cannot bypass its EQ, so switch off the bands instead."""
    if not channel.get("aus"):
        return []
    channel["aus"] = False
    channel["eq"] = [{**band, "an": False} for band in channel["eq"]]
    return ["Der EQ war umgangen; die IPD kennt das nicht, die Bänder sind jetzt aus"]


def _limit_delay(channel):
    if channel.get("delay", 0) <= _CVR_MAX_DELAY_MS:
        return []
    note = f"Delay {describe_number(channel['delay'])} ms: die CVR kann höchstens 20 ms"
    channel["delay"] = float(_CVR_MAX_DELAY_MS)
    return [note]


def _list_lost_input_settings(input_):
    lost = [
        f"{name} {describe_number(input_[key]['hz'])} Hz"
        for key, name in _CROSSOVER_NAMES.items()
        if key in input_ and input_[key]["an"]
    ]
    bands = [] if input_.get("aus") else input_.get("eq", [])
    if any(band["an"] and (band["db"] or band["typ"] != "Glocke") for band in bands):
        lost.append("EQ")
    limiter = input_.get("schutz")
    if limiter and min(limiter["limit_dbv"], limiter["komp_dbv"]) < _IPD_INPUT_LIMIT_OFF_DBV:
        lost.append("Limiter")
    if input_.get("delay"):
        lost.append(f"Delay {describe_number(input_['delay'], 2)} ms")
    return lost


def _describe_lost_inputs(inputs):
    """The filters of an input do not come along, only its level and polarity do."""
    lost = [name for input_ in inputs for name in _list_lost_input_settings(input_)]
    notes = ["Am Eingang fällt weg: " + ", ".join(dict.fromkeys(lost))] if lost else []
    if any(input_.get("offen") is False for input_ in inputs):
        notes.append("Der Eingang war stumm, deshalb ist jetzt der Ausgang stumm")
    return notes


def _convert_settings(channel, source, target):
    """Everything in a channel except its input and mixer. Parts can be missing."""
    result = {key: channel[key] for key in ("name", "delay", "invert", "aus") if key in channel}
    notes = []
    if "invert" in channel:
        result["invert"] = channel["invert"] != channel.get("ein", {}).get("invert", False)
    if target == "CVR" and "eq" in channel:
        channel, notes = _move_pass_filters(channel)
    if "eq" in channel:
        result["eq"], eq_notes = convert_eq(channel["eq"], source, target)
        notes += eq_notes
    for key in _CROSSOVER_NAMES:
        if key in channel:
            result[key], new_notes = _convert_crossover(channel[key], source, target, key)
            notes += new_notes
    if "schutz" in channel:
        high_pass = channel.get("hp")
        result["schutz"], new_notes = _convert_limiter(channel["schutz"], target, high_pass)
        notes += new_notes
    notes += _remove_bypass(result) if target == "IPD" else _limit_delay(result)
    level, level_notes = _convert_level(channel, target)
    result.update(level)
    return result, notes + level_notes


def convert_channel(channel, source, target):
    """Convert a channel without mixer and input, or a part of it.

    The result has "offen": False if it must be muted, because it gets louder than 6 dB or because
    the limiter does not go low enough. Otherwise "offen" is missing.
    """
    if source == target:
        return dict(channel), []
    result, notes = _convert_settings(channel, source, target)
    before, after = _describe_output(channel, source), _describe_output(result, target)
    warnings = _mute_if_louder(result, before, after)
    warnings += _mute_if_unprotected(result, channel.get("schutz"))
    return result, warnings + notes + _describe_lost_inputs([channel.get("ein", {})])


# ---------- Preset ----------


def _active_inputs(channel, amp):
    """{number: dB} of the inputs that reach the output. Analog and AES carry the same signal."""
    active = {}
    for number, mixer in enumerate(channel["mix"]):
        if mixer["an"] and mixer["db"] > _MIXER_OFF_DB[amp]:
            way = number % _IPD_ANALOG_INPUTS if amp == "IPD" else number
            active[way] = max(mixer["db"], active.get(way, mixer["db"]))
    return active


def _map_to_ipd(active):
    """Returns ({input of the CVR: input of the IPD}, notes)."""
    missing = [number for number in active if number >= _IPD_ANALOG_INPUTS]
    names = " und ".join(str(number + 1) for number in missing)
    if missing and len(missing) == len(active):
        mapping = {number: number - _IPD_ANALOG_INPUTS for number in active}
        new_names = " und ".join(str(number + 1) for number in mapping.values())
        return mapping, [f"Statt Eingang {names} jetzt {new_names}"]
    notes = [f"Eingang {names} fehlt, die IPD hat nur zwei"] if missing else []
    return {number: number for number in active if number not in missing}, notes


def _convert_mixer(channel, source, target):
    """Returns (mixer, {old input: (new input, dB)}, notes)."""
    active = _active_inputs(channel, source)
    mixer = [{"an": False, "db": 0.0} for _ in range(cvr.INPUTS)]
    if target == "CVR":
        routes = {number: (number, level) for number, level in active.items()}
        uses_aes = any(
            way["an"] and way["db"] > _MIXER_OFF_DB[source]
            for way in channel["mix"][_IPD_ANALOG_INPUTS:]
        )
        notes = ["AES gibt es an der CVR nicht, jetzt analog"] if uses_aes else []
    else:
        mapping, notes = _map_to_ipd(active)
        lowest, highest = _IPD_MIXER_RANGE
        routes = {
            number: (new, min(highest, active[number]))
            for number, new in mapping.items()
            if active[number] >= lowest
        }
        if any(active[number] > highest for number in mapping):
            notes.append("Mixer: die IPD kann höchstens +12 dB")
    for number, level in routes.values():
        mixer[number] = {"an": True, "db": float(level)}
    return mixer, routes, notes


def _convert_output(preset, index, target):
    """Channel with its mixer. Returns (channel, notes)."""
    source = preset["amp"]
    channels = preset["kanaele"]
    channel = channels[index]
    result, notes = _convert_settings(channel, source, target)
    result["mix"], routes, mixer_notes = _convert_mixer(channel, source, target)
    active = _active_inputs(channel, source)
    # The EQ of a CVR input is before the mixer, so it can belong to another channel
    settings = {number: channels[number]["ein"] if source == "CVR" else {} for number in active}
    warnings = _mute_if_unprotected(result, channel["schutz"])
    if routes:
        before = {number: (level, settings[number]) for number, level in active.items()}
        after = {number: (level, {}) for number, (_, level) in routes.items()}
        warnings += _mute_if_louder(
            result,
            _describe_output(channel, source, before),
            _describe_output(result, target, after),
        )
    is_open = channel["offen"] and channel["ein"].get("offen", True)
    result["offen"] = is_open and result.get("offen", True)
    lost = _describe_lost_inputs(settings.values() if source == "CVR" else [channel["ein"]])
    return result, warnings + mixer_notes + notes + lost


def convert_preset(preset, target, indices):
    """indices: for each new channel the channel of `preset` that goes there."""
    converted = cvr.neutral_preset() if target == "CVR" else ipd.neutral_preset()
    converted["name"] = preset["name"]
    notes = []
    for channel, index in zip(converted["kanaele"], indices):
        result, channel_notes = _convert_output(preset, index, target)
        channel.update(result)
        label = result["name"] or f"Kanal {_CHANNEL_LABELS[preset['amp']][index]}"
        notes += [f"{label}: {note}" for note in channel_notes]
    return converted, list(dict.fromkeys(notes))
