# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""German texts about values, for example "CVR Rack Kanal 2: stumm → offen".

`changes` is {value name: (old value, new value)}, see protocol/observed_amp.py for the names.
"""

from ..protocol.mute_watch import is_mute
from ..protocol.observed_amp import channel_number, value_kind

NOTICEABLE_RAISE_DB = 6
"""Whoever takes something back is asked before a level rises by more than this."""

_OPENS, _LOUDER, _OTHER = range(3)
"""Order of the lines: the dangerous ones first."""


def decimal(value, digits=1):
    """German notation without needless zeros."""
    rounded = round(value, digits) + 0.0  # No "-0"
    text = f"{rounded:.{digits}f}"
    if "." in text:  # The zeros of 700 are needed
        text = text.rstrip("0").rstrip(".")
    return text.replace(".", ",").replace("-", "−")


def signed_decibels(value):
    return ("+" if round(value, 1) > 0 else "") + decimal(value) + " dB"


def _is_about_input(amp, name):
    """The CVR has its EQ in the inputs, in the IPD every channel has its own."""
    return amp.amp_type == "CVR" and name.startswith(("eq", "einaus"))


def describe_place(amp, name):
    """ "Kanal 2" or "Eingang 2" """
    return f"{'Eingang' if _is_about_input(amp, name) else 'Kanal'} {channel_number(name)}"


def describe_value(name, value):
    kind = value_kind(name)
    if kind == "mute":
        return "stumm" if value else "offen"
    if kind == "gain":
        return f"Pegel {decimal(value)} dB"
    if kind == "einaus":
        return "Eingangs-EQ " + ("aus" if value else "ein")
    return "Eingangs-EQ geändert"


def _describe_band(amp, values, band):
    def read(kind):
        return values.get(f"{kind}/{band}") or 0

    # The CVR stores type and switch in one value, negative means off
    is_on = read("eqein") if amp.amp_type == "IPD" else read("eqtyp") >= 0
    if not is_on or not read("eqdb"):
        return "flach"
    hz, db, q = (read(kind) for kind in ("eqhz", "eqdb", "eqq"))
    return f"{decimal(hz, 0)} Hz {signed_decibels(db)} Güte {decimal(q)}"


def _compare_band(amp, changes, band):
    """(order, text), or None if nobody can hear the difference."""
    before = {name: amp.current.get(name) for name in amp.current if name.endswith("/" + band)}
    before.update({name: old for name, (old, _) in changes.items()})
    after = {**before, **{name: new for name, (_, new) in changes.items()}}
    old_text, new_text = (_describe_band(amp, values, band) for values in (before, after))
    if old_text == new_text:
        return None
    is_louder = (after.get(f"eqdb/{band}") or 0) > (before.get(f"eqdb/{band}") or 0)
    number = int(band.split("/")[1]) + 1
    return _LOUDER if is_louder else _OTHER, f"EQ Band {number} {old_text} → {new_text}"


def _compare_value(name, old, new):
    """(order, text)"""
    kind = value_kind(name)
    if kind == "gain":
        text = f"Pegel {decimal(old)} → {decimal(new)} dB"
        return _LOUDER if new > old else _OTHER, text
    if kind == "mute":
        return (
            _OTHER if new else _OPENS,
            f"{describe_value(name, old)} → {describe_value(name, new)}",
        )
    return _OTHER, f"{describe_value(name, old)} → {'aus' if new else 'ein'}"


def _compare_all(amp, changes):
    """Yields (one of the value names, (order, text))."""
    bands = {}
    for name, (old, new) in changes.items():
        if name.startswith("eq"):
            bands.setdefault(name.split("/", 1)[1], {})[name] = (old, new)
        else:
            yield name, _compare_value(name, old, new)
    for band, band_changes in bands.items():
        difference = _compare_band(amp, band_changes, band)
        if difference:
            yield next(iter(band_changes)), difference


def describe_changes(changes_by_amp):
    """changes_by_amp: [(amplifier, changes)]. Returns lines. What opens comes first, then what
    gets louder. Channels with the same change share a line."""
    lines = []
    for amp, changes in changes_by_amp:
        numbers = {}
        for name, difference in _compare_all(amp, changes):
            place = describe_place(amp, name).split()[0]
            numbers.setdefault((difference, place), []).append(channel_number(name))
        for ((order, text), place), channels in numbers.items():
            listed = ", ".join(map(str, sorted(channels)))
            lines.append((order, f"{amp.display_name()} {place} {listed}: {text}"))
    return [line for _, line in sorted(lines, key=lambda entry: entry[0])]


def is_risky(name, old, new):
    """Opens an output or makes it much louder."""
    if is_mute(name):
        return bool(old) and not new
    return value_kind(name) == "gain" and new - old > NOTICEABLE_RAISE_DB
