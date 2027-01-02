# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""What can hurt loudspeakers or ears when a preset goes to an amplifier with open outputs."""

from ..errors import NothingChangedError
from ..formats.common import CHANNEL_LABELS
from ..formats.comparison import LOUDER_LIMIT_DB, describe_frequency, find_largest_increase
from ..formats.signal_path import describe_output, without_crossovers

LOUDER_ERROR = "LAUTER|"
"""Start of the error text that makes the page ask the user."""

_OFF_HZ = {"hp": 20, "lp": 19900}
"""A crossover at the edge of the hearing range has no effect."""
_SAME_FREQUENCY = 1.01
_QUARTER_OCTAVE = 2**0.25
"""Moving a low pass of 24 dB per octave by this makes it 6 dB louder above."""
_FROM_SILENCE_DB = 100
"""More than this is only possible if the output had no input before."""
_EMPTY_PRESET = "Das Preset ist leer: kein Hochpass, keine Trennung, Limiter nicht eingestellt"


def describe_increase(increase, frequency):
    """frequency: 0 if the change is the same everywhere."""
    if increase > _FROM_SILENCE_DB:
        return "bekommt jetzt ein Signal, vorher war kein Eingang gewählt"
    text = f"wird {increase:.0f} dB lauter"
    return f"{text} (bei {describe_frequency(frequency)})" if frequency else text


# ---------- Crossovers ----------


def _high_pass(side):
    """0 without one."""
    eq_filters = [band for band in side["eq"] if band["typ"] == "Hochpass"]
    active = [filter_["hz"] for filter_ in (side["hp"], *eq_filters) if filter_["an"]]
    return max([hz for hz in active if hz > _OFF_HZ["hp"]], default=0)


def _low_pass(side):
    """Infinite without one."""
    eq_filters = [band for band in side["eq"] if band["typ"] == "Tiefpass"]
    active = [filter_["hz"] for filter_ in (side["lp"], *eq_filters) if filter_["an"]]
    return min([hz for hz in active if hz < _OFF_HZ["lp"]], default=float("inf"))


def _inputs_of(preset, output):
    """The CVR has its input filters in front of the mixer, the IPD in each channel."""
    channels = preset["kanaele"]
    if preset["amp"] == "IPD":
        return [channels[output]["ein"]]
    used = [i for i, source in enumerate(channels[output]["mix"]) if source["an"]]
    return [channels[i]["ein"] for i in used or [output]]


def _describe_high_pass(before, after, output):
    """German text if the high pass disappears or moves down, else None."""

    def frequency(preset):
        inputs = _inputs_of(preset, output)
        return max(_high_pass(preset["kanaele"][output]), min(map(_high_pass, inputs)))

    old, new = frequency(before), frequency(after)
    if new * _SAME_FREQUENCY >= old:
        return None
    if not new:
        return f"Hochpass {describe_frequency(old)} fällt weg"
    return f"Hochpass nur noch {describe_frequency(new)} statt {describe_frequency(old)}"


def _describe_low_pass(before, after, output):
    """German text if it gets more than 6 dB louder above the low pass, else None."""

    def frequency(preset):
        inputs = _inputs_of(preset, output)
        return min(_low_pass(preset["kanaele"][output]), max(map(_low_pass, inputs)))

    old, new = frequency(before), frequency(after)
    if new <= old * _QUARTER_OCTAVE:
        return None
    if new == float("inf"):
        return f"Tiefpass {describe_frequency(old)} fällt weg"
    return f"Tiefpass erst bei {describe_frequency(new)} statt {describe_frequency(old)}"


# ---------- Whole preset ----------


def largest_increase(before, after, output):
    """(dB, Hz) at an output, see find_largest_increase. before, after: presets."""
    return find_largest_increase(describe_output(before, output), describe_output(after, output))


def find_risks(before, after, opened, *, is_empty):
    """German lines for the user, one for each channel with a risk.

    before, after: presets. opened: for each output whether it will be open afterwards.
    is_empty: nobody has set anything yet.
    """
    # A missing high pass is told in words. In dB it would only hide how loud the rest gets
    levels_before, levels_after = without_crossovers(before), without_crossovers(after)
    risks = [_EMPTY_PRESET] if is_empty and any(opened) else []
    for output, is_open in enumerate(opened):
        if not is_open:
            continue
        increase, frequency = largest_increase(levels_before, levels_after, output)
        texts = [
            describe_increase(increase, frequency) if increase > LOUDER_LIMIT_DB else None,
            _describe_high_pass(before, after, output),
            _describe_low_pass(before, after, output),
        ]
        if any(texts):
            label = CHANNEL_LABELS[after["amp"]][output]
            risks.append(f"Kanal {label}: {', '.join(filter(None, texts))}")
    return risks


def require_agreement(risks, agreed):
    """agreed: the lines that the user has seen. Anything else has to be asked again."""
    if set(risks) - set(agreed):
        raise NothingChangedError(LOUDER_ERROR + "\n".join(risks))
